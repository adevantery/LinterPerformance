import os
import subprocess
import xml.etree.ElementTree as ET
import json

# -------------------------------------------------------------------
# CONFIG
# -------------------------------------------------------------------

REPOS_ROOT = "repos"
DOXYGEN_OUTPUT_ROOT = "doxygen_output"
DOXYFILE_PATH = "Doxyfile"

# 🚀 NEW: List of repos to re-run (leave empty to run all)
REPOS_TO_RERUN = []       # e.g. ["ecal", "kphp", "pslab-mini-firmware"]

SOURCE_EXTENSIONS = {".c", ".cc", ".cpp", ".cxx", ".c++", ".C"}
DOXYGEN_NAMESPACE = {"dox": "http://www.doxygen.org/xml"}

FAULTY_XML_FILES = []
SKIP_XML_FILES = {
    "pslab-mini-firmware": {
        "stm32h5xx_8h.xml",
    },
    "kphp": {
        "common_2string-processing_8cpp.xml",
        "runtime-common_2stdlib_2vkext_2string-processing_8cpp.xml",
    },
    "ecal": {
        "py__client__instance_8cpp.xml",
    },
    "wtf": {
        "unit-class__parser_8cpp.xml",
    },
}

# Repos that are known to crash Doxygen
DOXYGEN_BLACKLIST = {"spades"}



# -------------------------------------------------------------------
# helpers
# -------------------------------------------------------------------

def is_source_file(path: str) -> bool:
    _, ext = os.path.splitext(path)
    return ext in SOURCE_EXTENSIONS


def make_repo_relative(path: str, repo_source_dir: str) -> str:
    p = path.replace("\\", "/")
    rel_repo = repo_source_dir.replace("\\", "/")
    abs_repo = os.path.abspath(repo_source_dir).replace("\\", "/")

    for prefix in (abs_repo, rel_repo):
        if prefix in p:
            p = p.split(prefix, 1)[1]
            break

    return p.lstrip("/")


def update_doxyfile(input_path: str, output_path: str):
    lines = []
    found_input = False
    found_output = False

    with open(DOXYFILE_PATH, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped.startswith("INPUT"):
                lines.append(f"INPUT = {input_path}\n")
                found_input = True
            elif stripped.startswith("OUTPUT_DIRECTORY"):
                lines.append(f"OUTPUT_DIRECTORY = {output_path}\n")
                found_output = True
            else:
                lines.append(line)

    if not found_input:
        lines.append(f"\nINPUT = {input_path}\n")
    if not found_output:
        lines.append(f"\nOUTPUT_DIRECTORY = {output_path}\n")

    with open(DOXYFILE_PATH, "w", encoding="utf-8") as f:
        f.writelines(lines)

    print("   🔧 Updated Doxyfile:")
    print(f"      INPUT = {input_path}")
    print(f"      OUTPUT_DIRECTORY = {output_path}")


def run_doxygen_for_repo(repo_name: str, repo_source_dir: str, output_dir: str):
    print(f"🚀 Running Doxygen for '{repo_name}'...")

    if not os.path.exists(repo_source_dir):
        print(f"❌ Repo folder not found: {repo_source_dir}")
        return

    os.makedirs(output_dir, exist_ok=True)
    update_doxyfile(repo_source_dir, output_dir)

    try:
        subprocess.check_call(["doxygen", DOXYFILE_PATH])
        print(f"✅ Doxygen finished successfully for {repo_name}")
    except Exception as e:
        print(f"❌ Doxygen failed for {repo_name}: {e}")


def extract_dependencies_for_repo(repo_name: str, repo_source_dir: str, xml_dir: str):
    if not os.path.exists(xml_dir):
        print(f"❌ XML directory not found for {repo_name}: {xml_dir}")
        return {}

    index_path = os.path.join(xml_dir, "index.xml")
    if not os.path.exists(index_path):
        print(f"❌ index.xml missing for {repo_name}: {index_path}")
        return {}

    print(f"   📄 Parsing {index_path}")
    index_tree = ET.parse(index_path)
    file_compounds = index_tree.findall(".//compound[@kind='file']")
    print(f"   🔍 Found {len(file_compounds)} file entries for {repo_name}")

    deps = {}

    for comp in file_compounds:
        refid = comp.get("refid")
        if not refid:
            continue

        detail_xml_name = refid + ".xml"
        detail_xml = os.path.join(xml_dir, detail_xml_name)

        # ⛔ Skip known faulty XML files deterministically
        if repo_name in SKIP_XML_FILES and detail_xml_name in SKIP_XML_FILES[repo_name]:
            print(f"   ⏭ Skipping known-bad XML file: {detail_xml_name}")
            continue
        if not os.path.exists(detail_xml):
            print(f"   ⚠ Missing XML for refid={refid}")
            continue

        try:
            tree = ET.parse(detail_xml)
            root = tree.getroot()

            loc = root.find(".//location")
            if loc is not None and "file" in loc.attrib:
                raw = loc.attrib["file"]
                file_path = make_repo_relative(raw, repo_source_dir)
            else:
                name_node = comp.find("name")
                if name_node is None or not name_node.text:
                    continue
                file_path = name_node.text.strip()

            if not is_source_file(file_path):
                continue

            includes = root.findall(".//includes")
            if not includes:
                includes = root.findall(".//dox:includes", DOXYGEN_NAMESPACE)

            deps[file_path] = sorted({
                os.path.basename(inc.text.strip())
                for inc in includes
                if inc.text
            })

        except ET.ParseError as e:
            print(f"   ❌ XML parse error in {detail_xml}: {e}")
            # record the faulty file
            FAULTY_XML_FILES.append({
                "repo": repo_name,
                "file": detail_xml,
                "error": str(e)
            })
            continue   # skip and continue normally


    return deps


# -------------------------------------------------------------------
# 1️⃣ RUN DOXYGEN FOR SELECTED OR ALL REPOS
# -------------------------------------------------------------------

def run_doxygen_for_all_repos():
    repos = []

    if REPOS_TO_RERUN:
        print("🔁 Re-processing only:", REPOS_TO_RERUN)
        repos = REPOS_TO_RERUN
    else:
        repos = [
            entry for entry in os.listdir(REPOS_ROOT)
            if os.path.isdir(os.path.join(REPOS_ROOT, entry))
        ]

    for repo_name in repos:

        if repo_name in DOXYGEN_BLACKLIST:
            print(f"⏭ Skipping blacklisted repo (Doxygen crash): {repo_name}")
            continue

        repo_path = os.path.join(REPOS_ROOT, repo_name)
        output_dir = os.path.join(DOXYGEN_OUTPUT_ROOT, repo_name)
        print(f"\n📁 Running Doxygen for repository: {repo_name}")
        run_doxygen_for_repo(repo_name, repo_path, output_dir)


# -------------------------------------------------------------------
# 2️⃣ EXTRACT DEPS FOR SELECTED OR ALL REPOS
# -------------------------------------------------------------------

def extract_dependencies_all():
    all_dependencies = {}

    repos = []

    if REPOS_TO_RERUN:
        print("🔁 Extracting dependencies only for:", REPOS_TO_RERUN)
        repos = REPOS_TO_RERUN
    else:
        repos = [
            entry for entry in os.listdir(REPOS_ROOT)
            if os.path.isdir(os.path.join(REPOS_ROOT, entry))
        ]

    for repo_name in repos:

        if repo_name in DOXYGEN_BLACKLIST:
            print(f"⏭ Skipping blacklisted repo (Doxygen crash): {repo_name}")
            continue
        repo_path = os.path.join(REPOS_ROOT, repo_name)
        xml_dir = os.path.join(DOXYGEN_OUTPUT_ROOT, repo_name, "xml")

        print(f"\n📁 Extracting dependencies for repository: {repo_name}")
        repo_deps = extract_dependencies_for_repo(repo_name, repo_path, xml_dir)
        all_dependencies[repo_name] = repo_deps

    with open("dependencies_all.json", "w", encoding="utf-8") as f:
        json.dump(all_dependencies, f, indent=4)

    print("\n🎉 Saved multi-repo dependencies to dependencies_all.json")

        # save faulty XML files report
    with open("faulty_xml_files.json", "w", encoding="utf-8") as f:
        json.dump(FAULTY_XML_FILES, f, indent=4)

    print(f"📝 Saved faulty XML report to faulty_xml_files.json")



# -------------------------------------------------------------------
# MAIN
# -------------------------------------------------------------------

if __name__ == "__main__":
    # Run doxygen (only for selected repos or all)
    #run_doxygen_for_all_repos()

    # Extract dependencies
    extract_dependencies_all()

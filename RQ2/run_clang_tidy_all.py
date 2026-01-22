#!/usr/bin/env python3
import subprocess
import os
from pathlib import Path

# --- Config ---
REPOS_DIR = Path("repos")
OUTPUT_DIR = Path("clang_tidy_output")
CLANG_TIDY_CMD = r"C:\Program Files\LLVM\bin\clang-tidy.exe"
MAX_FILES = 1000

def find_cpp_files(repo_path: Path):
    """Recursively collect C/C++ source files."""
    exts = {".cpp", ".cc", ".cxx", ".c"}
    files = []
    for root, dirs, fs in os.walk(repo_path):
        if ".git" in dirs:
            dirs.remove(".git")
        for f in fs:
            if Path(f).suffix.lower() in exts:
                files.append(Path(root) / f)
    return files


def run_clang_tidy(repo_path: Path, files, output_path: Path):
    """Run clang-tidy on given files and save filtered output."""
    with open(output_path, "w", encoding="utf-8") as out:
        out.write(f"=== clang-tidy run for {repo_path.name} ===\n")
        for i, file_path in enumerate(files[:MAX_FILES]):
            rel = file_path.relative_to(repo_path)
            print(f"   ▶️ [{repo_path.name}] Running on {rel}")
            out.write(f"\n--- File: {rel} ---\n")

            try:
                result = subprocess.run(
                    [CLANG_TIDY_CMD, str(rel), "--"],
                    cwd=repo_path,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=120  # seconds per file
                )

                # --- 🔍 Filter clang-diagnostic blocks ONLY ---
                filtered_lines = []
                skip_clang_diag = False

                for line in result.stdout.splitlines():
                    if "[clang-diagnostic-" in line:
                        skip_clang_diag = True
                        continue

                    # Skip snippet lines (" |") ONLY if we're in a clang-diagnostic block
                    if skip_clang_diag:
                        if " |" in line:
                            continue
                        else:
                            skip_clang_diag = False  # end of diagnostic block

                    filtered_lines.append(line)

                out.write("\n".join(filtered_lines) + "\n")

            except subprocess.TimeoutExpired:
                out.write("\n⏱️ Timeout expired\n")
            except Exception as e:
                out.write(f"\n❌ Error: {e}\n")


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)
    for repo in sorted(REPOS_DIR.iterdir()):
        if not repo.is_dir() or repo.name.startswith("."):
            continue

        #if repo.name != "wesql":
        #    continue

        cpp_files = find_cpp_files(repo)
        if not cpp_files:
            print(f"⚪ No C++ files in {repo.name}, skipping")
            continue

        output_file = OUTPUT_DIR / f"{repo.name}.txt"
        run_clang_tidy(repo, cpp_files, output_file)
        print(f"✅ Output saved: {output_file}")

    print("\n✅ All clang-tidy runs complete. Logs in:", OUTPUT_DIR)


if __name__ == "__main__":
    main()

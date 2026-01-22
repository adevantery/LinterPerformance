#!/usr/bin/env python3
import os
import subprocess
from pathlib import Path

# Paths
REPOS_DIR = Path("repos")
MEMORY_CONFIG_DIR = Path("yaml_memory_clang_tidy")
OUTPUT_DIR = Path("clang_tidy_memory_output")
CLANG_TIDY_CMD = r"C:\Program Files\LLVM\bin\clang-tidy.exe"  # adjust if needed

# Search extensions
SRC_EXTS = {".cpp", ".cc", ".cxx", ".c"}

def find_cpp_files(repo_root: Path):
    """Recursively find all C/C++ files."""
    files = []
    for root, dirs, fs in os.walk(repo_root):
        if ".git" in dirs:
            dirs.remove(".git")
        for f in fs:
            if Path(f).suffix.lower() in SRC_EXTS:
                files.append(Path(root) / f)
    return files


def filter_diagnostics(output: str) -> str:
    """
    Remove clang-diagnostic-* messages and their following code context lines.
    Keeps other valid clang-tidy checks intact.
    """
    filtered_lines = []
    skip_mode = False

    for line in output.splitlines():
        # If this line reports a clang-diagnostic error, start skipping
        if "[clang-diagnostic-" in line:
            skip_mode = True
            continue

        # If currently skipping context lines (the ones showing code with '|')
        if skip_mode:
            if "|" in line.strip():
                continue  # skip associated context lines
            else:
                skip_mode = False  # stop skipping once no longer code context

        filtered_lines.append(line)

    return "\n".join(filtered_lines)


def run_clang_tidy(repo_name: str, repo_root: Path, config_path: Path):
    """Run clang-tidy using the external config file."""
    output_file = OUTPUT_DIR / f"{repo_name}.txt"
    output_file.parent.mkdir(exist_ok=True)

    files = find_cpp_files(repo_root)
    if not files:
        print(f"⚪ No C++ files found in {repo_name}, skipping.")
        return

    print(f"▶️ Running clang-tidy (memory checks) for {repo_name} ({len(files)} files)")
    with open(output_file, "w", encoding="utf-8") as out:
        out.write(f"=== clang-tidy MEMORY CHECKS for {repo_name} ===\n")
        out.write(f"Using config: {config_path}\n\n")

        for file_path in files:
            rel = file_path.relative_to(repo_root)
            out.write(f"\n--- File: {rel} ---\n")
            print(f"   → {rel}")
            try:
                result = subprocess.run(
                    [
                        CLANG_TIDY_CMD,
                        str(rel),
                        f"--config-file={config_path.resolve()}",
                        "--",
                    ],
                    cwd=repo_root,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )

                filtered_output = filter_diagnostics(result.stdout)
                out.write(filtered_output)

            except Exception as e:
                out.write(f"\n❌ Error: {e}\n")

    print(f"✅ Finished {repo_name} → {output_file}")


def main():
    if not Path(CLANG_TIDY_CMD).exists():
        print(f"❌ clang-tidy not found at {CLANG_TIDY_CMD}")
        return

    OUTPUT_DIR.mkdir(exist_ok=True)

    for config in sorted(MEMORY_CONFIG_DIR.glob("*.yaml")):
        repo_name = config.stem.split("__")[0]
        repo_root = REPOS_DIR / repo_name
        if not repo_root.exists():
            print(f"⚠️ Repo {repo_name} not found, skipping.")
            continue
        run_clang_tidy(repo_name, repo_root, config)

    print("\n✅ All memory-focused clang-tidy runs complete.")


if __name__ == "__main__":
    main()

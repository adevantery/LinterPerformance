#!/usr/bin/env python3
import os
import re
from pathlib import Path
from collections import defaultdict, Counter
import json
from memory_checks import MEMORY_CHECKS

ORIGINAL_OUTPUT_DIR = Path("clang_tidy_output")
MEMORY_OUTPUT_DIR = Path("clang_tidy_memory_output")
OUTPUT_FILE_FILES = Path("per_file_detailed_check_report.json")
OUTPUT_FILE_REPOS = Path("per_repository_detailed_check_report.json")

REPO_ROOT = Path("repos")

CHECK_PATTERN = re.compile(r"\[([a-zA-Z0-9_.\-,]+)\]")

with open("clang_tidy_check_index.json", "r", encoding="utf-8") as f:
    VALID_CLANG_TIDY_CHECKS = set(json.load(f).keys())


def count_loc(path: Path) -> int:
    loc = 0
    inside_block_comment = False

    if not path.exists():
        return 0

    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            stripped = line.strip()

            if not stripped:
                continue

            if "/*" in stripped:
                inside_block_comment = True
            if inside_block_comment:
                if "*/" in stripped:
                    inside_block_comment = False
                continue

            if stripped.startswith("//"):
                continue

            loc += 1

    return loc


def extract_checks(line):
    checks = []
    matches = CHECK_PATTERN.findall(line)
    for m in matches:
        for token in m.split(","):
            token = token.strip()
            if not token or token.startswith("clang-diagnostic") or token.startswith("-W"):
                continue
            if token in VALID_CLANG_TIDY_CHECKS:
                checks.append(token)
    return checks


def parse_per_file(file_path):
    per_file = defaultdict(Counter)
    current_file = None

    with file_path.open(encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("--- File: "):
                current_file = (
                    line.replace("--- File: ", "")
                        .replace(" ---", "")
                        .strip()
                )
                continue

            if current_file is None:
                continue

            for check in extract_checks(line):
                per_file[current_file][check] += 1

    return per_file


def summarize_check_set(counter: Counter):
    """Return dict with memory_checks and counts."""
    if not counter:
        return {
            "memory_checks": [],
            "checks_with_counts": {}
        }

    unique = set(counter.keys())
    memory_only = sorted(c for c in unique if c in MEMORY_CHECKS)

    return {
        "memory_checks": memory_only,
        "checks_with_counts": dict(counter)
    }


def main():
    orig_files = {f.stem: f for f in ORIGINAL_OUTPUT_DIR.glob("*.txt")}
    mem_files  = {f.stem: f for f in MEMORY_OUTPUT_DIR.glob("*.txt")}
    repos = sorted(set(orig_files) | set(mem_files))

    per_file_output = {}
    per_repo_output = {}

    for repo in repos:
        repo_dict_files = {}  # per-file output
        repo_orig_agg = Counter()
        repo_mem_agg = Counter()

        orig_data = parse_per_file(orig_files[repo]) if repo in orig_files else {}
        mem_data  = parse_per_file(mem_files[repo]) if repo in mem_files else {}

        all_files = sorted(set(orig_data) | set(mem_data))

        for filename in all_files:
            source_path = REPO_ROOT / repo / filename
            loc = count_loc(source_path)

            orig_counts = orig_data.get(filename, Counter())
            mem_counts  = mem_data.get(filename, Counter())

            # Aggregate for repo summary
            repo_orig_agg.update(orig_counts)
            repo_mem_agg.update(mem_counts)

            repo_dict_files[filename] = {
                "loc": loc,
                "original_configuration": summarize_check_set(orig_counts),
                "augmented_configuration": summarize_check_set(mem_counts),
            }

        # Repo-level summary
        per_repo_output[repo] = {
            "original_configuration": summarize_check_set(repo_orig_agg),
            "augmented_configuration": summarize_check_set(repo_mem_agg)
        }

        per_file_output[repo] = repo_dict_files

    # Write per-file JSON
    with OUTPUT_FILE_FILES.open("w", encoding="utf-8") as out:
        json.dump(per_file_output, out, indent=2)

    # Write per-repo JSON
    with OUTPUT_FILE_REPOS.open("w", encoding="utf-8") as out:
        json.dump(per_repo_output, out, indent=2)

    print(f"\n✅ Saved per-file report to {OUTPUT_FILE_FILES}")
    print(f"✅ Saved per-repository report to {OUTPUT_FILE_REPOS}")


if __name__ == "__main__":
    main()

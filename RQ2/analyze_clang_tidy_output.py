#!/usr/bin/env python3
import os
import re
import json
from pathlib import Path
from collections import Counter
import csv
from memory_checks import MEMORY_CHECKS
import yaml  # NEW

# === Paths ===
ORIGINAL_OUTPUT_DIR = Path("clang_tidy_output")
MEMORY_OUTPUT_DIR = Path("clang_tidy_memory_output")
CHECK_INDEX_PATH = Path("clang_tidy_check_index.json")

# NEW: folder where config files are stored
CONFIG_DIR = Path("yaml_main_clang_tidy")

# === ANSI Colors ===
GREEN = "\033[32m"
BLUE = "\033[36m"
WHITE = "\033[0m"
RESET = "\033[0m"

# === Utility functions ===
def load_valid_checks():
    """Load valid clang-tidy checks from index."""
    if not CHECK_INDEX_PATH.exists():
        print(f"⚠️ {CHECK_INDEX_PATH} not found — continuing unvalidated.")
        return set()
    with open(CHECK_INDEX_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return set(data.keys())


def extract_checks_from_line(line: str, valid_checks: set):
    """Extract valid check names from a line like [bugprone-unused-return-value,-warnings-as-errors]."""
    matches = re.findall(r"\[([a-zA-Z0-9_.\-,]+)\]", line)
    results = []
    for group in matches:
        for token in group.split(","):
            token = token.strip()
            if not token or token.startswith("-W") or token.startswith("clang-diagnostic"):
                continue
            if not valid_checks or token in valid_checks:
                results.append(token)
    return results


def parse_output_file(file_path: Path, valid_checks: set):
    """Return a Counter of all detected checks in a clang-tidy output file."""
    counter = Counter()
    with open(file_path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            for check in extract_checks_from_line(line, valid_checks):
                counter[check] += 1
    return counter

def normalize_repo_name(name: str) -> str:
    # normalize unicode
    name = name.strip().lower()

    # Replace exotic dashes with ASCII hyphen
    name = name.replace("–", "-").replace("—", "-").replace("−", "-")

    # Remove everything except letters, digits, and hyphens
    name = re.sub(r"[^a-z0-9\-]", "", name)

    return name



# ================================================================
# === NEW: DISCOVER YAML CONFIGS BASED ON FILENAME FIRST WORD ====
# ================================================================
def discover_configs():
    """
    Discover repo configs in main_clang_tidy by filename rule:
        repo name = text before the first '__'
    Example:
        MediaElch__.clang-tidy.yaml → 'MediaElch'
        bitcoin__src__.clang-tidy.yaml → 'bitcoin'
    """
    mapping = {}
    for f in CONFIG_DIR.glob("*.y*ml"):
        name = f.stem  # e.g. 'bitcoin__src__.clang-tidy'
        raw_repo = name.split("__")[0].strip()
        repo_key = normalize_repo_name(raw_repo)
        mapping[repo_key] = f
    return mapping



# ==========================================================
# === NEW: PARSE A CLANG-TIDY CONFIG AND BUILD ACTIVATION ===
# ==========================================================
def parse_clang_tidy_config(config_file: Path, all_checks: list):
    """
    Parse a .clang-tidy config into an activation map:
        check_name → -1 | 0 | +1
    """

    activation = {chk: 0 for chk in all_checks}

    if not config_file or not config_file.exists():
        return activation

    with open(config_file, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    if not config or "Checks" not in config:
        return activation

    raw = config.get("Checks", [])
    entries = []

    """# --- DEBUG RAW CONTENT ---
    print("\n--- DEBUG: RAW CHECKS FROM YAML ---")
    print("config_file =", config_file.name)
    print("RAW type:", type(raw))
    print("RAW value:", raw)
    if isinstance(raw, list):
        print("List elements:")
        for idx, item in enumerate(raw):
            print(f"  [{idx}] type={type(item)} value={repr(item)}")
    else:
        print("RAW is not list")"""

    # =====================================================
    #   FIXED YAML LIST HANDLING WITH NEWLINE SPLITTING
    # =====================================================
    if isinstance(raw, list):
        for item in raw:
            if item is None:
                continue

            # Always convert to string
            text = str(item)

            # SPLIT LIST ITEMS ON NEWLINES  <-- THE FIX
            subparts = re.split(r"[\n\r]+", text)

            for sub in subparts:
                tok = sub.strip()
                if tok and not tok.startswith("#"):
                    entries.append(tok)

    else:
        # STRING MODE
        txt = str(raw)
        txt = txt.replace("[", " ").replace("]", " ")
        txt = txt.replace("\n", ",")
        for part in re.split(r"[,\s]+", txt):
            tok = part.strip()
            if tok and not tok.startswith("#"):
                entries.append(tok)

    """# --- DEBUG AFTER PARSING ---
    print("\n--- DEBUG: PARSED ENTRIES ---")
    for e in entries:
        print("  entry:", repr(e))
    print("Total entries:", len(entries))"""

    # =====================================================
    #       APPLY CHECK ACTIVATION RULES
    # =====================================================

    for token in entries:
        neg = token.startswith("-")
        pattern = token[1:] if neg else token

        if pattern == "*":
            for chk in all_checks:
                activation[chk] = -1 if neg else 1
            continue

        if pattern.endswith("-*"):
            prefix = pattern[:-1]
            for chk in all_checks:
                if chk.startswith(prefix):
                    activation[chk] = -1 if neg else 1
            continue
        
        if pattern.endswith("*"):
            prefix = pattern[:-1]
            for chk in all_checks:
                if chk.startswith(prefix):
                    activation[chk] = -1 if neg else 1
            continue


        if pattern in activation:
            activation[pattern] = -1 if neg else 1

    """    # --- DEBUG ACTIVATION ---
    nonzero = {k: v for k, v in activation.items() if v != 0}
    print("\n--- DEBUG: ACTIVATION SUMMARY ---")
    print("Total non-zero:", len(nonzero))
    print("First 20 entries:", list(nonzero.items())[:20])"""

    return activation




# ======================
# === ORIGINAL SCRIPT ===
# ======================
def main():
    valid_checks = load_valid_checks()

    orig_files = {f.stem: f for f in ORIGINAL_OUTPUT_DIR.glob("*.txt")}
    mem_files = {f.stem: f for f in MEMORY_OUTPUT_DIR.glob("*.txt")}
    shared_repos = sorted(set(orig_files) & set(mem_files))
    shared_repos = sorted(shared_repos, key=str.lower)


    if not shared_repos:
        print("⚪ No matching repos found between original and memory outputs.")
        return

    summary = []

    for repo in shared_repos:
        orig_file = orig_files[repo]
        mem_file = mem_files[repo]

        orig_counts = parse_output_file(orig_file, valid_checks)
        mem_counts = parse_output_file(mem_file, valid_checks)

        orig_memory = {c for c in orig_counts if c in MEMORY_CHECKS}
        mem_memory = {c for c in mem_counts if c in MEMORY_CHECKS}
        shared_mem = orig_memory & mem_memory
        new_mem = mem_memory - orig_memory

        print(f"\n=== {repo} =====================================")

        # --- Original run ---
        print(f"\n[ ORIGINAL CONFIGURATION RUN ]")
        for check, count in sorted(orig_counts.items()):
            color = GREEN if check in MEMORY_CHECKS else WHITE
            print(f"{color}{check:<50s}{RESET} : {count}")

        print(f"→ Total unique checks: {len(orig_counts)}")
        print(f"→ Memory-related checks: {len(orig_memory)}")

        # --- Memory-only run ---
        print(f"\n[ MEMORY-ONLY RUN ]")
        for check, count in sorted(mem_counts.items()):
            if check in shared_mem:
                color = GREEN
            elif check in new_mem:
                color = BLUE
            else:
                color = WHITE
            print(f"{color}{check:<50s}{RESET} : {count}")

        print(f"→ Total unique checks: {len(mem_counts)}")
        print(f"→ Memory-related checks: {len(mem_memory)}")
        print(f"→ New memory-only activations: {len(new_mem)}")

        summary.append((repo, len(orig_counts), len(orig_memory),
                        len(mem_counts), len(new_mem)))

    # --- Summary table ---
    print("\n================== SUMMARY ==================")
    print(f"{'Repository':25s} | {'OrigChecks':>10s} | {'OrigMem':>8s} | {'MemChecks':>10s} | {'NewMem':>8s}")
    print("-" * 70)
    for repo, o_total, o_mem, m_total, new_mem in summary:
        print(f"{repo:25s} | {o_total:10d} | {o_mem:8d} | {m_total:10d} | {new_mem:8d}")

    csv_path = Path("combined_memory_analysis.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Repository", "OrigChecks", "OrigMem", "MemChecks", "NewMem"])
        for row in summary:
            writer.writerow(row)

    print(f"\n📄 Summary saved to {csv_path}")

    # ==========================================================
    # === NEW: CHECK × REPO ACTIVATION MATRIX GENERATION ========
    # ==========================================================
    print("\n📘 Generating check activation matrix...")

    all_checks_sorted = sorted(valid_checks)

    # Discover all config files (first-word rule)
    config_map = discover_configs()

    print("\n--- CONFIG MAP CONTENTS ---")
    for k, v in config_map.items():
        print(f"  config key = '{k}'  →  file = '{v.name}'")



    # Build activation maps for every repo
    activation_by_repo = {}
    for repo in shared_repos:
        repo_key = normalize_repo_name(repo)
        print(f"Repo '{repo}' normalized to '{repo_key}'  → config exists? ", repo_key in config_map)
        config_file = config_map.get(repo_key)
        activation_by_repo[repo] = parse_clang_tidy_config(config_file, all_checks_sorted)

    # Write matrix CSV
    matrix_path = Path("clang_tidy_check_matrix.csv")
    with open(matrix_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Check"] + shared_repos)
        for chk in all_checks_sorted:
            row = [chk] + [activation_by_repo[r][chk] for r in shared_repos]
            writer.writerow(row)

    print(f"📄 Matrix saved to clang_tidy_check_matrix.csv")
    print("\n✅ Combined analysis complete.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path
import json
from memory_checks import MEMORY_CHECKS

JSON_INPUT = Path("per_file_detailed_check_report.json")
CSV_MATRIX = Path("memory_check_matrix.csv")
CSV_COMBINED = Path("combined_memory_analysis.csv")


# ------------------------------------------------------------
# 1. Build memory check matrix from JSON
# ------------------------------------------------------------
def generate_memory_matrix_from_json(
    json_path=JSON_INPUT,
    output_csv=CSV_MATRIX
):
    print("🔍 Loading JSON report:", json_path)

    if not json_path.exists():
        print("❌ JSON report not found:", json_path)
        return

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    matrix = {}

    for repo, files in data.items():
        for filename, info in files.items():

            memory_checks = set(info.get("memory_checks", []))

            if not memory_checks:
                continue  # skip files with zero memory checks

            row_key = f"{repo}/{filename}"

            # Construct 0/1 presence vector for heatmap
            row = {
                check: int(check in memory_checks)
                for check in MEMORY_CHECKS
            }

            # Also store LOC if needed later
            row["LOC"] = info.get("loc", 0)

            matrix[row_key] = row

    if not matrix:
        print("⚪ No memory checks found in JSON.")
        return

    df = pd.DataFrame.from_dict(matrix, orient="index")
    df.index.name = "File"

    df.to_csv(output_csv)

    print(f"✅ Memory matrix saved to {output_csv}\n")


# ------------------------------------------------------------
# 2. Plot memory heatmap (same as before but using LOC column)
# ------------------------------------------------------------
def plot_memory_heatmap(csv_path=CSV_MATRIX):
    print("🔍 Loading memory matrix for heatmap...")

    df = pd.read_csv(csv_path)
    if df.empty:
        print("⚪ CSV is empty — no memory checks to plot.")
        return

    df = df.set_index("File")

    # Remove LOC before plotting
    if "LOC" in df.columns:
        df = df.drop(columns=["LOC"])

    df = df.apply(pd.to_numeric, errors="coerce").fillna(0)

    # Remove columns that are NEVER triggered
    sum_per_check = df.sum(axis=0)
    to_keep = sum_per_check[sum_per_check > 0].index.tolist()
    to_drop = sum_per_check[sum_per_check == 0].index.tolist()

    if to_drop:
        print("⚠️ Excluding unused checks:")
        for c in sorted(to_drop):
            print("   -", c)
        df = df[to_keep]

    if df.empty:
        print("⚪ After removing unused checks, nothing remains to plot.")
        return

    data = df.values
    files = df.index.tolist()
    checks = df.columns.tolist()

    fig, ax = plt.subplots(
        figsize=(max(10, len(checks) * 0.35),
                 max(8, len(files) * 0.25))
    )

    heatmap = ax.imshow(data, aspect="auto", cmap="Blues")

    cbar = plt.colorbar(heatmap)
    cbar.set_label("Memory Check Triggered (0/1)")

    ax.set_xticks(np.arange(len(checks)))
    ax.set_yticks(np.arange(len(files)))

    ax.set_xticklabels(checks, rotation=90, fontsize=7)
    ax.set_yticklabels(files, fontsize=7)

    ax.set_xlabel("Memory Checks")
    ax.set_ylabel("Files")
    ax.set_title("Memory Check Activation Heatmap")

    plt.tight_layout()
    plt.savefig("memory_check_heatmap.png", dpi=300)
    plt.show()

    print("✅ Heatmap saved to memory_check_heatmap.png")
    if to_drop:
        print(f"ℹ️ {len(to_drop)} checks were excluded.")


# ------------------------------------------------------------
# 3. (Optional) Existing combined comparison plot untouched
# ------------------------------------------------------------
def plot_combined_results(csv_path=CSV_COMBINED):
    if not csv_path.exists():
        print(f"❌ CSV not found: {csv_path}")
        return

    df = pd.read_csv(csv_path)
    if df.empty:
        print("⚪ CSV file is empty.")
        return
    
    df["Repository"] = df["Repository"].astype(str).str.strip()
    df = df.sort_values(by="Repository", key=lambda col: col.str.lower()).reset_index(drop=True)

    repos = df["Repository"]
    x = np.arange(len(repos))
    width = 0.35

    orig_total = df["OrigChecks"]
    orig_mem = df["OrigMem"]

    mem_total = df["MemChecks"]
    mem_mem_common = df["OrigMem"]
    mem_mem_new = df["NewMem"]

    mem_non_memory = mem_total - (mem_mem_common + mem_mem_new)
    orig_non_memory = orig_total - orig_mem

    TOTAL_MEMORY_CHECKS = len(MEMORY_CHECKS)

    fig, ax = plt.subplots(figsize=(14, 7))

    ax.bar(
        x - width / 2, orig_mem, width,
        color="#117733",
        edgecolor="black", linewidth=0.8,
        label="Common Memory-impactful Checks"
    )
    ax.bar(
        x - width / 2, orig_non_memory, width,
        bottom=orig_mem,
        color="#dddddd",
        edgecolor="black", linewidth=0.8,
        label="Non-Memory-impactful Checks"
    )

    ax.bar(
        x + width / 2, mem_mem_common, width,
        color="#117733",
        edgecolor="black", linewidth=0.8,
    )
    ax.bar(
        x + width / 2, mem_mem_new, width,
        bottom=mem_mem_common,
        color="#88CCEE",
        edgecolor="black", linewidth=0.8,
        label="New Memory-impactful Checks"
    )

    ax.axhline(
        y=TOTAL_MEMORY_CHECKS,
        color="#88CCEE",
        linestyle="--",
        linewidth=1.5,
        label=f"Total Memory-impactful Checks ({TOTAL_MEMORY_CHECKS})"
    )
    
    short_labels = [name[:3].lower()  for name in repos]


    #ax.set_xlabel("Repositories", fontsize=12)
    ax.set_ylabel("Number of unique checks", fontsize=12)

    ax.set_xticks(x)
    ax.set_xticklabels(short_labels, rotation=45, ha="right")

    ax.legend(loc="upper left", fontsize=9)
    ax.grid(axis="y", linestyle="--", alpha=0.6)

    plt.tight_layout()
    plt.savefig("clang_tidy_comparison.png", dpi=300)
    plt.show()

    print("✅ Graph saved to 'clang_tidy_comparison.png' and displayed.")


# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------
if __name__ == "__main__":
    generate_memory_matrix_from_json()
    #plot_memory_heatmap(CSV_MATRIX)
    
    plot_combined_results(CSV_COMBINED)
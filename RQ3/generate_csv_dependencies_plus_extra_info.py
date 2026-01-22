import csv
import json
from pathlib import Path

MATRIX_CSV = "memory_check_matrix.csv"
DEPENDENCIES_JSON = "dependencies_all.json"
OUTPUT_CSV = "file_level_summary.csv"


def normalize_path(p: str) -> str:
    return p.replace("\\", "/").lstrip("/")


# -----------------------
# Load dependencies (KEEP NESTED)
# -----------------------
with open(DEPENDENCIES_JSON, "r", encoding="utf-8") as f:
    dependencies = json.load(f)


# -----------------------
# Process matrix CSV
# -----------------------
rows_out = []

with open(MATRIX_CSV, "r", encoding="utf-8") as f:
    reader = csv.reader(f)
    header = next(reader)

    file_col = 0

    # Only real clang-tidy checks
    check_indices = [
        i for i, name in enumerate(header)
        if "-" in name and i != file_col
    ]

    loc_index = header.index("LOC") if "LOC" in header else None

    for row in reader:
        # ---- Normalize path ----
        raw_path = row[file_col]
        file_path = normalize_path(raw_path)

        # ---- Unique active checks ----
        active_checks = {
            header[i]
            for i in check_indices
            if row[i] not in ("", "0", "False", "false")
        }

        # ---- LOC ----
        loc = row[loc_index] if loc_index is not None else None

        # ---- Repository + relative path ----
        parts = file_path.split("/", 1)
        repo_group = parts[0]
        relative_path = parts[1] if len(parts) > 1 else ""

        # ---- Dependencies ----
        dep_count = 0
        if repo_group in dependencies:
            dep_count = len(dependencies[repo_group].get(relative_path, []))

        rows_out.append([
            file_path,
            len(active_checks),
            loc,
            dep_count,
            repo_group
        ])


# -----------------------
# Write output
# -----------------------
with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow([
        "file_path",
        "unique_check_count",
        "LOC",
        "dependency_count",
        "repository_group"
    ])
    writer.writerows(rows_out)

print(f"✔ CSV written to {OUTPUT_CSV}")

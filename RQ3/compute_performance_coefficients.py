
from typing import Optional


#!/usr/bin/env python3
"""
compute_performance_coefficients.py

Convert summary_metrics.csv into a table of performance coefficients
(time, energy, memory pressure) for baseline vs variant runs.

Coefficient definition:
  coeff = variant / baseline

Values > 1.0 indicate degradation
Values < 1.0 indicate improvement
"""

import csv
import argparse
from pathlib import Path
from typing import Dict, Tuple


TIME_COL = "time_s_robust_mean"
ENERGY_COL = "TOTAL_ENERGY_J_robust_mean"
MEM_COL = "MEM_POS_INCREASE_robust_mean"


def split_baseline_variant(test_name: str) -> Tuple[str, Optional[str]]:
    """
    Split test_name into (benchmark, optimization).
    Baseline has optimization = None.
    """
    if "-" not in test_name:
        return test_name, None

    base, opt = test_name.split("-", 1)
    return base, opt


def load_summary(csv_path: Path) -> Dict[str, dict]:
    rows = {}
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows[row["test_name"]] = row
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute performance coefficients from summary CSV")
    ap.add_argument("summary_csv", type=Path, help="Path to summary_metrics.csv")
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output CSV (default: performance_coefficients.csv next to input)",
    )
    args = ap.parse_args()

    summary = load_summary(args.summary_csv)

    out_csv = args.out or args.summary_csv.parent / "performance_coefficients.csv"
    
    rows_out = []

    test_names = list(summary.keys())

    for baseline in test_names:
        baseline_row = summary[baseline]

        for variant in test_names:
            if not variant.startswith(baseline + "-"):
                continue

            variant_row = summary[variant]
            opt = variant[len(baseline) + 1:]

            # --- compute coefficients HERE ---
            t_base = float(baseline_row[TIME_COL])
            t_var  = float(variant_row[TIME_COL])

            e_base = float(baseline_row[ENERGY_COL])
            e_var  = float(variant_row[ENERGY_COL])

            m_base = float(baseline_row[MEM_COL])
            m_var  = float(variant_row[MEM_COL])

            rows_out.append({
                "benchmark": baseline,
                "optimization": opt,
                "time_coeff": t_var / t_base if t_base > 0 else float("nan"),
                "energy_coeff": e_var / e_base if e_base > 0 else float("nan"),
                "memory_coeff": m_var / m_base if m_base > 0 else float("nan"),
                "time_baseline": t_base,
                "time_variant": t_var,
                "energy_baseline": e_base,
                "energy_variant": e_var,
                "memory_baseline": m_base,
                "memory_variant": m_var,
            })


    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows_out[0].keys())
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"✅ Performance coefficients written to: {out_csv.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

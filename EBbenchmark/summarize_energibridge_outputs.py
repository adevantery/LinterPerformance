#!/usr/bin/env python3
"""summarize_energibridge_outputs.py

Summarize EnergiBridge experiment outputs produced by `measure_energibridge.py`.

What it does
- Finds the *latest* experiment folder under ./output/ (by timestamp folder name or mtime).
- For each merged per-test CSV in that folder (e.g., output/<timestamp>/<test>.csv):
  - Reconstructs per-run metrics by grouping rows by __test_run_id.
  - Computes per-run:
      * elapsed time (seconds): from __elapsed_s (added by the runner)
      * memory pressure (bytes): cumulative positive USED_MEMORY deltas
      * package energy (J): last(PACKAGE_ENERGY) - first(PACKAGE_ENERGY)
      * dram energy (J): last(DRAM_ENERGY) - first(DRAM_ENERGY)
  - Applies robust outlier filtering (MAD / IQR) to reduce the impact of "10×" runs.
  - Produces a single CSV summary with robust means + medians.

Assumptions / Notes
- Memory is summarized using *memory pressure* rather than peak values.
  For each run, we compute the cumulative positive increase of USED_MEMORY
  over time, which reflects allocation pressure while being less sensitive
  to background system noise. Peak-to-peak amplitude is reported as a
  secondary sanity metric.
- Energy is computed as delta of RAPL-style monotonic counters (last-first).
- Time comes from __elapsed_s written by the runner (elapsed time of the EnergiBridge invocation).
  If __elapsed_s is missing, the script tries to fall back to execution_plan.csv.

Usage
  python summarize_energibridge_outputs.py

Optional flags
  --output-root OUTPUT_ROOT   (default: ./output)
  --experiment-dir DIR        (use a specific experiment folder instead of "latest")
  --out-csv PATH              (default: <experiment-dir>/summary_metrics.csv)
  --no-outlier-filter         (disable filtering)
  --mad-z 3.5                 (MAD modified-z threshold)
  --iqr-k 1.5                 (IQR multiplier)

The output summary CSV contains one row per test.

"""

from __future__ import annotations

import argparse
import csv
import math
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


# -----------------------------
# Robust statistics
# -----------------------------

def _to_float(x: object) -> Optional[float]:
    if x is None:
        return None
    try:
        s = str(x).strip()
        if s == "":
            return None
        # common CSV cases: 'nan', 'NaN'
        v = float(s)
        if math.isnan(v) or math.isinf(v):
            return None
        return v
    except Exception:
        return None


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    """Linear-interpolated percentile for already-sorted values."""
    if not sorted_vals:
        raise ValueError("percentile() needs non-empty input")
    if p <= 0:
        return float(sorted_vals[0])
    if p >= 100:
        return float(sorted_vals[-1])

    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(sorted_vals[int(k)])
    d0 = sorted_vals[int(f)] * (c - k)
    d1 = sorted_vals[int(c)] * (k - f)
    return float(d0 + d1)


def _mad_based_keep_mask(values: Sequence[float], z_thresh: float) -> List[bool]:
    """Return keep-mask using modified z-score based on MAD."""
    if not values:
        return []
    m = median(values)
    abs_dev = [abs(v - m) for v in values]
    mad = median(abs_dev)
    if mad == 0:
        # can't compute; caller will fall back to IQR
        return [True] * len(values)

    keep: List[bool] = []
    for v in values:
        mz = 0.6745 * (v - m) / mad
        keep.append(abs(mz) <= z_thresh)
    return keep


def _iqr_based_keep_mask(values: Sequence[float], k: float) -> List[bool]:
    """Return keep-mask using Tukey IQR fences."""
    if not values:
        return []
    sv = sorted(values)
    q1 = _percentile(sv, 25)
    q3 = _percentile(sv, 75)
    iqr = q3 - q1
    if iqr == 0:
        return [True] * len(values)
    lo = q1 - k * iqr
    hi = q3 + k * iqr
    return [(lo <= v <= hi) for v in values]


def robust_keep_ids(
    run_ids: Sequence[int],
    values: Sequence[float],
    *,
    mad_z: float = 3.5,
    iqr_k: float = 1.5,
) -> set[int]:
    """Return the set of run_ids kept after robust outlier filtering."""
    if len(run_ids) != len(values):
        raise ValueError("run_ids and values length mismatch")
    if len(values) < 5:
        # too few samples to confidently identify outliers
        return set(run_ids)

    # Prefer MAD; if degenerate (MAD=0), fall back to IQR
    m = median(values)
    abs_dev = [abs(v - m) for v in values]
    mad = median(abs_dev)

    if mad != 0:
        mask = _mad_based_keep_mask(values, mad_z)
    else:
        mask = _iqr_based_keep_mask(values, iqr_k)

    return {rid for rid, keep in zip(run_ids, mask) if keep}


def mean(vals: Sequence[float]) -> float:
    if not vals:
        return float("nan")
    return float(sum(vals) / len(vals))


# -----------------------------
# Column detection
# -----------------------------

def _norm_col(name: str) -> str:
    # normalize to compare across EnergiBridge versions
    # e.g. "PACKAGE_ENERGY (J)" -> "PACKAGE_ENERGY_J"
    out = []
    for ch in name.upper():
        if ch.isalnum():
            out.append(ch)
        else:
            out.append("_")
    s = "".join(out)
    while "__" in s:
        s = s.replace("__", "_")
    return s.strip("_")


def find_first_column(fieldnames: Sequence[str], candidates: Sequence[str]) -> Optional[str]:
    """Find first fieldname matching any candidate key (normalized contains-match)."""
    if not fieldnames:
        return None
    norm_map = {fn: _norm_col(fn) for fn in fieldnames}
    cand_norm = [_norm_col(c) for c in candidates]

    for fn, n in norm_map.items():
        for c in cand_norm:
            if c in n:
                return fn
    return None


# -----------------------------
# Per-run aggregation
# -----------------------------

@dataclass
class RunMetrics:
    elapsed_s: Optional[float] = None
    mem_pos_increase: Optional[float] = None
    mem_neg_release: Optional[float] = None
    mem_amplitude: Optional[float] = None
    pkg_energy: Optional[float] = None
    dram_energy: Optional[float] = None


def load_plan_elapsed(plan_csv: Path) -> Dict[Tuple[str, int], float]:
    """Read execution_plan.csv and build mapping (test_name, test_run_id) -> elapsed_s."""
    mapping: Dict[Tuple[str, int], float] = {}
    if not plan_csv.exists():
        return mapping

    with plan_csv.open("r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            name = (row.get("test_name") or "").strip()
            rid = _to_float(row.get("test_run_id"))
            el = _to_float(row.get("elapsed_s"))
            if not name or rid is None or el is None:
                continue
            mapping[(name, int(rid))] = float(el)
    return mapping


def parse_test_csv(
    csv_path: Path,
    plan_elapsed: Dict[Tuple[str, int], float],
) -> Tuple[str, Dict[int, RunMetrics]]:
    """Parse one merged per-test CSV and return (test_name, per_run_metrics)."""

    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise RuntimeError(f"No header in {csv_path}")

        fns = list(reader.fieldnames)

        # Metadata columns added by the runner
        run_id_col = "__test_run_id" if "__test_run_id" in fns else None
        test_name_col = "__test_name" if "__test_name" in fns else None
        elapsed_col = "__elapsed_s" if "__elapsed_s" in fns else None

        # EnergiBridge columns (robust matching)
        pkg_col = find_first_column(fns, ["PACKAGE_ENERGY", "PACKAGE ENERGY"])
        dram_col = find_first_column(fns, ["DRAM_ENERGY", "DRAM ENERGY"])
        mem_col = find_first_column(fns, ["USED_MEMORY", "USED_MEMORY_KB", "USED_MEMORY_BYTES", "USED_MEMORY (KB)", "USED_memory"])

        if run_id_col is None:
            raise RuntimeError(
                f"Missing __test_run_id in {csv_path}. "
                "This summarizer expects CSVs produced by measure_energibridge.py."
            )

        # We'll infer test name from column or fallback to filename stem
        file_test_name = csv_path.stem

        runs: Dict[int, RunMetrics] = {}
        mem_series: Dict[int, List[float]] = {}
        first_pkg, last_pkg = {}, {}
        first_dram, last_dram = {}, {}

        inferred_test_name: Optional[str] = None

        for row in reader:
            rid_f = _to_float(row.get(run_id_col))
            if rid_f is None:
                continue
            rid = int(rid_f)

            if inferred_test_name is None and test_name_col is not None:
                tn = (row.get(test_name_col) or "").strip()
                if tn:
                    inferred_test_name = tn

            rm = runs.get(rid)
            if rm is None:
                rm = RunMetrics()
                runs[rid] = rm

            # time
            if rm.elapsed_s is None:
                if elapsed_col is not None:
                    rm.elapsed_s = _to_float(row.get(elapsed_col))

            # memory
            if mem_col is not None:
                mv = _to_float(row.get(mem_col))
                if mv is not None:
                    mem_series.setdefault(rid, []).append(mv)

            # energy counters
            if pkg_col is not None:
                pv = _to_float(row.get(pkg_col))
                if pv is not None:
                    if rid not in first_pkg:
                        first_pkg[rid] = pv
                    last_pkg[rid] = pv

            if dram_col is not None:
                dv = _to_float(row.get(dram_col))
                if dv is not None:
                    if rid not in first_dram:
                        first_dram[rid] = dv
                    last_dram[rid] = dv

        # finalize
        for rid, rm in runs.items():
            series = mem_series.get(rid)
            if series and len(series) >= 2:
                deltas = [series[i+1] - series[i] for i in range(len(series)-1)]
                rm.mem_pos_increase = sum(d for d in deltas if d > 0)
                rm.mem_neg_release = -sum(d for d in deltas if d < 0)
                rm.mem_amplitude = max(series) - min(series)

            if rid in first_pkg and rid in last_pkg:
                rm.pkg_energy = max(0.0, float(last_pkg[rid] - first_pkg[rid]))
            if rid in first_dram and rid in last_dram:
                rm.dram_energy = max(0.0, float(last_dram[rid] - first_dram[rid]))

        # fallback time from execution_plan.csv
        test_name_final = inferred_test_name or file_test_name
        for rid, rm in runs.items():
            if rm.elapsed_s is None:
                key = (test_name_final, rid)
                if key in plan_elapsed:
                    rm.elapsed_s = float(plan_elapsed[key])

        return test_name_final, runs


# -----------------------------
# Experiment folder selection
# -----------------------------

def parse_timestamp_dirname(name: str) -> Optional[datetime]:
    # expected: YYYY-MM-DD_HH-MM-SS (from measure_energibridge.py)
    try:
        return datetime.strptime(name, "%Y-%m-%d_%H-%M-%S")
    except Exception:
        return None


def find_latest_experiment_dir(output_root: Path) -> Path:
    if not output_root.exists():
        raise FileNotFoundError(f"Output root not found: {output_root}")

    dirs = [p for p in output_root.iterdir() if p.is_dir()]
    if not dirs:
        raise FileNotFoundError(f"No experiment subfolders found under: {output_root}")

    # Prefer timestamp parsing; otherwise use mtime
    scored: List[Tuple[Tuple[int, float], Path]] = []
    for d in dirs:
        dt = parse_timestamp_dirname(d.name)
        if dt is not None:
            # sort by datetime
            scored.append(((1, dt.timestamp()), d))
        else:
            scored.append(((0, d.stat().st_mtime), d))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1]


# -----------------------------
# Main summarization
# -----------------------------

def summarize_experiment_dir(
    exp_dir: Path,
    out_csv: Path,
    *,
    outlier_filter: bool,
    mad_z: float,
    iqr_k: float,
) -> None:
    plan_elapsed = load_plan_elapsed(exp_dir / "execution_plan.csv")

    csv_files = sorted(
        [p for p in exp_dir.glob("*.csv") if p.name.lower() != "execution_plan.csv"],
        key=lambda p: p.name.lower(),
    )
    if not csv_files:
        raise FileNotFoundError(f"No per-test CSV files found in {exp_dir}")

    rows_out: List[Dict[str, object]] = []

    for test_csv in csv_files:
        test_name, runs = parse_test_csv(test_csv, plan_elapsed)

        # Build per-run vectors, dropping missing values
        run_ids = sorted(runs.keys())

        time_vals: List[Tuple[int, float]] = []
        mem_vals: List[Tuple[int, float]] = []
        pkg_vals: List[Tuple[int, float]] = []
        dram_vals: List[Tuple[int, float]] = []
        total_energy_vals: List[Tuple[int, float]] = []

        for rid in run_ids:
            rm = runs[rid]
            if rm.elapsed_s is not None:
                time_vals.append((rid, rm.elapsed_s))
            if rm.mem_pos_increase is not None:
                mem_vals.append((rid, rm.mem_pos_increase))
            if rm.pkg_energy is not None:
                pkg_vals.append((rid, rm.pkg_energy))
            if rm.dram_energy is not None:
                dram_vals.append((rid, rm.dram_energy))

            # total energy only if at least one component exists
            if rm.pkg_energy is not None or rm.dram_energy is not None:
                total = float((rm.pkg_energy or 0.0) + (rm.dram_energy or 0.0))
                total_energy_vals.append((rid, total))

        n_runs = len(run_ids)

        # Outlier filtering: compute an intersection of "good" run IDs across key metrics
        keep_ids = set(run_ids)
        if outlier_filter and n_runs >= 5:
            # Use only metrics that have enough data
            metrics_for_filter: List[List[Tuple[int, float]]] = []
            if len(total_energy_vals) >= 5:
                metrics_for_filter.append(total_energy_vals)
            if len(time_vals) >= 5:
                metrics_for_filter.append(time_vals)
            if len(mem_vals) >= 5:
                metrics_for_filter.append(mem_vals)

            for pairs in metrics_for_filter:
                rids = [rid for rid, _ in pairs]
                vals = [v for _, v in pairs]
                keep_ids &= robust_keep_ids(rids, vals, mad_z=mad_z, iqr_k=iqr_k)

            # If filtering became too aggressive, fall back to keeping all
            # (still report medians as a robust statistic)
            if len(keep_ids) < max(3, int(0.5 * n_runs)):
                keep_ids = set(run_ids)

        def _select(pairs: List[Tuple[int, float]]) -> List[float]:
            return [v for rid, v in pairs if rid in keep_ids]

        def _median(pairs: List[Tuple[int, float]]) -> float:
            vals = [v for _, v in pairs]
            return float(median(vals)) if vals else float("nan")

        # Compute robust means on filtered runs
        time_keep = _select(time_vals)
        mem_keep = _select(mem_vals)
        pkg_keep = _select(pkg_vals)
        dram_keep = _select(dram_vals)
        tot_keep = _select(total_energy_vals)

        # For reporting medians, use *all runs* (median is inherently robust)
        time_med = _median(time_vals)
        mem_med = _median(mem_vals)
        pkg_med = _median(pkg_vals)
        dram_med = _median(dram_vals)
        tot_med = _median(total_energy_vals)


        row = {
            "test_name": test_name,
            "source_csv": str(test_csv.name),
            "runs_total": n_runs,
            "runs_used": len(keep_ids),
            "time_s_robust_mean": mean(time_keep),
            "time_s_median": time_med,
            "MEM_POS_INCREASE_robust_mean": mean(mem_keep),
            "MEM_POS_INCREASE_median": mem_med,
            "PACKAGE_ENERGY_J_robust_mean": mean(pkg_keep),
            "PACKAGE_ENERGY_J_median": pkg_med,
            "DRAM_ENERGY_J_robust_mean": mean(dram_keep),
            "DRAM_ENERGY_J_median": dram_med,
            "TOTAL_ENERGY_J_robust_mean": mean(tot_keep),
            "TOTAL_ENERGY_J_median": tot_med,
        }
        rows_out.append(row)

    # Write summary
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows_out[0].keys()) if rows_out else []
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows_out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Summarize EnergiBridge outputs from latest ./output/<timestamp>/ folder")
    ap.add_argument("--output-root", type=str, default="output", help="Root output directory (default: ./output)")
    ap.add_argument("--experiment-dir", type=str, default=None, help="Use a specific experiment directory")
    ap.add_argument("--out-csv", type=str, default=None, help="Path to output summary CSV")
    ap.add_argument("--no-outlier-filter", action="store_true", help="Disable outlier filtering")
    ap.add_argument("--mad-z", type=float, default=3.5, help="MAD modified-z threshold (default 3.5)")
    ap.add_argument("--iqr-k", type=float, default=1.5, help="IQR fence multiplier (default 1.5)")
    args = ap.parse_args()

    output_root = Path(args.output_root)

    if args.experiment_dir:
        exp_dir = Path(args.experiment_dir)
    else:
        exp_dir = find_latest_experiment_dir(output_root)

    if not exp_dir.exists():
        raise FileNotFoundError(f"Experiment directory not found: {exp_dir}")

    out_csv = Path(args.out_csv) if args.out_csv else (exp_dir / "summary_metrics.csv")

    summarize_experiment_dir(
        exp_dir=exp_dir,
        out_csv=out_csv,
        outlier_filter=not args.no_outlier_filter,
        mad_z=args.mad_z,
        iqr_k=args.iqr_k,
    )

    print(f"✅ Summary written to: {out_csv.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

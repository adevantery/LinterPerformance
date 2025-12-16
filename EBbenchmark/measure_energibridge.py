#!/usr/bin/env python3
"""
EnergiBridge experiment runner (simple, paper-inspired protocol)

Goals
- Take a list of executables + args (your TESTS list or a JSON config)
- Execute each test N times (default 30)
- Cool-down between runs (default 5s)
- Randomize execution order across tests (paper protocol P2)
- Save *all* EnergiBridge CSV output to disk

Output layout (default)
output/<timestamp>/
  execution_plan.csv                     # one row per execution (mapping + timing + filenames)
  <test_name>.csv                        # merged EnergiBridge rows for that test across all runs
  raw/                                   # (optional) per-run raw CSV + cmd output files if --keep-raw

Notes
- This script intentionally keeps things simple: no Docker.
- Inspired by the execution protocol in "Can We Make Code Green?" (30 repetitions, 5s cool-down,
  randomized order, etc.).

Usage
  python measure_energibridge.py --config tests.json
  python measure_energibridge.py --runs 30 --cooldown 5 --energibridge C:\\Tools\\EnergiBridge\\energibridge.exe

tests.json example
{
  "energibridge": "C:\\\\Tools\\\\EnergiBridge\\\\energibridge.exe",
  "runs": 30,
  "cooldown_s": 5,
  "seed": 42,
  "timeout_s": 600,
  "tests": [
    {"name": "wtf-binary", "program": "C:\\\\path\\\\yas-base-test.exe", "args": ["binary"]},
    {"name": "wtf-text",   "program": "C:\\\\path\\\\yas-base-test.exe", "args": ["text"]}
  ]
}
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


# ---------------------------
# Defaults (can be overridden)
# ---------------------------
DEFAULT_RUNS = 30
DEFAULT_COOLDOWN_S = 5
DEFAULT_SEED = 42
DEFAULT_TIMEOUT_S = None  # None = no timeout


# ---------------------------
# Helpers
# ---------------------------
def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_slug(s: str, max_len: int = 80) -> str:
    """
    Make a string safe for use as a filename on Windows/macOS/Linux.
    """
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9._-]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    if not s:
        s = "unnamed"
    return s[:max_len]


def ensure_exists(path: Path, what: str) -> None:
    if not path.exists():
        raise FileNotFoundError(f"{what} not found: {path}")


def fibonacci(n: int) -> int:
    # iterative (fast + no recursion overhead)
    a, b = 0, 1
    for _ in range(max(0, n)):
        a, b = b, a + b
    return a


def warm_up_cpu(fib_index: int = 35) -> float:
    """
    Simple CPU warm-up similar in spirit to measure_Pooja.py, but iterative.
    Returns warm-up duration in seconds.
    """
    t0 = time.perf_counter()
    fibonacci(fib_index)
    t1 = time.perf_counter()
    return t1 - t0


@dataclass(frozen=True)
class TestCase:
    name: str
    program: str
    args: List[str]

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "TestCase":
        if "name" not in d or "program" not in d:
            raise ValueError("Each test must have at least 'name' and 'program'.")
        args = d.get("args", [])
        if args is None:
            args = []
        if not isinstance(args, list):
            raise ValueError(f"'args' must be a list for test '{d.get('name')}'.")
        return TestCase(name=str(d["name"]), program=str(d["program"]), args=[str(x) for x in args])


def load_config(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {}
    p = Path(path)
    ensure_exists(p, "Config file")
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def normalize_tests(tests: Iterable[Dict[str, Any]]) -> List[TestCase]:
    out: List[TestCase] = []
    for t in tests:
        out.append(TestCase.from_dict(t))
    return out


def run_energibridge_to_files(
    energibridge: Path,
    testcase: TestCase,
    out_csv: Path,
    out_cmd: Optional[Path],
    timeout_s: Optional[int],
    cwd: Optional[Path] = None,
) -> Tuple[int, str, str, float]:
    """
    Runs EnergiBridge and writes its CSV output to out_csv (via EnergiBridge --output).

    Returns:
      (returncode, eb_stdout, eb_stderr, elapsed_s)

    We optionally pass "-c <file>" to store the *measured command* output to disk
    (pattern used in measure_Pooja.py). If EnergiBridge doesn't support -c on your
    version, disable --capture-cmd-output.
    """
    cmd: List[str] = [str(energibridge), "--summary", "--output", str(out_csv)]
    if out_cmd is not None:
        cmd += ["-c", str(out_cmd)]
    cmd += [testcase.program] + list(testcase.args)

    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
        timeout=timeout_s,
    )
    t1 = time.perf_counter()
    return proc.returncode, proc.stdout, proc.stderr, (t1 - t0)


def append_run_csv_into_merged(
    raw_csv: Path,
    merged_csv: Path,
    extra_cols: Dict[str, Any],
) -> None:
    """
    Append all rows of raw_csv into merged_csv, preserving all EnergiBridge columns.
    Adds extra_cols as additional columns (appended at the end).

    Header handling:
      - If merged_csv doesn't exist yet, write header (raw header + extra cols)
      - Else, verify raw header matches the already stored header prefix
    """
    with raw_csv.open("r", newline="", encoding="utf-8") as f_in:
        reader = csv.DictReader(f_in)
        if reader.fieldnames is None:
            raise RuntimeError(f"No header found in EnergiBridge CSV: {raw_csv}")
        raw_fields = list(reader.fieldnames)

        merged_exists = merged_csv.exists()
        if not merged_exists:
            merged_fields = raw_fields + list(extra_cols.keys())
            merged_csv.parent.mkdir(parents=True, exist_ok=True)
            with merged_csv.open("w", newline="", encoding="utf-8") as f_out:
                writer = csv.DictWriter(f_out, fieldnames=merged_fields)
                writer.writeheader()
                for row in reader:
                    row_out = dict(row)
                    row_out.update(extra_cols)
                    writer.writerow(row_out)
        else:
            # Read existing header to ensure compatibility
            with merged_csv.open("r", newline="", encoding="utf-8") as f_out_check:
                existing_reader = csv.reader(f_out_check)
                existing_header = next(existing_reader, None)
                if existing_header is None:
                    raise RuntimeError(f"Merged CSV exists but is empty: {merged_csv}")
            # existing_header should be raw_fields + extra cols from earlier runs
            if existing_header[: len(raw_fields)] != raw_fields:
                raise RuntimeError(
                    "EnergiBridge CSV header changed between runs.\n"
                    f"First header: {existing_header[:len(raw_fields)]}\n"
                    f"New header:   {raw_fields}\n"
                    f"Offending raw file: {raw_csv}"
                )

            with merged_csv.open("a", newline="", encoding="utf-8") as f_out:
                writer = csv.DictWriter(f_out, fieldnames=existing_header)
                for row in reader:
                    row_out = dict(row)
                    row_out.update(extra_cols)
                    writer.writerow(row_out)


def write_plan_row(plan_path: Path, row: Dict[str, Any], header: List[str]) -> None:
    plan_exists = plan_path.exists()
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    with plan_path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        if not plan_exists:
            w.writeheader()
        w.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run EnergiBridge measurements over a list of executables.")
    parser.add_argument("--config", type=str, default=None, help="Path to tests.json (optional).")
    parser.add_argument("--energibridge", type=str, default=None, help="Path to energibridge.exe (overrides config).")
    parser.add_argument("--runs", type=int, default=None, help="Repetitions per test (default 30).")
    parser.add_argument("--cooldown", type=float, default=None, help="Cooldown between runs in seconds (default 5).")
    parser.add_argument("--seed", type=int, default=None, help="Random seed (default 42).")
    parser.add_argument("--timeout", type=int, default=None, help="Timeout per measured execution (seconds).")
    parser.add_argument("--outdir", type=str, default=None, help="Output directory. Default: output/<timestamp>")
    parser.add_argument("--no-randomize", action="store_true", help="Do not randomize execution order.")
    parser.add_argument("--no-warmup", action="store_true", help="Skip warm-up phase.")
    parser.add_argument("--capture-cmd-output", action="store_true", help="Ask EnergiBridge to capture command output using -c <file>.")
    parser.add_argument("--keep-raw", action="store_true", help="Keep per-run raw EnergiBridge CSVs (in output/raw/).")
    parser.add_argument("--continue-on-error", action="store_true", help="Continue remaining runs even if one execution fails.")
    args = parser.parse_args()

    cfg = load_config(args.config)

    # Load tests: from config, else user can edit the TESTS list below
    tests_cfg = cfg.get("tests", None)
    if tests_cfg is None:
        # Fallback: edit this list directly if you don't want JSON
        tests_cfg = [
            {
                "name": "wtf-text",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\repos\wtf\src\libs\yas\tests\base\build\Release\yas-base-test.exe",
                "args": ["text"],
            },
            {
                "name": "wtf-text-cppcoreguidelines-special-member-functions",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\repos\wtf\src\libs\yas\tests\base\build\Release\yas-base-test-cppcoreguidelines-special-member-functions.exe",
                "args": ["text"],
            },
            {
                "name": "wtf-text-performance-enum-size",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\repos\wtf\src\libs\yas\tests\base\build\Release\yas-base-test-performance-enum-size.exe",
                "args": ["text"],
            },
            {
                "name": "ada-bbc_bench",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark\data\ada_Debug\bbc_bench.exe",
                "args": [],
            },
            {
                "name": "ada-bbc_bench-altera-struct-pack-align",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark\data\ada_Debug_altera-struct-pack-align\bbc_bench.exe",
                "args": [],
            },
            {
                "name": "ada-benchdata",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark\data\ada_Debug\benchdata.exe",
                "args": [],
            },
            {
                "name": "ada-benchdata-altera-struct-pack-align",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark\data\ada_Debug_altera-struct-pack-align\benchdata.exe",
                "args": [],
            },
            {
                "name": "ada-bench_search_params",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark\data\ada_Debug\bench_search_params.exe",
                "args": [],
            },
            {
                "name": "ada-bench_search_params-altera-struct-pack-align",
                "program": r"C:\Users\andev\Documents\UZH\Git\repository analysis\EBbenchmark\data\ada_Debug_altera-struct-pack-align\bench_search_params.exe",
                "args": [],
            },

        ]

    tests = normalize_tests(tests_cfg)

    energibridge_path = args.energibridge or cfg.get("energibridge") or cfg.get("ENERGIBRIDGE")
    if not energibridge_path:
        print("❌ Missing EnergiBridge path. Provide --energibridge or set 'energibridge' in config JSON.")
        return 2
    energibridge = Path(energibridge_path)
    ensure_exists(energibridge, "EnergiBridge binary")

    runs = int(args.runs or cfg.get("runs") or cfg.get("RUNS") or DEFAULT_RUNS)
    cooldown_s = float(args.cooldown if args.cooldown is not None else cfg.get("cooldown_s", DEFAULT_COOLDOWN_S))
    seed = int(args.seed or cfg.get("seed") or DEFAULT_SEED)
    timeout_s = args.timeout if args.timeout is not None else cfg.get("timeout_s", DEFAULT_TIMEOUT_S)

    # Sanity-check programs
    for t in tests:
        prog = Path(t.program)
        ensure_exists(prog, f"Program for test '{t.name}'")

    # Output directory
    if args.outdir:
        outdir = Path(args.outdir)
    else:
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        outdir = Path("output") / timestamp
    outdir.mkdir(parents=True, exist_ok=True)

    raw_dir = outdir / "raw"
    if args.keep_raw:
        raw_dir.mkdir(parents=True, exist_ok=True)

    # Randomization
    random.seed(seed)

    # Warm-up phase
    if not args.no_warmup:
        dur = warm_up_cpu(35)
        print(f"▶️ CPU warm-up done (fibonacci 35): {dur:.6f}s")
        # Warm up each test once, unmeasured (matches your current measure.py approach)
        for t in tests:
            print(f"▶️ Warm-up run (unmeasured): {t.name}")
            tmp_csv = outdir / f"__warmup__{safe_slug(t.name)}.csv"
            tmp_cmd = outdir / f"__warmup__{safe_slug(t.name)}.txt" if args.capture_cmd_output else None
            try:
                rc, _, err, _ = run_energibridge_to_files(
                    energibridge=energibridge,
                    testcase=t,
                    out_csv=tmp_csv,
                    out_cmd=tmp_cmd,
                    timeout_s=timeout_s,
                )
                if rc != 0:
                    print(f"⚠️ Warm-up failed for {t.name}: {err.strip()[:300]}")
            finally:
                # Always remove warm-up artifacts
                if tmp_csv.exists():
                    tmp_csv.unlink()
                if tmp_cmd is not None and tmp_cmd.exists():
                    tmp_cmd.unlink()
            time.sleep(cooldown_s)

    # Build global execution plan (interleaved + randomized across tests)
    plan: List[TestCase] = []
    for _ in range(runs):
        plan.extend(tests)

    if not args.no_randomize:
        random.shuffle(plan)

    # Plan bookkeeping (so each test still has a per-test repetition counter)
    per_test_count: Dict[str, int] = {t.name: 0 for t in tests}

    plan_csv = outdir / "execution_plan.csv"
    plan_header = [
        "global_step",
        "test_name",
        "test_run_id",
        "program",
        "args_json",
        "start_utc",
        "end_utc",
        "elapsed_s",
        "returncode",
        "raw_csv",
        "cmd_output",
        "merged_csv",
        "error",
    ]

    total_steps = len(plan)
    print(f"▶️ Running {total_steps} measured executions ({len(tests)} tests × {runs} runs each)")
    print(f"▶️ Output directory: {outdir.resolve()}")

    for global_step, t in enumerate(plan, start=1):
        per_test_count[t.name] += 1
        test_run_id = per_test_count[t.name]

        slug = safe_slug(t.name)
        merged_csv = outdir / f"{slug}.csv"

        # Per-run raw outputs (always created; optionally kept, otherwise deleted after merging)
        raw_csv = (raw_dir if args.keep_raw else outdir) / f"energy_metrics__{slug}__run{test_run_id:03d}__step{global_step:04d}.csv"
        cmd_out = (raw_dir if args.keep_raw else outdir) / f"cmd_output__{slug}__run{test_run_id:03d}__step{global_step:04d}.txt" if args.capture_cmd_output else None

        print(f"\n[{global_step}/{total_steps}] ▶️ {t.name} (run {test_run_id}/{runs})")
        print(f"    Command: {t.program} {' '.join(t.args)}")

        start_utc = utc_now_iso()
        error_msg = ""
        rc = 0
        eb_stdout = ""
        eb_stderr = ""
        elapsed_s = 0.0

        try:
            rc, eb_stdout, eb_stderr, elapsed_s = run_energibridge_to_files(
                energibridge=energibridge,
                testcase=t,
                out_csv=raw_csv,
                out_cmd=cmd_out,
                timeout_s=timeout_s,
            )
            if rc != 0:
                error_msg = (eb_stderr or eb_stdout or "").strip()
                raise RuntimeError(f"EnergiBridge returned {rc}. {error_msg[:400]}")

            # Merge raw into per-test CSV
            extra_cols = {
                "__test_name": t.name,
                "__test_run_id": test_run_id,
                "__global_step": global_step,
                "__start_utc": start_utc,
                "__elapsed_s": f"{elapsed_s:.6f}",
            }
            append_run_csv_into_merged(raw_csv=raw_csv, merged_csv=merged_csv, extra_cols=extra_cols)

        except Exception as e:
            error_msg = str(e).strip()
            print(f"❌ Failed: {error_msg[:500]}")
            if not args.continue_on_error:
                # Record in plan then stop.
                end_utc = utc_now_iso()
                row = {
                    "global_step": global_step,
                    "test_name": t.name,
                    "test_run_id": test_run_id,
                    "program": t.program,
                    "args_json": json.dumps(t.args),
                    "start_utc": start_utc,
                    "end_utc": end_utc,
                    "elapsed_s": f"{elapsed_s:.6f}",
                    "returncode": rc,
                    "raw_csv": str(raw_csv),
                    "cmd_output": str(cmd_out) if cmd_out else "",
                    "merged_csv": str(merged_csv),
                    "error": error_msg,
                }
                write_plan_row(plan_path=plan_csv, row=row, header=plan_header)
                return 1

        end_utc = utc_now_iso()

        # Write plan row
        row = {
            "global_step": global_step,
            "test_name": t.name,
            "test_run_id": test_run_id,
            "program": t.program,
            "args_json": json.dumps(t.args),
            "start_utc": start_utc,
            "end_utc": end_utc,
            "elapsed_s": f"{elapsed_s:.6f}",
            "returncode": rc,
            "raw_csv": str(raw_csv),
            "cmd_output": str(cmd_out) if cmd_out else "",
            "merged_csv": str(merged_csv),
            "error": error_msg,
        }
        write_plan_row(plan_path=plan_csv, row=row, header=plan_header)

        # If user doesn't want raw, delete the per-run files after merging (or after failure if it exists)
        if not args.keep_raw:
            try:
                if raw_csv.exists():
                    raw_csv.unlink()
                if cmd_out is not None and cmd_out.exists():
                    cmd_out.unlink()
            except Exception:
                # Non-fatal cleanup failure
                pass

        # Cool-down
        time.sleep(cooldown_s)

    print("\n✅ Done.")
    print(f"Plan file: {plan_csv.resolve()}")
    print("Per-test merged CSVs:")
    for t in tests:
        print(f"  - {(outdir / (safe_slug(t.name) + '.csv')).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

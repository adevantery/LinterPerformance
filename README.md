# Replication Package for `Evaluating Memory Efficiency and Performance Trade-Offs of Linter Recommendations in C++`
This repository contains the replication package for the study `Evaluating Memory Efficiency and Performance Trade-Offs of Linter Recommendations in C++`.
In this work, we investigate how Clang-tidy recommendations affect memory usage and performance in C++ software, motivated by the growing need for memory-efficient systems.
We identify and categorise memory-impactful linter checks based on their expected effects on allocation behaviour and validate them through controlled before-and-after benchmarks using an instrumented allocator.
We analyse 23 real-world repository configurations to understand how developers adopt memory-impactful checks and what additional optimisation opportunities emerge when these checks are enabled.
Finally, we evaluate representative executables and quantify the trade-offs of applying memory-related recommendations in terms of memory usage, execution time, and energy consumption.

## Structure
```
README.md
		
RQ1/
	AllocationResult.txt 
	AllocationTracker.cpp 
	ChecksCandidate.csv 
	memory_time_delta_table.csv 
	MemoryTimePlotter.py 
	README.md

RQ2/
	clang_tidy_memory_output/ 
	clang_tidy_output/ 
	repos/
	yaml_main_clang_tidy/
	yaml_memory_clang_tidy/
	analyze_clang_tidy_output_file.py 
	analyze_clang_tidy_output.py 
	clang_tidy_check_index.json 
	clang_tidy_check_matrix.csv 
	clang_tidy_comparison.png 
	combined_memory_analysis.csv 
	memory_checks.py 
	per_file_detailed_check_report.json 
	run_clang_tidy_all.py 
	run_clang_tidy_memory.py 
	visualize_combined_clang_tidy.py

RQ3/
	data/
	output/ 
	analyze_dependencies.py 
	bubble_plot_visualize.py 
	compute_performance_coefficients.py 
	dependencies_all.json 
	energibridge.exe 
	file_level_summary.csv 
	generate_csv_dependencies_plus_extra_info.py 
	LibreHardwareMonitor.sys 
	measure_energibridge.py 
	memory_check_matrix.csv 
	README.md 
	summarize_energibridge_outputs.py
```

## Contents of the Replication Package
---

### `RQ1/`:

#### `Data`:

- `ChecksCandidate.csv`: Table of all 380 Clang-tidy checks, including details of check, categorisation by manual investigation and LLM guess, and reporting of testing and its memory results.
- `AllocationTracker.cpp`: Before/After Benchmark to track memory alloction during process based on custom profiler.
- `AllocationResult.txt`: Text result of "AllocationTracker.cpp", giving allocated and freed memory in bytes and average process time.

#### `Process data`:

- `MemoryTimePlotter.py`: uses "AllocationResult.txt" to visualise memory and time impact of each checks through a plot, it also generate "memory_time_delta_table.csv"

#### `Output`:

- `memory_time_delta_table.csv`: memory and time impact of each checks in csv format

### `RQ2`:

#### `Data`:

- `memory_checks.py`: Curated set of memory-related clang-tidy checks used for filtering and comparison. Checks can be adapted accross all files of project
- `clang_tidy_check_index.json`: Index of all valid clang-tidy checks used for validation and normalization. Official list parsed from https://github.com/llvm/llvm-project/blob/main/clang-tools-extra/docs/clang-tidy/checks/list.rst (October 2025)
- `repos`: Folder for input directory containing all Github repositories. Additional repositories can be added to be analysed 
- `per_file_detailed_check_report.json`: Per-repository, per-file detailed clang-tidy results including LOC, original vs augmented configuration, memory_checks triggered, and checks_with_counts (frequency per check)
- `yaml_main_clang_tidy`: Folder with selected representative clang-tidy configuration files from repositories for the base analysis.
- `yaml_memory_clang_tidy`: Folder with modified representative clang-tidy configuration files from repositories enabling only memory-related checks.

#### `Process data`:

- `run_clang_tidy_all.py`: Script used to run the full clang-tidy rule set on all selected C/C++ repositories.
- `run_clang_tidy_memory.py`: Script used to run clang-tidy with memory-focused configurations only.
- `analyze_clang_tidy_output.py`: Script used to parse clang-tidy output texts, extract triggered checks, and compare base and memory-only runs per repositories.
- `analyze_clang_tidy_output_file.py`: Script used to parse clang-tidy output texts, extract triggered checks, and compare base and memory-only runs per files in each repositories
-`visualize_combined_clang_tidy.py`: Builds a per-file memory-check activation matrix from a JSON report, and generates summary plots comparing “original” vs “memory-augmented” clang-tidy configurations.


#### `Output`:

- `clang_tidy_output`: Output directory containing raw clang-tidy output text using the base configurations (one file per repository).
- `clang_tidy_memory_output`: Output directory containing raw clang-tidy output text using the memory-checks configurations (one file per repository).
- `combined_memory_analysis.csv`: CSV summarizing activated checks differences between base and memory-only analysis.
- `clang_tidy_check_matrix.csv`: Enabled/Disabled check matrix generated from clang-tidy configuration files per repositories


### `RQ3/`:

- `dependencies_all.json`: JSON file containing per-file dependency information generated by using Doxygen.
- `memory_check_matrix.csv`: Input CSV describing file-level activation of memory-related clang-tidy checks (produced in RQ2 and reused here).
- `data`: Folder containing all executables files to be profiled with EnergiBridge collected accross the repositories.

#### `Process data`:

- `analyze_dependencies.py`: Script used to analyze source-level include dependencies per file and export them in structured JSON format using Doxygen.
- `generate_csv_dependencies_plus_extra_info.py`: Script used to merge memory-check activations with dependency metrics and additional file-level metadata.
- `bubble_plot_visualize.py`: Script used to visualize file-level relationships (e.g., dependencies vs. code size), using bubble size or color to represent memory-check intensity or performance impact.

- `measure_energibridge.py`: Script used to execute EnergiBridge measurements for baseline and optimized program variants. Handles repeated executions, randomized execution order, cooldown periods, and stores raw results in timestamped output folders.
- `summarize_energibridge_outputs.py`: Script used to aggregate raw EnergiBridge outputs into a single summary table, computing stable metrics (e.g., average or median energy and execution time) per program variant.
- `compute_performance_coefficients.py`: Script used to compute relative performance coefficients (energy, time, and memory-related metrics) between baseline and optimized variants based on the aggregated EnergiBridge summaries.

#### `Output`:

- `file_level_summary.csv`: CSV containing the final per-file dataset, including memory-check counts, dependency counts, and auxiliary metrics.
- `output`: Folder containing the result of profiled files.

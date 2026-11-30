# Virtual Memory Management Simulator

ICS433 — page replacement and thrashing analysis.

This package implements the required simulator: FIFO, LRU, Clock, multiple simulated processes, dirty-page accounting, working sets, pressure warnings, experiments, and step-by-step frame logs. The final version (1.1.0) adds a seeded non-cyclic hot/cold workload that separates the three policies, configurable working-set window and fault threshold, an independent Clock reference model in the tests, and a throughput benchmark. The optional Streamlit web interface is omitted; the command line covers every feature.

The final technical report is `docs/FINAL_REPORT.pdf` (editable source: `docs/FINAL_REPORT.docx`).

Source repository: <https://github.com/sbw200/ICS433_Virtual_Memory>

## Quick start in WSL

Extract this ZIP first, then open a terminal in the extracted `ICS433_Virtual_Memory` folder:

```bash
cd path/to/ICS433_Virtual_Memory
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python run_demo.py
```

If the virtual environment command reports that `ensurepip` is unavailable on Ubuntu/WSL, install `python3-venv` with your system package manager and repeat it. Python 3.10 or newer is required; Python 3.12.14 (Linux/WSL) and Python 3.12.9 (Windows 11) were tested. Only matplotlib is needed for charts. Simulation without charts and the unit tests use Python's standard library.

On Windows PowerShell, after entering the extracted folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python run_demo.py
```

If PowerShell blocks activation, run `.\.venv\Scripts\python.exe` instead of `python` without activating.

One-shot scripts do all of the above (create the environment, install, test, regenerate results and report figures): `sh run_all.sh` on Linux/WSL/macOS or `powershell -ExecutionPolicy Bypass -File run_all.ps1` on Windows. No configuration files are needed: every setting is a command-line option with a documented default.

To rebuild the final report from the saved results, run `python docs/report/build_report.py` (needs `python-docx`; PDF export needs Microsoft Word and `pywin32` on Windows).

## Run one simulation

```bash
python -m vmsim run --trace traces/anomaly.csv --frames 3 --policy fifo --show-steps --out results/my_run
```

Expected: 12 references, 3 hits, 9 faults. Repeat with `--frames 4` to see 10 FIFO faults. Supported policy names: `fifo`, `lru`, `clock`.

Inspect `results/my_run/trace.txt` for frame contents. `*` means dirty; `r` is the reference bit. `COMPLETE` lines show released frames and completion flushes. Snapshots are taken before completion cleanup. Clock uses the reference bit; FIFO and LRU do not use it for victim selection.

## Compare the policies

```bash
python -m vmsim compare --trace traces/locality.csv --frames 2 3 4 8 --out results/my_comparison
python -m vmsim run --trace traces/phase.csv --frames 4 --policy clock --plot --out results/my_phase
python -m vmsim compare --trace traces/skewed.csv --frames 4 8 12 16 --out results/my_skewed
```

The pressure-warning analysis uses the proposal's defaults (20-reference window, fault threshold 0.50). Both can be changed on `run` and `compare`; replacement decisions are not affected, only working-set sizes and warnings:

```bash
python -m vmsim run --trace traces/phase.csv --frames 4 --policy lru --window 10 --threshold 0.6 --plot --out results/my_window10
```

`--window` must be a positive integer and `--threshold` a number in (0, 1]. The values used are saved in `summary.json`.

The comparison produces a table and PNG chart plus detailed logs for every run. It flags FIFO increases only between adjacent tested frame counts; no flag does not prove that an anomaly is impossible on other traces or frame counts.

## Generate your own workload

```bash
python -m vmsim generate --workload custom --counts 80 120 100 --pages 2 6 4 --seed 11 --write-probability 0.30 --out traces/custom.csv
```

This creates PIDs 1, 2, 3 with the given reference counts and cyclic page sets. Interleaving emits one reference per unfinished process in ascending PID order. A JSON sidecar records the seed and workload settings. Keep it with its CSV file.

A non-cyclic hot/cold workload is also available. Each reference uses the process's hot pages (`--pages`) with probability `--hot-probability`, otherwise one of its cold pages (`--cold-pages`):

```bash
python -m vmsim generate --workload custom-skewed --counts 150 150 --pages 3 3 --cold-pages 9 9 --hot-probability 0.8 --seed 11 --out traces/my_skewed.csv
```

Built-in workload names are `locality`, `pressure`, `phase`, `skewed`, and `anomaly`. `skewed` is three processes with 150 references each, 3 hot and 9 cold pages, hot probability 0.80. `phase` and `anomaly` always use reads and fixed page sequences.

## Supply a trace file

```csv
pid,page,op
1,0,R
2,0,W
1,1,R
2,0,R
```

Rules: exact header; positive integer PID; nonnegative integer page; uppercase `R` or `W`; exactly three fields; no blank data rows. Numeric fields contain decimal digits without surrounding spaces. Rows execute in file order. All input is validated before simulation; invalid inputs return exit code 2. A header-only file is a valid empty run and has N/A rates; a zero-byte file is invalid.

## Output files

| File | Purpose |
|---|---|
| `summary.json` | Totals, utilization, settings, trace SHA-256, runtime version |
| `summary.csv` | Machine-readable system totals |
| `processes.csv` | Per-process references, hits, faults, write-backs and rates |
| `events.csv` | Each reference, victim, frame snapshot, policy state, pre/post cleanup metrics |
| `warnings.csv` | Warning transitions with reference index and stage |
| `trace.txt` | Human-readable memory states and cleanup |
| `pressure.png` | Working-set, fault-window, and warning chart when `--plot` is used |

Nested structures in event CSV cells are JSON strings, so read the file using a CSV parser. JSON uses `null` for undefined rates; CSV uses `N/A`. Boolean CSV values are `True` and `False`. PID keys inside nested JSON objects are strings.

The output directory may be reused; generated files with matching names are overwritten. `run_demo.py` regenerates the four named bundled traces and their results. Use a different `--out` directory for your own experiments. Bundled results are already available even before you install dependencies.

## Project files

| File/module | Responsibility |
|---|---|
| `vmsim/model.py` | Reference, frame and counter structures |
| `vmsim/engine.py` | Global frame allocation, page table, dirty state and cleanup |
| `vmsim/policies.py` | FIFO/LRU ordering and Clock hand |
| `vmsim/analysis.py` | Per-process windows and warning transitions |
| `vmsim/traceio.py`, `workloads.py` | Input validation and repeatable workloads |
| `vmsim/cli.py`, `output.py` | Commands, readable trace, CSV and JSON |
| `vmsim/experiments.py` | Comparisons, anomaly detection and charts |
| `tests/` | Hand-checked, edge, failure and invariant tests |
| `run_demo.py` | Regenerates all traces, experiments, charts and `results/RESULTS.md` |
| `run_all.sh`, `run_all.ps1` | One-shot setup, tests and experiments |
| `docs/DESIGN.md` | Model rules, architecture and limitations |
| `docs/TEST_REPORT.md` | Verified tests and reproduction commands |
| `docs/DEMO.md` | Final presentation and live-demonstration guide |
| `docs/PROGRESS_REPORT.md` | Phase 2 progress report |
| `docs/FINAL_REPORT.pdf` | Final technical report (research-paper format) |
| `docs/report/` | Script and figures used to build the final report |
| `results/RESULTS.md` | Recorded numerical results and interpretation |
| `results/benchmark.csv` | Simulator throughput on the test machine |

## Team

| Name | KFUPM ID | Contribution |
|---|---|---|
| Mohammed Alzaid | 202272600 | Engine and frame state, page table, FIFO/LRU, process cleanup, policy and invariant tests |
| Saad Bin Waqas | 202337730 | Working sets, pressure warnings, per-process metrics, phase-change analysis, analysis tests |
| Muhammad Ammar Sohail | 202356790 | CSV validation, seeded workload generator, CLI, input and CLI tests |
| Belal Shebl | 202361930 | Clock policy, comparison runner, FIFO anomaly check, CSV/JSON results, charts, Clock tests |

The work was split evenly: each member implemented and tested one quarter of the simulator. All four members shared design decisions, integration, code review, documentation, and the demonstration, and each can explain the overall program.

## Testing

```bash
python -m unittest discover -s tests -v
```

The suite has 60 tests. Alternatively, install `requirements-dev.txt` and run `python -m pytest -q`; the unittest-style tests are compatible with pytest. The supplied verification used unittest. See `docs/TEST_REPORT.md` for coverage and `docs/test_output.txt` for actual output.

## Scope

This is a page-level educational simulator. It models no real processes, CPU scheduler, real disk I/O, TLB, byte-address translation, copy-on-write, or disk latency. It uses global demand allocation; warning settings default to the proposal's values and can be changed per run. Pressure warnings are heuristic, not proof of actual OS thrashing. See the design document for details.

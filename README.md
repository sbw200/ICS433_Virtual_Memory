# Virtual Memory Management Simulator

ICS433: page replacement and thrashing analysis.

The simulator is written in **C** (C11, no libraries beyond the C standard library). It implements FIFO, LRU and Clock, multiple simulated processes, dirty-page accounting, working sets, pressure (thrashing) warnings, experiments, and step-by-step frame logs. Python is used **only for charts** (`visualize.py`, which reads the CSV files the C program writes).

The final technical report is `docs/FINAL_REPORT.pdf` (editable source: `docs/FINAL_REPORT.docx`).

## Build

Linux, WSL or macOS (needs `gcc` and `make`):

```bash
cd path/to/ICS433_Virtual_Memory
make            # builds ./vmsim
make test       # builds and runs the 60 tests
```

Windows (needs gcc from MSYS2; the script also looks in `C:\msys64\ucrt64\bin`):

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 -Test
```

This builds `vmsim.exe` and `test_vmsim.exe` and runs the tests. Without make, the build is a single command:

```bash
gcc -std=c11 -O2 -Wall -Wextra -pedantic -o vmsim src/*.c -lm
```

Charts need Python 3 with matplotlib (`python -m pip install -r requirements.txt`). Everything else works without Python.

In the examples below, use `./vmsim` on Linux/WSL and `.\vmsim.exe` on Windows.

## Run one simulation

```bash
./vmsim run --trace traces/anomaly.csv --frames 3 --policy fifo --show-steps --out results/my_run
```

Expected: 12 references, 3 hits, 9 faults. Repeat with `--frames 4` to see 10 FIFO faults (Belady's anomaly). Policy names: `fifo`, `lru`, `clock`.

`results/my_run/trace.txt` shows the frames after every step. `*` means dirty; `r` is the reference bit. `COMPLETE` lines show frames released when a process finishes. Snapshots are taken before that cleanup. Clock uses the reference bit; FIFO and LRU do not use it to choose victims.

## Compare the policies

```bash
./vmsim compare --trace traces/locality.csv --frames 2 3 4 8 --out results/my_comparison
./vmsim run --trace traces/phase.csv --frames 4 --policy clock --plot --out results/my_phase
./vmsim compare --trace traces/skewed.csv --frames 4 8 12 16 --out results/my_skewed
```

`compare` and `run --plot` call `visualize.py` to draw `fault_comparison.png` / `pressure.png`. If Python is missing, the simulation still finishes and prints the command to draw the chart later. (Set `VMSIM_PYTHON` to choose the Python command, for example a virtual environment's Python.)

The pressure-warning analysis uses the proposal's defaults (20-reference window, fault threshold 0.50). Both can be changed on `run` and `compare`; replacement decisions are not affected, only working-set sizes and warnings:

```bash
./vmsim run --trace traces/phase.csv --frames 4 --policy lru --window 10 --threshold 0.6 --plot --out results/my_window10
```

`--window` must be a positive integer and `--threshold` a number in (0, 1]. The values used are saved in `summary.json`.

The comparison flags FIFO increases only between adjacent tested frame counts; no flag does not prove that an anomaly is impossible on other traces or frame counts.

## Generate your own workload

```bash
./vmsim generate --workload custom --counts 80 120 100 --pages 2 6 4 --seed 11 --write-probability 0.30 --out traces/custom.csv
```

This creates PIDs 1, 2, 3 with the given reference counts and cyclic page sets. Processes take turns in ascending PID order. A JSON file next to the CSV records the seed and settings.

A non-cyclic hot/cold workload is also available. Each reference uses the process's hot pages (`--pages`) with probability `--hot-probability`, otherwise one of its cold pages (`--cold-pages`):

```bash
./vmsim generate --workload custom-skewed --counts 1000 1000 1000 --pages 8 8 8 --cold-pages 24 24 24 --out traces/big.csv
```

Built-in workload names are `locality`, `pressure`, `phase`, `skewed`, and `anomaly`. The random generator is the Mersenne Twister, so the same seed always gives the same trace.

## Supply a trace file

```csv
pid,page,op
1,0,R
2,0,W
1,1,R
2,0,R
```

Rules: exact header; positive integer PID; nonnegative integer page; uppercase `R` or `W`; exactly three fields; no blank rows; digits only, no spaces. Rows run in file order. The whole file is checked before anything is simulated; invalid input prints an error and exits with code 2. A header-only file is a valid empty run (rates are N/A); an empty file is invalid.

## Output files

| File | Purpose |
|---|---|
| `summary.json` | Totals, utilization, warning counts and the settings used |
| `summary.csv` | The same totals as one CSV row |
| `processes.csv` | Per-process references, hits, faults, write-backs and rates |
| `events.csv` | Every reference: hit/fault, frame, victim, demand, warning, cleanup |
| `pressure.csv` | Every step, every running process: working set, window fault rate, warning |
| `warnings.csv` | Only the moments a warning turned on or off |
| `trace.txt` | Human-readable memory state after each step |
| `pressure.png` | Chart of `pressure.csv` (with `--plot`) |

Reusing an output folder overwrites files with the same names.

## Rebuild everything

```bash
sh run_demo.sh                                            # Linux/WSL/macOS
powershell -ExecutionPolicy Bypass -File run_demo.ps1     # Windows
```

This builds the program, regenerates the bundled traces, every experiment and chart, a throughput benchmark, and `results/RESULTS.md`. To rebuild the report: `python docs/report/make_figures.py` then `python docs/report/build_report.py` (needs `python-docx`; PDF export needs Microsoft Word on Windows).

## Project files

| File | Responsibility |
|---|---|
| `src/vmsim.h` | All shared types (Ref, Frame, Memory, Counters, ...) and function declarations |
| `src/engine.c` | The simulation loop: hits, faults, evictions, dirty pages, process cleanup |
| `src/policy.c` | FIFO, LRU and Clock victim selection |
| `src/analysis.c` | Per-process working-set windows and the thrashing warning |
| `src/trace.c` | Reading and checking trace CSV files |
| `src/workload.c`, `src/rng.c` | Repeatable workloads and the random number generator |
| `src/output.c` | Result files and the readable step trace |
| `src/cli.c`, `src/main.c` | Commands and option checking |
| `src/util.c` | Error messages and memory allocation |
| `tests/test_vmsim.c` | The 60 automated tests |
| `visualize.py` | Charts and `results/RESULTS.md` (Python, reads the CSV output only) |
| `Makefile`, `build.ps1` | Build on Linux / Windows |
| `run_demo.sh`, `run_demo.ps1` | Regenerate all traces, experiments and charts |
| `docs/` | Design notes, test report, demo guide, progress report, final report |
| `results/` | Saved results, `RESULTS.md`, `benchmark.csv` |

## Team

| Name | KFUPM ID | Contribution |
|---|---|---|
| Mohammed Alzaid | 202272600 | Engine and frame state, page lookup, FIFO/LRU, process cleanup, policy and invariant tests |
| Saad Bin Waqas | 202337730 | Working sets, pressure warnings, per-process metrics, phase-change analysis, analysis tests |
| Muhammad Ammar Sohail | 202356790 | CSV validation, seeded workload generator, CLI, input and CLI tests |
| Belal Shebl | 202361930 | Clock policy, comparison runner, FIFO anomaly check, CSV/JSON results, charts, Clock tests |

The work was split evenly: each member implemented and tested one quarter of the simulator. All four members shared design decisions, integration, code review, documentation, and the demonstration, and each can explain the overall program.

## Testing

```bash
make test                                              # Linux/WSL
powershell -ExecutionPolicy Bypass -File build.ps1 -Test   # Windows
```

60 tests: 31 normal, 15 boundary, 14 error. See `docs/TEST_REPORT.md` for what they cover and `docs/test_output.txt` for the actual output.

## Scope

This is a page-level educational simulator. It models no real processes, CPU scheduler, real disk I/O, TLB, byte-address translation, copy-on-write, or disk latency. It uses global demand allocation; warning settings default to the proposal's values and can be changed per run. Pressure warnings are heuristic, not proof of actual OS thrashing. See `docs/DESIGN.md` for details.

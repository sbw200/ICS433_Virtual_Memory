# Progress Report, Phase 2: Core Implementation

**Project:** Virtual Memory Management Simulator: Page Replacement and Thrashing Analysis
**Course:** ICS 433, Operating Systems Lab

## 1. Team

| # | Name | KFUPM ID |
|---|---|---|
| 1 | Mohammed Alzaid | 202272600 |
| 2 | Saad Bin Waqas | 202337730 |
| 3 | Muhammad Ammar Sohail | 202356790 |
| 4 | Belal Shebl | 202361930 |

### Work division

The work was split evenly. Each member owned one quarter of the implementation and its tests, and all four members shared design, integration, code review, and documentation.

| Member | Implementation | Tests |
|---|---|---|
| Mohammed Alzaid | Simulation engine and frame state, page table, FIFO and LRU, process cleanup (`engine.py`, `model.py`, `policies.py` ordered policies) | Policy and engine tests, invariant checks |
| Saad Bin Waqas | Working-set and fault-rate windows, pressure-warning logic, per-process metrics, phase-change analysis (`analysis.py`) | Analysis and warning tests, phase-change test |
| Muhammad Ammar Sohail | Strict CSV validation, seeded workload generator, command-line interface (`traceio.py`, `workloads.py`, `cli.py`) | Input-validation, generator, and CLI tests |
| Belal Shebl | Clock policy, comparison runner, FIFO anomaly check, CSV/JSON results, static charts (`policies.py` Clock, `experiments.py`, `output.py`) | Clock bit/hand tests, comparison and anomaly tests |

Shared by all members: memory-model decisions, module interfaces, integration, code review, test reporting, documentation, and the demonstration.

## 2. Project summary and objectives

Physical memory is limited, so an operating system must decide which pages stay in memory and which are replaced. We built a Python simulator that runs interleaved page references from several simulated processes through one shared pool of physical frames, and compares three replacement policies under the same conditions.

Objectives (from the approved proposal):

- Implement and test FIFO, LRU, and Clock on the same memory model.
- Support multi-process CSV traces, seeded workload generation, and explicit process cleanup.
- Measure per-process and system-wide faults, hits, write-backs, occupancy, and working-set demand.
- Estimate working sets and flag periods of high fault rate combined with excess memory demand.
- Compare the policies automatically and check whether FIFO produces more faults when frames increase (Belady's anomaly).

The project simulates memory management. It does not modify the kernel or run real processes.

## 3. Core functionality implemented

All core features in the proposal are implemented and tested.

| Feature | Status |
|---|---|
| Strict CSV trace input (`pid,page,op`), rejected before simulation if invalid | Done |
| Seeded workload generator (round-robin interleaving, recorded seed and settings) | Done |
| Built-in workloads: locality, multi-process pressure, phase change, FIFO anomaly | Done |
| Global demand allocation, lowest free frame first | Done |
| FIFO, LRU, and Clock replacement | Done |
| Dirty bits, eviction write-backs, and completion flushes counted separately | Done |
| Process completion: flush, free frames, remove metadata, leave active demand | Done |
| Per-process 20-reference working-set and fault-rate windows | Done |
| Pressure warnings and transition log (pre- and post-cleanup) | Done |
| Per-process and system metrics, mean and peak utilization | Done |
| Comparison runner (F = 2, 3, 4, 8), CSV summary, fault-count chart | Done |
| FIFO anomaly detection between adjacent tested frame counts | Done |
| Step-by-step frame log (`trace.txt`, `events.csv`) and pressure charts | Done |
| Command-line interface: `generate`, `run`, `compare` | Done |
| Automated tests: 44 unit tests | Done, all passing |

## 4. Implementation details

### OS concepts modeled

Virtual memory, demand paging, page tables, physical frames, page faults and page-ins, page replacement, reference bits, dirty-page write-back, locality of reference, working sets, thrashing detection (as a heuristic), and memory competition between processes under global replacement. CPU scheduling, real concurrency, IPC, the TLB, and disk timing are out of scope; the trace order is the execution order.

### Data structures

- **`Reference(pid, page, op)`**: an immutable, validated record for each trace row.
- **Frame table**: a fixed-length list indexed by physical frame number. Each slot holds `None` or a `Frame` with owner PID, virtual page, dirty bit, and reference bit.
- **Page table**: a dictionary mapping `(pid, page)` to a frame index. Page identity includes the PID, so P1/page 0 and P2/page 0 are different pages.
- **FIFO/LRU metadata**: an `OrderedDict` of resident frame indices, oldest first. LRU moves an entry to the end on every hit; FIFO does not.
- **Clock metadata**: a single hand index into the circular frame list, plus each frame's reference bit.
- **Analysis windows**: two `deque(maxlen=20)` per process, one of recent pages and one of fault flags.
- **Counters**: per-process references, hits, faults, page-ins, eviction write-backs, and completion flushes. System totals are sums of these.

### Algorithms

- **Reference handling**: look up `(pid, page)`. On a hit, set the reference bit, set dirty on a write, and notify the policy. On a fault, use the lowest free frame; if memory is full, ask the policy for a victim, count a write-back if the victim is dirty (charged to the victim's owner), and load the new page.
- **FIFO**: evict the page loaded earliest. Hits do not change the order.
- **LRU**: evict the least recently referenced page. Every hit moves the page to the most-recent end.
- **Clock**: the hand starts at frame 0. Each reference sets the bit to 1. When memory is full, scan from the hand, clearing 1 bits and advancing, and evict the first frame with bit 0. After any insertion the hand moves to the next frame. Hits do not move it, and cleanup does not reset it.
- **Process completion**: the engine precomputes each PID's last reference. Right after it (metrics are sampled first), dirty pages are flushed, the process's frames and policy entries are removed, and it leaves active demand.
- **Working sets and warnings**: working-set size is the number of distinct pages in a process's last 20 references. Total demand D is the sum over active processes. A process warns when it has 20 references in its window, D > F, and its window fault rate is at least 0.50. Every active process is re-evaluated after each reference and again after any cleanup; only state changes are logged.
- **Invariant checks**: after each reference and each cleanup, the engine asserts that frames and page table agree, no page is resident twice, occupancy never exceeds F, and hits + faults = references.

### System interfaces

The simulator is a command-line program (`python -m vmsim`) built with `argparse`. It uses `csv` and `json` for input and output, `random.Random(seed)` for reproducible workloads, `hashlib` to record each trace's SHA-256, and `matplotlib` for charts. Invalid input returns exit status 2 with a message that names the bad argument or CSV row.

## 5. Sample outputs

### Step-by-step FIFO run (Belady trace, 3 frames)

Command: `python -m vmsim run --trace traces/anomaly.csv --frames 3 --policy fifo --show-steps`

```
FIFO  frames=3 references=12 hits=3 faults=9 fault_rate=75.00% eviction_writes=0 completion_flushes=0
   1 P1 page=1 R FAULT frame=0 [0:P1/1(r=1) | 1:empty | 2:empty] D=1 warning=False policy={'order_oldest_first': [0]}
   2 P1 page=2 R FAULT frame=1 [0:P1/1(r=1) | 1:P1/2(r=1) | 2:empty] D=2 warning=False policy={'order_oldest_first': [0, 1]}
   3 P1 page=3 R FAULT frame=2 [0:P1/1(r=1) | 1:P1/2(r=1) | 2:P1/3(r=1)] D=3 warning=False policy={'order_oldest_first': [0, 1, 2]}
   4 P1 page=4 R FAULT frame=0 evict=P1/1 [0:P1/4(r=1) | 1:P1/2(r=1) | 2:P1/3(r=1)] D=4 warning=False policy={'order_oldest_first': [1, 2, 0]}
   ...
   8 P1 page=1 R HIT   frame=1 [0:P1/5(r=1) | 1:P1/1(r=1) | 2:P1/2(r=1)] D=5 warning=False policy={'order_oldest_first': [1, 2, 0]}
   ...
  12 P1 page=5 R HIT   frame=0 [0:P1/5(r=1) | 1:P1/3(r=1) | 2:P1/4(r=1)] D=5 warning=False policy={'order_oldest_first': [0, 1, 2]}
     COMPLETE P1: freed=[0, 1, 2] flushes=0 D_after=0
```

### Policy comparison and FIFO anomaly detection

Command: `python -m vmsim compare --trace traces/anomaly.csv --frames 3 4`

```
fifo  F=  3 faults=    9 hits=    3
lru   F=  3 faults=   10 hits=    2
clock F=  3 faults=    9 hits=    3
fifo  F=  4 faults=   10 hits=    2
lru   F=  4 faults=    8 hits=    4
clock F=  4 faults=   10 hits=    2
FIFO fault-count increases: 1
{'smaller_frames': 3, 'larger_frames': 4, 'smaller_faults': 9, 'larger_faults': 10}
```

FIFO goes from 9 faults to 10 when a frame is added, and the runner flags it.

### Input validation

```
$ python -m vmsim run --trace traces/anomaly.csv --frames 0 --policy fifo
__main__.py run: error: argument --frames: must be a positive integer

$ python -m vmsim run --trace bad.csv --frames 2 --policy lru     # bad.csv row 2 is "1,0,X"
__main__.py: error: CSV row 2: operation must be uppercase R or W
```

### Results with four frames (from `results/RESULTS.md`)

| Workload | Policy | References | Hits | Faults | Fault rate | Eviction writes | Completion flushes |
|---|---|---:|---:|---:|---:|---:|---:|
| locality | FIFO / LRU / CLOCK | 240 | 236 | 4 | 1.67% | 0 | 4 |
| pressure | FIFO / LRU / CLOCK | 360 | 0 | 360 | 100.00% | 106 | 0 |
| phase | FIFO / LRU / CLOCK | 320 | 158 | 162 | 50.62% | 0 | 0 |
| anomaly | FIFO | 12 | 2 | 10 | 83.33% | 0 | 0 |
| anomaly | LRU | 12 | 4 | 8 | 66.67% | 0 | 0 |
| anomaly | CLOCK | 12 | 2 | 10 | 83.33% | 0 | 0 |

### Phase-change workload (F = 4)

One process uses pages 0 and 1 for 80 references, cycles through pages 0 to 7 for 160, then returns to pages 0 and 1 for 80. For all three policies the warning turns on at step 92 (12 references into the pressure phase) and off at step 253 (13 references into recovery). At step 260 the working set is 2 and the warning is off, as the proposal requires.

![LRU phase-change chart: working set, window fault rate, and warning state](../results/phase/lru_F4/pressure.png)

### Fault-count comparison chart (anomaly trace)

![FIFO, LRU, and Clock fault counts for 2, 3, 4, and 8 frames](../results/anomaly/fault_comparison.png)

### Test run

`python -m unittest discover -s tests -v` runs 44 tests, all passing (full output in `docs/test_output.txt`). They include every hand-calculated case from the proposal's test plan, as well as invalid-input cases, warning-window boundaries, and a list-based FIFO/LRU reference implementation compared on 96 seeded traces.

## 6. Feedback from the proposal review

The proposal was approved with minor revisions. The reviewer's comments were made on an earlier draft, and we addressed them in the final proposal before starting the implementation. The table below lists each comment, what we changed in the proposal, and where it now shows up in the code.

| Reviewer comment | How we addressed it | Where in the project |
|---|---|---|
| Specify the multi-process memory model: trace format, interleaving, how processes receive frames, initial allocation, and what happens when a process finishes. | The final proposal added a "Multi Process Memory Model" section. Each CSV row is `pid,page,op` and rows run in file order. Generated traces use ascending-PID round robin. All frames start empty and every process shares one global pool: a fault takes the lowest free frame, and once memory is full any process's page can be evicted. No frames are reserved per process. When a process makes its last reference, its dirty pages are flushed, its frames are freed, and it is removed from the policy metadata and from working-set demand. | `traceio.py` (format and validation), `workloads.py` (round robin), `engine.py` (allocation and cleanup), `docs/DESIGN.md` |
| Comparing local and global replacement is optional; a clearly defined initial allocation model is required. | We chose global replacement with demand allocation and defined it precisely. Local replacement and adaptive quotas are listed as out of scope. | `engine.py`, `docs/DESIGN.md` (Limitations) |
| Define working-set and thrashing calculations precisely, and include a workload whose locality changes over time. | Both windows are the last 20 references of each process, not 20 global references. Working-set size is the number of distinct pages in that window, and total demand D is the sum over active processes. A process warns only when it has 20 references, D is greater than the frame count, and its window fault rate is at least 0.50. We added a phase-change workload (2 pages, then 8, then 2 again, with 4 frames). The warning turns on at step 92 and off at step 253, and it is off at step 260 as required. | `analysis.py`, `traces/phase.csv`, `results/phase/`, `test_phase_change_recovery` |
| Add explicit edge and failure tests, plus short traces for clean eviction, dirty eviction, and Clock reference bits, with expected results. | The final proposal has a test table with expected hits, faults, eviction writes, and completion flushes for each case. Every case is now an automated test and passes. | `test_one_frame_clean_evictions`, `test_repeated_page_dirty_preserved_on_read`, `test_dirty_eviction`, `test_clock_bits_and_hand`, `test_empty_trace`, `test_header_only`, `test_invalid_rows`, `test_missing_wrong_headers`, `test_invalid_frame_counts`, `test_cli_rejects_invalid_frames`, `test_invalid_reference`, `docs/TEST_REPORT.md` |
| Make comparisons concrete: identical traces, frame counts, and write patterns; per-process results with system totals; define dirty-write handling and whether final flushes are counted separately. | Each workload is generated once (seed 11, write probability 0.30) and saved, and all three policies run on that same file with 2, 3, 4, and 8 frames. Each run saves per-process counts next to the system totals. A write sets the dirty bit, evicting a dirty page costs one write-back charged to the page's owner, and pages flushed when a process finishes are counted separately as completion flushes. | `experiments.py`, `results/*/comparison.csv`, `processes.csv` and `summary.csv` in every run folder |
| List the source code, run instructions, design document, test report, and saved comparison results as deliverables. | The final proposal lists these deliverables, and all of them are in the submission. | `vmsim/` and `tests/` (source), `README.md` (run instructions), `docs/DESIGN.md`, `docs/TEST_REPORT.md`, `results/` (saved comparisons and charts), `traces/` (inputs with their seeds) |
| Finalize the document. | We submitted the revised final proposal, and it was approved. The implementation follows that version. | Final proposal |

## 7. Challenges

- **Exact Clock semantics.** Textbook descriptions differ on when the hand moves. We fixed one rule (advance after every insertion, including into a free frame; never on a hit; never reset on cleanup) and wrote a hand-traced test for it.
- **Process completion vs. sampling.** Metrics had to be sampled before cleanup, and warnings re-evaluated after it, so each step records both pre- and post-cleanup demand and warning state.
- **Cross-process warnings.** One process's reference can change total demand and turn another process's warning on or off, even though that process's own window did not change. Every active process is re-evaluated after each reference.
- **No partial output on bad input.** The whole trace is validated, and chart dependencies are checked, before any result file is written.
- **Similar results across policies.** On the cyclic locality, pressure, and phase workloads, all three policies produce the same counts: either everything fits in memory, or the cycle is longer than memory and every policy faults on every reference. Only the anomaly trace and the FIFO-vs-LRU unit test separate the policies.

## 8. Incomplete features and plan for the next phase

All required features are complete. Remaining work:

1. Add a non-cyclic workload (for example, a skewed or random page mix) in which FIFO, LRU, and Clock produce different fault counts, and add it to the comparison.
2. Optionally make the window size and fault threshold configurable from the command line (the proposal lists this as optional).
3. Optionally add the basic Streamlit page proposed as an extra.
4. Rerun all tests and experiments on each member's machine, then finalize the test report, results, and documentation.
5. Prepare the final demonstration (`docs/DEMO.md`) so that each member presents their own module.

## 9. Source code

The source is submitted as a ZIP of the project folder:

```
vmsim/      simulator package (engine, policies, analysis, I/O, CLI, experiments)
tests/      44 unit tests
traces/     saved input traces with their seed/settings JSON files
results/    comparison CSVs, charts, per-run logs, RESULTS.md
docs/       design document, test report, demo guide, this report
run_demo.py regenerates all traces, results, and charts
```

See `README.md` for setup and run instructions.

# Final demonstration and presentation guide

This guide follows the presentation structure suggested in the final submission instructions. Build first (`make`, or `build.ps1` on Windows) and run the commands from the project folder. Charts need Python with matplotlib (`requirements.txt`). On Windows write `.\vmsim.exe` instead of `./vmsim`. Each command takes under a few seconds. Figure and table numbers refer to `docs/FINAL_REPORT.pdf`.

Suggested speakers follow module ownership (README, "Team"), but every member should be able to answer the questions at the end.

## 1. Introduction (problem and objectives)

- Physical memory is limited; when a page fault happens and no frame is free, the OS must choose a victim page.
- Goal: compare FIFO, LRU and Clock on the same multi-process memory model, count faults and dirty write-backs, and detect memory pressure (thrashing) with working sets.
- Objectives O1 to O5: report Section 2, Table 1.

## 2. System overview (architecture and modules)

- Show the block diagram (report Fig. 1) and the workflow (Fig. 2).
- Input → validation (`trace.c`) → engine (`engine.c`) with policy (`policy.c`) and analyser (`analysis.c`) → result files (`output.c`) → charts (`visualize.py`). Commands (`cli.c`): `generate`, `run`, `compare`, `bench`.

## 3. OS concepts

Virtual memory and demand paging; pages identified by (PID, page), found by searching the frame table (inverted page table); frames; reference bit and dirty bit; dirty write-back; global replacement and competition between processes; locality, working sets and thrashing; Belady's anomaly and stack algorithms (report Sections 3 and 4.6).

## 4. Implementation (main algorithms and decisions)

- Fault path: lowest free frame, otherwise `policy_victim()`; dirty victim → one write-back charged to the page owner.
- FIFO and LRU both evict the frame with the smallest `stamp` (FIFO stamps on load, LRU also on every hit); Clock is a hand over the frame array that clears reference bits.
- Warning rule: full window of W references, total demand D > F, window fault rate ≥ T (defaults 20 and 0.50).
- Design decisions and alternatives: report Table "Design decisions and alternatives" (Section 4.5).

## 5. Live demonstration

### 5.1 Hits, faults and Belady's anomaly

```bash
./vmsim run --trace traces/anomaly.csv --frames 3 --policy fifo --show-steps --out results/demo_fifo3
./vmsim run --trace traces/anomaly.csv --frames 4 --policy fifo --show-steps --out results/demo_fifo4
./vmsim compare --trace traces/anomaly.csv --frames 2 3 4 8 --out results/demo_anomaly
```

Explain a hit, a fault and FIFO's victim in the step listing; 9 faults with 3 frames and 10 with 4. The comparison prints the flagged increase. Empty final frames come from process completion; the last snapshot is taken before cleanup.

### 5.2 Clock reference bits and the hand

```bash
./vmsim run --trace traces/pressure.csv --frames 4 --policy clock --plot --out results/demo_pressure
```

Open `trace.txt`: `r=1/0` is the reference bit, `*` marks dirty pages and `policy=hand=n` shows the hand. Show that global replacement evicts other processes' pages and that eviction writes and completion flushes are separate counters (`processes.csv`).

### 5.3 Policies that differ: skewed hot/cold workload

```bash
./vmsim compare --trace traces/skewed.csv --frames 4 8 12 16 --out results/demo_skewed
```

Open `results/demo_skewed/fault_comparison.png`. LRU < Clock < FIFO once the hot pages of the three processes fit (16 frames: 90, 106, 136 faults). Compare eviction write counts in `comparison.csv`.

### 5.4 Locality change, warning and recovery

```bash
./vmsim run --trace traces/phase.csv --frames 4 --policy lru --plot --out results/demo_phase
./vmsim run --trace traces/phase.csv --frames 4 --policy lru --window 10 --plot --out results/demo_phase_w10
```

Open both `pressure.png` files. With W = 20 the warning turns on at step 92 and off at 253; at step 260 the working set is 2 and the warning is off. With W = 10 it reacts earlier (87 and 248).

### 5.5 Error handling

```bash
./vmsim run --trace traces/anomaly.csv --frames 0 --policy fifo
./vmsim run --trace traces/phase.csv --frames 4 --policy lru --threshold 1.5
```

Both stop with a clear message and exit status 2; no output folder is created for invalid input.

## 6. Testing

```bash
make test
```

60 tests: normal, boundary and error scenarios (report Section 6.4), every hand-calculated case from the proposal (Section 7.1), and comparisons against independent FIFO/LRU and Clock reference models.

## 7. Performance evaluation

Show report Fig. "Skewed workload ... page faults and write-backs" (frame sweep), the F = 4 results table, the phase-change and window-sensitivity tables, and the throughput table. `run_demo.sh` / `run_demo.ps1` regenerates all of them.

## 8. Challenges

- Exact Clock semantics (hand moves after every insertion, never on hits, never reset on cleanup).
- Sampling before process cleanup but re-evaluating warnings after it.
- One process's reference changing another process's warning through total demand.
- Cyclic workloads could not separate the policies, so the skewed workload was added.

## 9. Conclusion

All proposal objectives and review changes are implemented and tested. Belady's anomaly is reproduced, cyclic workloads make the policies identical, LRU is best on skewed reuse with Clock close behind, and warnings track pressure with a delay proportional to the window. Limitations: no timing model, synthetic traces, global allocation only, no GUI.

## Questions each member should be able to answer

- Why is page identity `(PID, page)` rather than page alone?
- What updates on an LRU hit, and why does FIFO behave differently?
- Why is a page marked dirty, and which PID owns an eviction write?
- How does a Clock reference bit differ from a dirty bit?
- Why do we release frames after a PID's last reference?
- Why can FIFO (and Clock) show Belady's anomaly but LRU cannot?
- How is this heuristic warning different from measuring real OS thrashing?
- Why are system fault rates computed from total counts?

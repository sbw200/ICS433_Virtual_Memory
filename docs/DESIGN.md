# Design and implementation

## Problem and scope

Limited physical memory requires a replacement decision when an absent virtual page is referenced and no free frame remains. This project implements and compares FIFO, LRU, and Clock, then studies locality and memory pressure using per-process working sets. It follows the submitted proposal's global allocation model.

## Workflow

The CLI validates the complete CSV trace and arguments. The engine starts with empty frames and a new policy. For each reference it looks for the page in memory, handles a hit or fault, updates windows, records the pre-cleanup state, performs any process completion, and records the post-cleanup state. Reporting saves detailed events and aggregate metrics. The comparison runner starts a fresh engine for each policy and frame count using the same saved trace.

## Core structures

The simulator is written in C. All shared types are in `src/vmsim.h`.

- `Ref {pid, page, op}` is one row of the trace. A `Trace` is a growing array of them.
- `Memory` holds an array of `Frame`s; the array index is the physical frame number.
- Each `Frame` stores whether it is used, its owner PID, its virtual page, a dirty bit, a reference bit, and a `stamp`.
- A page is identified by (PID, page), so P1/page 0 and P2/page 0 are different pages. To find a page, the engine searches the frame array (an inverted page table). Memory is small, so this is simple and fast enough.
- Each process has reference/hit/fault/page-in/write counters (`Counters`).
- FIFO and LRU use the frame `stamp`: FIFO stamps a frame when a page is loaded, LRU also on every hit, and both evict the smallest stamp. Clock keeps a hand.
- Analysis keeps, per process, a circular buffer of its last W pages and W fault flags (`ProcessWindow`).
- The engine precomputes the step of each PID's last reference to implement completion.

## Memory and replacement rules

All frames start free. A fault takes the lowest-index free frame. If full, global replacement may evict a page owned by any active process. Processes have no reserved frames or minimum quota; F may be smaller than the number of processes.

FIFO removes the earliest-loaded resident page. Hits leave its stamp unchanged. LRU removes the least recently referenced page: every hit gives the frame a new, larger stamp. Freed frames are ignored because only used frames are candidates.

Clock starts with hand 0. Hits and loads set the reference bit to 1. When full, it clears 1 bits while advancing until a 0-bit frame is found. After insertion into any frame, including a free one, the hand becomes the index after that inserted frame modulo F. Hits do not move it. Cleanup frees frames without resetting the hand.

Reads do not clear dirty bits. A write load or write hit sets dirty. A dirty eviction increments one write-back for the evicted page's owner. Repeated writes before eviction still cause one write-back. Every fault causes one page-in, including first references. All operations occur sequentially; write-backs have no modeled time cost.

## Process lifetime and sampling

A PID becomes active on its first reference and finishes immediately after its last row in the fully loaded trace. Metrics for that row are sampled before cleanup. The engine flushes each remaining dirty page, counts these as completion flushes, frees its frames, removes it from active demand, and reevaluates warnings. This applies to the final process too. There is no separate exit row or PID restart.

Future knowledge of the last reference is a simulator assumption, not an implementation of actual OS process-exit detection. In particular, consecutive rows from two PIDs whose lifetimes do not overlap can reuse the same frame without eviction.

## Working sets and warnings

For each active PID, its working-set size is the count of distinct pages in its last 20 own references, or all references so far if fewer. Its rolling fault rate is faults divided by references in the corresponding per-process window. Other PIDs' references do not advance that window.

Let D be the sum of active working-set sizes. After each reference, a PID's warning is on exactly when all three conditions hold:

1. Its fault window contains W references (default W = 20).
2. D exceeds physical frame count F.
3. Its window fault rate is at least the threshold T (default T = 0.50).

W and T default to the values in the approved proposal. They can be changed with `--window` and `--threshold`; both values are recorded in every summary. They affect only the analysis, never the replacement decisions or counters.

All active warnings are reevaluated because demand may change while another PID's window stays fixed. A system warning is on if any PID warns. Completion clears that PID and reevaluates the remaining ones. `warnings.csv` records only state changes, tagged `reference` or `cleanup`. Each event contains both demand values and both system warning states. Warning-reference-step totals count pre-cleanup states, one sample per reference.

## Metrics and invariants

Hits + faults = references. Page-ins = faults. System counters are sums of per-process counters. Faults belong to the requester; writes belong to the page owner. System rates use total counts, not an average of individual rates. Undefined rates for empty traces are null/N/A.

Occupancy is the number of resident pages; utilization is occupancy/F. Mean and peak utilization are sampled after every reference and before completion. Completion is not another reference. Before and after cleanup, `assert` checks verify unique resident page identities and the counter identities. Final occupancy must be zero.

## Complexity and implementation trade-offs

Finding a page searches the F frames, so it is O(F). Choosing a FIFO or LRU victim scans the frames for the smallest stamp, also O(F); a Clock victim is O(F) in the worst case. Working-set sizes are counted by comparing the pages in the window, O(W^2) per process with W = 20. The engine also copies memory into every event for the logs, so storage is about O(N*(F + P)) for N references and P processes. This is intended for lab-sized traces, not production-scale benchmarking.

## Validation and experiments

Validation rejects malformed headers/rows, invalid numeric fields, unsupported operations and nonpositive frame counts before simulation writes outputs. CLI errors use exit status 2. Saved workload settings (JSON next to each trace) identify how it was made; the generator is the Mersenne Twister, so a seed always gives the same trace. Replacement state resets between every run.

The main workloads are locality-heavy (two cyclic two-page processes), multi-process pressure (three cyclic six-page processes), and a single process changing from two pages to eight and back. Cyclic patterns make every policy behave alike (everything fits or nothing does), so the final version adds a seeded skewed hot/cold workload: three processes, 150 references each, each reference using a 3-page hot set with probability 0.80 and otherwise one of 9 cold pages. It separates the policies and is also swept over 1 to 16 frames. An additional classic trace validates FIFO's Belady anomaly. The comparison checks adjacent tested frame counts rather than all possible counts.

## Limitations and improvements

There is no local allocation, adaptive quota response, real process concurrency, CPU/I/O timing, TLB, byte offset translation, copy-on-write or zero-fill. Warnings identify pressure in this model; they do not prove real-world thrashing or quantify disk slowdown. Generated localities are cyclic or a simple independent hot/cold mix; results should not be generalized to every workload. Optional future work could add real application traces, an optimal (OPT) baseline, local allocation, or adaptive working-set allocation, while preserving the existing tests.

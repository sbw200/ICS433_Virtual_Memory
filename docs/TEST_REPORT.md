# Test report

## Verification performed

- Final verification: Python 3.12.9 on Windows 11 (Intel Core i7-1165G7, 16 GB RAM); matplotlib 3.9.2. Phase 2 verification: Python 3.12.14 on Linux, matplotlib 3.10.8.
- `python -m unittest discover -s tests -v`: **60 tests passed** (44 from Phase 2, 16 added in the final phase). Actual console output is saved in `test_output.txt`.
- `python run_demo.py`: completed 60 comparison runs (5 workloads x 3 policies x 4 frame counts), a 48-run skewed frame sweep (1 to 16 frames), six chart runs, three window-sensitivity runs and a throughput benchmark. Commands and console output are saved in `../results/demo_output.txt`.
- The proposal named pytest as the test tool; the suite is written with unittest and was also run with pytest 7.4.4 (`python -m pytest -q`: 60 passed).
- Running the commands under "Reproduce" below regenerates the same test output and results.

## Hand-calculated cases

H = hits; M = faults; E = dirty eviction writes; C = completion flushes. All counts include final cleanup. Selected rows below are also exercised across all policies where applicable in the test suite.

| Case | Expected (H, M, E, C) | Actual | Result |
|---|---|---|---|
| One frame, clean eviction | (0, 3, 0, 0) | (0, 3, 0, 0) | PASS |
| Repeated page with write | (2, 1, 0, 1) | (2, 1, 0, 1) | PASS |
| Dirty eviction | (0, 2, 1, 0) | (0, 2, 1, 0) | PASS |
| FIFO vs LRU / FIFO | (1, 4, 0, 0) | (1, 4, 0, 0) | PASS |
| FIFO vs LRU / LRU | (2, 3, 0, 0) | (2, 3, 0, 0) | PASS |
| Clock bits/hand | (2, 3, 0, 0) | (2, 3, 0, 0) | PASS |
| Separate PIDs | (2, 2, 0, 0) | (2, 2, 0, 0) | PASS |
| Completion and reuse | (0, 2, 0, 1) | (0, 2, 0, 1) | PASS |
| Empty trace | (0, 0, 0, 0) | (0, 0, 0, 0) | PASS |
| FIFO anomaly / 3 frames | (3, 9, 0, 0) | (3, 9, 0, 0) | PASS |
| FIFO anomaly / 4 frames | (2, 10, 0, 0) | (2, 10, 0, 0) | PASS |

## Additional checks

- Clock reference bits and hand positions are checked explicitly, including cleanup without hand reset and insertion into the lowest free frame.
- Analysis tests cover 19 vs 20 references, demand equal to vs greater than F, and a fault fraction of 9/20 vs 10/20.
- Per-process windows remain unchanged while other processes reference memory. New-process demand can turn another warning on; cleanup can turn remaining warnings off.
- Warning logs record transitions only. Working-set histories forget references outside the last 20 entries.
- Phase-change tests run all three policies, confirm sustained warning under pressure, and require working-set size 2 with warning off at reference 260.
- An independent list-based FIFO/LRU oracle is compared against 96 seeded combinations: 12 seeds x 4 frame counts x 2 policies, including process completion.
- Randomized read/write accounting checks all three policies at three frame counts. Engine assertions verify mapping consistency, unique residency, capacity and counter identities before/after cleanup.
- Dirty write-back attribution, repeated writes, final flushes, utilization sampling, weighted system rates and independent-run resets are tested.
- Input failures cover missing/wrong headers, blank rows, wrong field counts, invalid PID/page/op, malformed CSV and invalid frame counts. A bad later row must leave no partial run-output directory.
- CLI checks cover trace generation/metadata, simulation outputs, empty-run rates and error exit status. Workload tests verify reproducibility, unequal process lifetimes and read/write probability endpoints.

## Tests added in the final phase

| Test | What it checks |
|---|---|
| `test_against_independent_clock_oracle` | Engine Clock fault counts equal an independently written second-chance model on 48 seeded multi-process traces (12 seeds x 4 frame counts), including completion |
| `test_custom_window_size`, `test_custom_threshold` | Window W = 5 starts warning at the 5th reference and forgets older pages; 15/20 faults warn at T = 0.75 but not at T = 0.80 |
| `test_invalid_analysis_settings`, `test_invalid_settings_rejected` | Window 0, negative, fractional or boolean, and thresholds 0, below 0, above 1 or non-numeric are rejected |
| `test_defaults_match_proposal`, `test_default_settings_recorded` | Defaults remain W = 20 and T = 0.50 and are recorded in the summary |
| `test_window_changes_warning_but_not_replacement` | A shorter window detects the phase change earlier without changing fault counts |
| `test_reproducible_and_in_range`, `test_hot_probability_endpoints`, `test_invalid_settings` (skewed) | Skewed generator is seed-reproducible, stays in each PID's page range, honours probabilities 0 and 1, and rejects bad settings |
| `test_policies_differ_on_skewed_workload` | On the bundled skewed trace with 12 frames, faults satisfy LRU < Clock < FIFO |
| `test_cli_generate_skewed_presets`, `test_cli_custom_skewed_requires_cold_pages` | CLI generation of `skewed` and `custom-skewed` traces, metadata, and the missing-argument error |
| `test_cli_window_and_threshold_recorded`, `test_cli_rejects_invalid_analysis_settings` | `--window`/`--threshold` reach the saved summary; invalid values exit with status 2 |

## Reproduce

```bash
python -m unittest discover -s tests -v
python run_demo.py
```

For algorithm explanations and model assumptions, see `DESIGN.md`. For observed experiment metrics and warning delays, see `../results/RESULTS.md`.

# Test report

## Verification performed

- The simulator and tests are written in C (C11) and built with gcc 16.1.0 (MSYS2 UCRT64) on Windows 11 with `-Wall -Wextra -pedantic` and no warnings. It was also built and tested on Linux (Ubuntu 24.04 under WSL, gcc 13.3.0): no warnings, 60 tests passed, identical traces.
- `vmsim` (built with `make test` or `build.ps1 -Test`): **60 tests passed** (31 normal, 15 boundary, 14 error). The actual console output is saved in `output.txt`.
- The C program was also checked against the earlier Python prototype: for the same seed it generates byte-identical traces, and on all 129 saved runs every summary, per-process count, eviction victim, warning transition and per-step working-set value is identical.
- Mutation check: deliberately breaking LRU (no stamp update on a hit) or the warning rule (`>=` instead of `>` for demand) makes 3 and 2 tests fail respectively; breaking Clock's bit clearing makes the run never finish, so the tests cannot pass.
- `run_demo` completed 60 comparison runs (5 workloads x 3 policies x 4 frame counts), a 48-run skewed frame sweep (1 to 16 frames), six chart runs, three window-sensitivity runs and a throughput benchmark. Commands and console output are saved in `../results/demo_output.txt`.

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
- Randomized read/write accounting checks all three policies at three frame counts. Engine `assert` checks verify unique residency and counter identities before and after cleanup.
- Dirty write-back attribution, repeated writes, final flushes, utilization sampling, weighted system rates and independent-run resets are tested.
- Input failures cover missing/wrong headers, blank rows, wrong field counts, invalid PID/page/op, malformed CSV and invalid frame counts. A bad later row must leave no partial run-output folder.
- CLI checks cover trace generation/metadata, simulation outputs, empty-run rates and error exit status. Workload tests verify reproducibility, unequal process lifetimes and read/write probability endpoints.

## Tests added in the final phase

| Test | What it checks |
|---|---|
| `against_independent_clock_oracle` | Engine Clock fault counts equal an independently written second-chance model on 48 seeded multi-process traces (12 seeds x 4 frame counts), including completion |
| `custom_window_size`, `custom_threshold` | Window W = 5 starts warning at the 5th reference and forgets older pages; 15/20 faults warn at T = 0.75 but not at T = 0.80 |
| `invalid_analysis_settings`, `invalid_settings_rejected` | Window 0 or negative, and thresholds 0, below 0, above 1 or not a number are rejected |
| `defaults_match_proposal`, `default_settings_recorded` | Defaults remain W = 20 and T = 0.50 and are recorded in the summary |
| `window_changes_warning_but_not_replacement` | A shorter window detects the phase change earlier without changing fault counts |
| `reproducible_and_in_range`, `hot_probability_endpoints`, `invalid_settings` (skewed) | Skewed generator is seed-reproducible, stays in each PID's page range, honours probabilities 0 and 1, and rejects bad settings |
| `policies_differ_on_skewed_workload` | On the bundled skewed trace with 12 frames, faults satisfy LRU < Clock < FIFO |
| `cli_generate_skewed_presets`, `cli_custom_skewed_requires_cold_pages` | CLI generation of `skewed` and `custom-skewed` traces, metadata, and the missing-argument error |
| `cli_window_and_threshold_recorded`, `cli_rejects_invalid_analysis_settings` | `--window`/`--threshold` reach the saved summary; invalid values exit with status 2 |

## Reproduce

```bash
make test        # or on Windows: powershell -ExecutionPolicy Bypass -File build.ps1 -Test
sh run_demo.sh   # or on Windows: powershell -ExecutionPolicy Bypass -File run_demo.ps1
```

For algorithm explanations and model assumptions, see `DESIGN.md`. For observed experiment metrics and warning delays, see `../results/RESULTS.md`.

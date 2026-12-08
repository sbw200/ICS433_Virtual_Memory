#!/usr/bin/env sh
# Rebuild the saved traces, every experiment, the charts and results/RESULTS.md.
# Usage (from the project folder): sh run_demo.sh
set -e
cd "$(dirname "$0")"
make vmsim
mkdir -p results
LOG=results/demo_output.txt
: > "$LOG"

vm() {
    echo "\$ ./vmsim $*" >> "$LOG"
    ./vmsim "$@" | tee -a "$LOG"
    echo >> "$LOG"
}

for name in locality pressure phase skewed anomaly; do
    vm generate --workload "$name" --seed 11 --out "traces/$name.csv"
    vm compare --trace "traces/$name.csv" --frames 2 3 4 8 --out "results/$name"
done
vm compare --trace traces/skewed.csv --frames 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 --out results/skewed_sweep
for policy in fifo lru clock; do
    vm run --trace traces/phase.csv --frames 4 --policy "$policy" --plot --out "results/phase/${policy}_F4"
    vm run --trace traces/skewed.csv --frames 8 --policy "$policy" --plot --out "results/skewed/${policy}_F8"
done
for window in 10 20 40; do
    vm run --trace traces/phase.csv --frames 4 --policy lru --window "$window" --plot --out "results/sensitivity/lru_F4_W$window"
done
vm bench --trace traces/skewed.csv --out results/benchmark.csv

{ ${CC:-gcc} --version | head -n 1; uname -srm; } > results/environment.txt
${VMSIM_PYTHON:-python3} visualize.py results
echo "Complete. Open results/RESULTS.md and results/*/fault_comparison.png."

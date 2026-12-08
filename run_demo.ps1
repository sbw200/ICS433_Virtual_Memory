# Rebuild the saved traces, every experiment, the charts and results/RESULTS.md (Windows).
# Usage (from the project folder): powershell -ExecutionPolicy Bypass -File run_demo.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
& .\build.ps1
New-Item -ItemType Directory -Force results | Out-Null
$log = "results/demo_output.txt"
Set-Content -Encoding utf8 $log ""

function Invoke-Vmsim {
    Add-Content -Encoding utf8 $log ("$ vmsim " + ($args -join " "))
    $output = & .\vmsim.exe @args
    if ($LASTEXITCODE -ne 0) { throw "vmsim $($args -join ' ') failed" }
    $output | ForEach-Object { Write-Output $_ }
    Add-Content -Encoding utf8 $log ($output + "")
}

foreach ($name in "locality", "pressure", "phase", "skewed", "anomaly") {
    Invoke-Vmsim generate --workload $name --seed 11 --out "traces/$name.csv"
    Invoke-Vmsim compare --trace "traces/$name.csv" --frames 2 3 4 8 --out "results/$name"
}
Invoke-Vmsim compare --trace traces/skewed.csv --frames 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 --out results/skewed_sweep
foreach ($policy in "fifo", "lru", "clock") {
    Invoke-Vmsim run --trace traces/phase.csv --frames 4 --policy $policy --plot --out "results/phase/${policy}_F4"
    Invoke-Vmsim run --trace traces/skewed.csv --frames 8 --policy $policy --plot --out "results/skewed/${policy}_F8"
}
foreach ($window in 10, 20, 40) {
    Invoke-Vmsim run --trace traces/phase.csv --frames 4 --policy lru --window $window --plot --out "results/sensitivity/lru_F4_W$window"
}
Invoke-Vmsim bench --trace traces/skewed.csv --out results/benchmark.csv

$gccVersion = (& gcc --version)[0]
$os = (Get-CimInstance Win32_OperatingSystem).Caption
Set-Content -Encoding utf8 results/environment.txt "$gccVersion`n$os"
$python = if ($env:VMSIM_PYTHON) { $env:VMSIM_PYTHON } else { "python" }
& $python visualize.py results
Write-Output "Complete. Open results/RESULTS.md and results/*/fault_comparison.png."

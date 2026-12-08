# Build vmsim.exe and test_vmsim.exe on Windows.
# Usage: powershell -ExecutionPolicy Bypass -File build.ps1          (build)
#        powershell -ExecutionPolicy Bypass -File build.ps1 -Test    (build and run the tests)
param([switch]$Test)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Use gcc from PATH, or the usual MSYS2 location.
$gcc = (Get-Command gcc -ErrorAction SilentlyContinue).Source
if (-not $gcc -and (Test-Path "C:\msys64\ucrt64\bin\gcc.exe")) {
    $env:PATH = "C:\msys64\ucrt64\bin;" + $env:PATH
    $gcc = "C:\msys64\ucrt64\bin\gcc.exe"
}
if (-not $gcc) { throw "gcc not found. Install MSYS2 (https://www.msys2.org) and run: pacman -S mingw-w64-ucrt-x86_64-gcc" }

$flags = "-std=c11", "-O2", "-Wall", "-Wextra", "-pedantic"
$src = "src/util.c", "src/rng.c", "src/trace.c", "src/workload.c", "src/policy.c",
       "src/analysis.c", "src/engine.c", "src/output.c", "src/cli.c"

& $gcc @flags -o vmsim.exe @src src/main.c -lm
if ($LASTEXITCODE -ne 0) { throw "build failed" }
& $gcc @flags -o test_vmsim.exe tests/test_vmsim.c @src -lm
if ($LASTEXITCODE -ne 0) { throw "test build failed" }
Write-Output "Built vmsim.exe and test_vmsim.exe"

if ($Test) {
    .\test_vmsim.exe
    if ($LASTEXITCODE -ne 0) { throw "tests failed" }
}

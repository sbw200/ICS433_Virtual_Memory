# One-shot setup, test and experiment run for Windows PowerShell.
# Usage: powershell -ExecutionPolicy Bypass -File run_all.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Get-Command py -ErrorAction SilentlyContinue) { py -m venv .venv } else { python -m venv .venv }
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "tests failed" }
& $python run_demo.py
& $python docs/report/make_figures.py
Write-Output "Done. See results/RESULTS.md and docs/FINAL_REPORT.pdf"

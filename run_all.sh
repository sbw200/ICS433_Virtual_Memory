#!/usr/bin/env sh
# One-shot setup, test and experiment run for Linux/WSL/macOS.
# Usage: sh run_all.sh
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python run_demo.py
python docs/report/make_figures.py
echo "Done. See results/RESULTS.md and docs/FINAL_REPORT.pdf"

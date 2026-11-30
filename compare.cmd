@echo off
setlocal
cd /d "%~dp0"

rem WS4.2 comparison over Y's reports, runnable from any directory.
rem   compare.cmd --workload medium
rem   compare.cmd --workload medium --out logs\reports\comparison.md --csv logs\reports\comparison.csv
rem   compare.cmd --ids 20261130-152809,20261130-152948,20261130-153112 --out logs\reports\comparison_wan.md
rem The script cd's to the repo root first, so --out/--csv are relative to the
rem project (never to the shell's cwd, which is how a stray logs\ folder happens).
rem No pause on error: this one is meant to be scripted.

if not exist "venv\Scripts\python.exe" (
    echo venv not found. Run:
    echo   py -3.13 -m venv venv
    echo   venv\Scripts\python.exe -m pip install -r requirements.txt
    exit /b 1
)

venv\Scripts\python.exe tools\compare_reports.py %*
exit /b %errorlevel%

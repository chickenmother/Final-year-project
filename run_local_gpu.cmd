@echo off
setlocal
cd /d "%~dp0"

rem Ensure a live visible game window on Windows desktop (never inherit headless dummy).
set "SDL_VIDEODRIVER="

if not exist "venv\Scripts\python.exe" (
    echo venv not found. Run:
    echo   py -3.13 -m venv venv
    echo   venv\Scripts\python.exe -m pip install -r requirements.txt
    exit /b 1
)

venv\Scripts\python.exe -c "import moderngl" 2>nul
if errorlevel 1 (
    echo moderngl is not installed in venv. Run:
    echo   venv\Scripts\python.exe -m pip install -r requirements.txt
    exit /b 1
)

echo Launching live windowed local GPU floor on %COMPUTERNAME%...
echo Tip: pass --push to auto-commit and push results, --repeats 3 for full repeats, or --include-720p for 720p+1080p.
venv\Scripts\python.exe tools\local_floor_matrix.py --renderer gpu --repeats 1 --duration 20 --warmup 3 %*

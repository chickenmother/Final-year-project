@echo off
setlocal
cd /d "%~dp0"

if /i "%~1"=="-h" goto :usage
if /i "%~1"=="--help" goto :usage
if /i "%~1"=="/?" goto :usage

rem Ensure a visible Pygame window (never inherit SDL_VIDEODRIVER=dummy).
set "SDL_VIDEODRIVER="

rem Arguments:
rem   %1 = Middle Y IP address   (default: 192.168.0.180)
rem   %2 = Renderer: gpu | cpu   (default: gpu)
rem   %3 = GPU quality base tier (default: low; plan render_overdraw escalates low/high/ultra/stress)
set "FYP_Y_IP=%~1"
if "%FYP_Y_IP%"=="" set "FYP_Y_IP=192.168.0.180"

set "FYP_RENDERER=%~2"
if "%FYP_RENDERER%"=="" set "FYP_RENDERER=gpu"

set "FYP_TEST=1"
if "%FYP_WIN_SIZE%"=="" set "FYP_WIN_SIZE=auto"
if "%FYP_Z_DECODER%"=="" set "FYP_Z_DECODER=h264"

if /i "%FYP_RENDERER%"=="gpu" (
    if not "%~3"=="" (
        set "FYP_GPU_QUALITY=%~3"
    ) else if "%FYP_GPU_QUALITY%"=="" (
        set "FYP_GPU_QUALITY=low"
    )
) else (
    set "FYP_RENDERER=cpu"
    set "FYP_GPU_QUALITY="
)

if not exist "venv\Scripts\python.exe" (
    echo venv not found. Run: py -3.13 -m venv venv
    echo                 then: venv\Scripts\python.exe -m pip install -r requirements.txt
    exit /b 1
)

echo End Z (TEST MODE): Y=%FYP_Y_IP%:8000 ^| renderer=%FYP_RENDERER% ^| quality=%FYP_GPU_QUALITY% ^| win=%FYP_WIN_SIZE% ^| decoder=%FYP_Z_DECODER%
echo.
venv\Scripts\python.exe -u z_client.py
exit /b %ERRORLEVEL%

:usage
echo Usage: run_z_test.cmd [Y_IP] [gpu^|cpu] [low^|medium^|high^|ultra^|stress]
echo Defaults: Y_IP=192.168.0.180, renderer=gpu, gpu_quality=low (escalated by plan render_overdraw)
echo Examples:
echo   run_z_test.cmd
echo   run_z_test.cmd 192.168.0.180 gpu low
echo   run_z_test.cmd 192.168.0.180 cpu
exit /b 0

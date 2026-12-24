@echo off
setlocal EnableExtensions
title NEC MR05LN IMEI Repair
cd /d "%~dp0"

echo ============================================================
echo   NEC MR05LN - automatic IMEI repair (NV + factory copies)
echo ============================================================
echo.
set "IMEI="
set /p "IMEI=Enter the 15-digit IMEI: "
if not defined IMEI (
    echo.
    echo No IMEI entered. Nothing was changed.
    if not defined MR05LN_NO_PAUSE pause
    exit /b 2
)

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo ERROR: Python 3 was not found in PATH.
    echo Install Python 3.9-3.12 and run this script again.
    if not defined MR05LN_NO_PAUSE pause
    exit /b 1
)

echo.
echo Starting automatic repair for IMEI %IMEI% ...
echo.
python "%~dp0mr05ln_imei_repair.py" "%IMEI%" %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
    echo Repair completed successfully.
) else (
    echo Repair FAILED with exit code %RC%.
    echo Read the log in the logs folder before trying again.
)
if not defined MR05LN_NO_PAUSE pause
exit /b %RC%

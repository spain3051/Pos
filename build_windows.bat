@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================
echo Restaurant POS - Windows EXE build
echo ============================================

set "PYEXE="
where python >nul 2>nul
if %errorlevel%==0 set "PYEXE=python"
if not defined PYEXE (
  where py >nul 2>nul
  if %errorlevel%==0 set "PYEXE=py -3"
)

if not defined PYEXE (
  echo ERROR: Python was not found. This script builds the developer package only.
  echo You do NOT need Python to run the finished RestaurantPOS.exe.
  echo Use the cloud Windows build workflow in .github\workflows\build-windows.yml,
  echo or install Python 3.11+ only on the build machine and run this file again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  %PYEXE% -m venv .venv
  if errorlevel 1 goto :failed
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :failed
python -m pip install -r requirements.txt
if errorlevel 1 goto :failed
python -m PyInstaller --noconfirm --clean --windowed --name RestaurantPOS --collect-all PySide6 main.py
if errorlevel 1 goto :failed

if not exist "dist\RestaurantPOS\RestaurantPOS.exe" goto :failed

echo.
echo BUILD SUCCESS: dist\RestaurantPOS\RestaurantPOS.exe
echo Copy the ENTIRE dist\RestaurantPOS folder to the target PC.
echo The target PC does not need Python or PyInstaller.
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. No usable EXE was confirmed. Read the error above.
pause
exit /b 1

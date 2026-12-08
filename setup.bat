@echo off
cd /d "%~dp0"
python --version
python -m venv venv
if errorlevel 1 (
  echo Could not create the venv. Is Python 3.10 to 3.12 installed and in PATH?
  pause
  exit /b 1
)
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo ---- A package failed to install. Copy the error above when reporting this issue. ----
  pause
  exit /b 1
)
echo Setup done. Now run run.bat
pause

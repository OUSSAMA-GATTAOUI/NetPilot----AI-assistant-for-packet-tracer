@echo off
cd /d "%~dp0"
if not exist venv\Scripts\activate.bat (
  echo venv not found. Run setup.bat first.
  pause
  exit /b 1
)
call venv\Scripts\activate.bat
python main.py %*
echo.
echo ---- The app stopped. Copy the error above when reporting this issue. ----
pause

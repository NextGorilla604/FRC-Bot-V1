@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Could not find .venv. Run the existing run_agent.bat once to set up dependencies.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" agent.py
if errorlevel 1 pause

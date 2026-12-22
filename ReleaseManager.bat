@echo off
cd /d "%~dp0"
if exist "python\pythonw.exe" if exist "python\python.exe" (
  "python\python.exe" -I -c "import tkinter" >nul 2>&1
  if not errorlevel 1 (
    start "" "%~dp0python\pythonw.exe" "%~dp0tools\release_manager.py"
    exit /b 0
  )
)
where pyw >nul 2>&1
if not errorlevel 1 (
  py -3 -c "import tkinter" >nul 2>&1
  if not errorlevel 1 (
    start "" pyw -3 "%~dp0tools\release_manager.py"
    exit /b 0
  )
)
where pythonw >nul 2>&1
if not errorlevel 1 (
  python -c "import tkinter" >nul 2>&1
  if not errorlevel 1 (
    start "" pythonw "%~dp0tools\release_manager.py"
    exit /b 0
  )
)
echo A Python 3 installation with Tkinter is required to run the release manager.
pause
exit /b 1

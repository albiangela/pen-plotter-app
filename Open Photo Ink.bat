@echo off
setlocal DisableDelayedExpansion
title Photo / Ink - Local studio
pushd "%~dp0"
if errorlevel 1 goto failed
if not exist ".venv-windows\Scripts\python.exe" goto missing
if /i "%~1"=="--check" goto check
echo Opening Photo / Ink at http://127.0.0.1:8766/
echo Keep this window open while using the studio. Press Ctrl+C to stop.
".venv-windows\Scripts\python.exe" -X utf8 studio_server.py --open
if errorlevel 1 goto failed
popd
exit /b 0

:check
".venv-windows\Scripts\python.exe" -X utf8 check_install.py
if errorlevel 1 goto failed
popd
exit /b 0

:missing
echo Run "Install Photo Ink.bat" in this folder first.
pause
exit /b 1

:failed
echo.
echo The studio could not start. See the error above.
echo If dependencies are missing, run "Install Photo Ink.bat" again.
pause
exit /b 1

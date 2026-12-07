@echo off
setlocal DisableDelayedExpansion
title Photo / Ink - Windows setup
pushd "%~dp0"
if errorlevel 1 goto failed
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-windows.ps1"
if errorlevel 1 goto failed
popd
echo.
echo Setup finished. Opening Photo / Ink...
call "%~dp0Open Photo Ink.bat"
exit /b %errorlevel%

:failed
echo.
echo Setup did not finish. See the error above, then run this installer again.
pause
exit /b 1

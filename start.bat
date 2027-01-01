@echo off
rem Double-click this on Windows. It needs nothing installed and no administrator rights.
setlocal
rem Settings inherited from a newer PowerShell would hide the built-in commands from this one.
set "PSModulePath="
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
set "code=%errorlevel%"
if not "%code%"=="0" if not defined CI pause
exit /b %code%

@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_james.ps1"
set "JAMES_EXIT_CODE=%ERRORLEVEL%"
if not "%JAMES_EXIT_CODE%"=="0" pause
exit /b %JAMES_EXIT_CODE%

@echo off
setlocal
chcp 65001 >nul
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0scripts\Start.ps1" --update-dependencies
set "result=%errorlevel%"
if "%~1"=="" pause
exit /b %result%

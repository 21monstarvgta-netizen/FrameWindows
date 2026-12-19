@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set /p exe=<python-path.txt
"%exe%" rollback.py
popd
pause

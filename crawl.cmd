@echo off
rem Double-click to start or resume the match crawl. Safe to run again any time:
rem games that are already downloaded are skipped.
cd /d "%~dp0"
title LoL match crawl
.venv\Scripts\python.exe -u -m lolpred.collect
echo.
echo Crawl stopped. Press any key to close this window.
pause >nul

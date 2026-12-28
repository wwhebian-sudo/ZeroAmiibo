@echo off
chcp 65001 >nul
cd /d "%~dp0"
python main.py --driver tk --scale 3
if errorlevel 1 pause

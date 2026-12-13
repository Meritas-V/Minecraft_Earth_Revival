@echo off
if "%1"=="" (echo usage: build_apk.bat YOUR_PC_LAN_IP [--debug] [--clamp-mode] & exit /b 1)
cd /d "%~dp0"
python patch\patch_apk.py %1 %2 %3
pause

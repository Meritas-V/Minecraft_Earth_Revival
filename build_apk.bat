@echo off
if "%1"=="" (echo usage: build_apk.bat YOUR_PC_LAN_IP [--debug] [--clamp-mode] [--crack-tick] [--crack-visible] [--crack-events] [--hand-force] [--ar-keep] [--back-to-map] [--all-blocks] [--arrow-trail] [--big-tappables] [--with-server] [--clean] [--no-timer] [--own-code] [--store] & exit /b 1)
cd /d "%~dp0"
python patch\patch_apk.py %*
pause

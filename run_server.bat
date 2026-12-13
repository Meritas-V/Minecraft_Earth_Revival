@echo off
if not "%1"=="" set MCE_HOST_IP=%1
cd /d "%~dp0server"
if defined MCE_HOST_IP (echo Bedrock host handed to the game: %MCE_HOST_IP%) else (echo Bedrock host handed to the game: 10.0.2.2 [emulator])
python mock_server.py
pause

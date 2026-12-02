@echo off
rem Save your own game account from the official servers for offline play (asks first). See README.
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0server\export_account.ps1"

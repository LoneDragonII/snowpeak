@echo off
rem Snowpeak: play the game offline. Put your game folder in .\game first (see README).
start "" powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0server\snowpeak.ps1"

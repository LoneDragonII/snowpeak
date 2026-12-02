@echo off
rem Emergency cleanup: stops everything Snowpeak may have started, removes its hosts-file lines, and shows the result.
rem Windows asks for administrator rights (needed to edit the hosts file).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -WorkingDirectory '%~dp0server' -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-NoExit','-File','\"%~dp0server\stop_offline.ps1\"'"

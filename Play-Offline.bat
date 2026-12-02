@echo off
rem Play the game offline with the Snowpeak local server. Works with all network adapters disabled.
rem Windows asks for administrator rights once (needed to point the login SDK's host names at this PC in the
rem hosts file; those lines are removed automatically when the game closes). Progress shows in the admin window.
rem   Play-Offline.bat -DryRun   = start and test everything, then clean up (no game)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0server\play_offline.ps1" %*
if errorlevel 1 pause

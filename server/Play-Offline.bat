@echo off
rem Play the game offline with the Snowpeak local server, with a console window (for testing; players use Snowpeak.bat). Works with all network adapters disabled.
rem Windows asks for administrator rights once (needed to point the login SDK's host names at this PC in the
rem hosts file; those lines are removed automatically when the game closes). Progress shows in the admin window.
rem   server\Play-Offline.bat -DryRun   = start and test everything, then clean up (no game)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0play_offline.ps1" %*
if errorlevel 1 pause

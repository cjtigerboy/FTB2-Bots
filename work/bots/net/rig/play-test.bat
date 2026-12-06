@echo off
rem One visible window of the FTB2 client test copy (work\tools\ppsspp-2, profile "client"),
rem joined to our hidden host, with traffic and input logging. Close the PPSSPP window to finish:
rem logs land in work\re\capture\play-<time>\, the hidden host closes and the capture is committed.
cd /d "%~dp0"
"%~dp0..\..\..\tools\venv\Scripts\python.exe" -I "%~dp0play_test.py" %*
pause

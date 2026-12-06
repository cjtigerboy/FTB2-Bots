@echo off
rem One visible FTB2 CLIENT window (our test copy, never your own PPSSPP) with traffic and input logging.
rem Close the window to finish. Logs: work\re\capture\hands-<date>\client\
cd /d "%~dp0"
"%~dp0..\..\..\tools\venv\Scripts\python.exe" -I "%~dp0window_session.py" --role client
pause

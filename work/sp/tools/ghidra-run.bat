@echo off
rem Headless Ghidra on this folder's project copy, capped heap. Usage: ghidra-run.bat <Script.java> [args]
set "GHIDRA_HEADLESS_MAXMEM=1200M"
for %%I in ("%~dp0..") do set "SP=%%~fI"
for %%I in ("%~dp0..\..\tools") do set "TOOLS=%%~fI"
call "%TOOLS%\ghidra-headless.bat" "%SP%\ghidra" FTB2 -process SOCOMPSP.PRX -noanalysis -readOnly -scriptPath "%SP%\scripts" -postScript %* < nul

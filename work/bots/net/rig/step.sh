#!/bin/sh
# step.sh <button|wait> <wait_s> <shot_name>  : press a button (logged for replay), wait, VRAM screenshot
cd "$(dirname "$0")/../../.." || exit 1
P=tools/venv/Scripts/python.exe
if [ "$1" != "wait" ]; then
  $P -I bots/net/rig/ppsspp_dbg.py --port 45001 press "$1" 4 >/dev/null && echo "press $1 wait $2" >> re/capture/menu-inputs.txt
else
  echo "wait $2" >> re/capture/menu-inputs.txt
fi
$P -c "import sys,time;time.sleep(float(sys.argv[1]))" "$2"
$P -I bots/net/rig/ppsspp_dbg.py --port 45001 vshot "re/capture/shots/$3.png" >/dev/null && echo "re/capture/shots/$3.png"

#!/usr/bin/env bash
# ----------------------------------------------------------------------------
#  Author       : Deepak
#  Designation  : Sr. VLSI Engineer
#  Organization : NIELIT CoE
# ----------------------------------------------------------------------------
# echiphub_chrome.sh - start your installed Google Chrome (Windows, from WSL) for the echiphub portal automation.
#
#   bash echiphub_chrome.sh            start Chrome (if not already running) and open https://verify.echiphub.in/
#   bash echiphub_chrome.sh --status   is it running / is the debug port open
#   bash echiphub_chrome.sh --stop     close this Chrome window (the profile and the login stay)
#
# Chrome runs with its OWN profile (%LOCALAPPDATA%\echiphub-chrome-profile), not your normal Chrome profile, so your
# everyday browsing is untouched and the echiphub login is kept between runs (session reuse). The remote-debugging port
# (default 9222) listens on 127.0.0.1 only. Both echiphub_portal.py (Python Playwright) and the Playwright MCP server
# attach to this Chrome over CDP:  http://127.0.0.1:9222   (WSL networkingMode=mirrored makes it reachable from WSL).
set -uo pipefail
PORT=${ECHIPHUB_CDP_PORT:-9222}
URL=${ECHIPHUB_URL:-https://verify.echiphub.in/}
CHROME=${ECHIPHUB_CHROME:-"/mnt/c/Program Files/Google/Chrome/Application/chrome.exe"}
[ -x "$CHROME" ] || CHROME="/mnt/c/Program Files (x86)/Google/Chrome/Application/chrome.exe"
LOCALAPP=$(cmd.exe /c "echo %LOCALAPPDATA%" 2>/dev/null | tr -d '\r')
PROFILE="${LOCALAPP}\\echiphub-chrome-profile"

up() { curl -s --max-time 2 "http://127.0.0.1:$PORT/json/version" >/dev/null 2>&1; }

case "${1:-}" in
  --status)
    if up; then echo "echiphub Chrome: running, CDP http://127.0.0.1:$PORT"; curl -s "http://127.0.0.1:$PORT/json/version" | grep -E '"Browser"'; exit 0
    else echo "echiphub Chrome: not running"; exit 1; fi ;;
  --stop)
    if up; then
      ws=$(curl -s "http://127.0.0.1:$PORT/json/version" | sed -n 's/.*"webSocketDebuggerUrl": *"\([^"]*\)".*/\1/p')
      python3 - "$ws" <<'EOF'
import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp(sys.argv[1].replace("ws://", "http://").split("/devtools")[0])
    b.close()
EOF
      echo "echiphub Chrome closed (profile and login kept)"
    else echo "echiphub Chrome: not running"; fi
    exit 0 ;;
esac

[ -x "$CHROME" ] || { echo "ERROR: Google Chrome not found (set ECHIPHUB_CHROME to chrome.exe)"; exit 2; }
if up; then echo "echiphub Chrome already running (CDP http://127.0.0.1:$PORT)"; exit 0; fi
"$CHROME" --remote-debugging-port="$PORT" --remote-debugging-address=127.0.0.1 --user-data-dir="$PROFILE" \
  --no-first-run --no-default-browser-check "$URL" >/dev/null 2>&1 &
for i in $(seq 1 40); do up && break; sleep 0.5; done
if up; then echo "echiphub Chrome started: profile $PROFILE, CDP http://127.0.0.1:$PORT"; exit 0; fi
echo "ERROR: Chrome did not open the debug port $PORT (is networkingMode=mirrored set in %USERPROFILE%\\.wslconfig?)"; exit 1

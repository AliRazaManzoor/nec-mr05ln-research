"""Drive the installed WebUI endpoint through one full repair cycle.

This test is intentionally non-destructive to the IMEI value: it submits the
IMEI that is already active, while /etc/imei_webui/test_force_write makes the
worker exercise the NAND rewrite and both reboot phases anyway.
"""

import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import os
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

BASE = "http://192.168.179.1"
URL = BASE + "/common/imei_repair.cgi"
IMEI = os.environ.get("MR05_TEST_IMEI", "<REDACTED_ID>")
HERE = Path(__file__).resolve().parent
ANALYSIS = HERE.parent / "analysis"

fields = {"password": "admin", "imei": IMEI}
req = urllib.request.Request(
    URL,
    data=urllib.parse.urlencode(fields).encode(),
    headers={"User-Agent": "MR05LN IMEI WebUI test", "Content-Type": "application/x-www-form-urlencoded"},
)
started = time.time()
body = b""
try:
    with urllib.request.urlopen(req, timeout=20) as response:
        body = response.read()
        print("POST status:", response.status, "bytes:", len(body))
except Exception as exc:
    print("POST response was interrupted:", type(exc).__name__, exc)
(ANALYSIS / "webui_imei_e2e_post.html").write_bytes(body)
text = body.decode("utf-8", "replace")
match = re.search(r'var token = "([0-9a-f]{32})";', text)
if not match:
    print("NO TOKEN IN POST RESPONSE")
    print(text[:300].encode("ascii", "backslashreplace").decode())
    sys.exit(2)
token = match.group(1)
print("token received:", token[:8] + "...")

cleared = None
last_state = None
log_lines = []
deadline = started + 330
while time.time() < deadline:
    now = time.time()
    try:
        query = urllib.parse.urlencode({"status": "1", "job": token, "_": str(int(now * 1000))})
        with urllib.request.urlopen(URL + "?" + query, timeout=3) as response:
            raw = response.read().decode("utf-8", "replace")
            cleared = "reachable"
        data = {}
        for line in raw.replace("\r", "").split("\n"):
            if "=" in line:
                key, value = line.split("=", 1)
                data[key] = value
        state = data.get("state", "UNKNOWN")
        message = data.get("message", "")
        if state != last_state:
            stamp = time.strftime("%H:%M:%S")
            line = f"[{stamp} +{now-started:.1f}s] {state}: {message}"
            print(line)
            log_lines.append(line)
            (ANALYSIS / "webui_imei_e2e_poll.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            last_state = state
        if state in ("SUCCESS", "FAILED"):
            print("TERMINAL:", state, "elapsed:", round(now - started, 1))
            sys.exit(0 if state == "SUCCESS" else 3)
    except Exception as exc:
        if cleared != "unreachable":
            stamp = time.strftime("%H:%M:%S")
            line = f"[{stamp} +{time.time()-started:.1f}s] router temporarily unreachable ({type(exc).__name__})"
            print(line)
            log_lines.append(line)
            (ANALYSIS / "webui_imei_e2e_poll.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            cleared = "unreachable"
    time.sleep(2)

print("TIMED OUT; last state:", last_state)
sys.exit(4)

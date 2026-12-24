"""Small non-interactive telnet client for the MR05LN lab check.

Reads newline-separated shell commands from stdin and writes their output.
Designed for a root login on the user's router over the LAN.
"""
import os
import sys
import time
import telnetlib
import uuid

HOST = os.environ.get("ROUTER_IP", "192.168.179.1")
USER = os.environ.get("ROUTER_USER", "root")
PASSWORD = os.environ.get("ROUTER_PASSWORD", "root")
TIMEOUT = float(os.environ.get("ROUTER_TIMEOUT", "20"))

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")


def clean(data):
    text = "".join(chr(x) if x in (9, 10, 13) or 32 <= x < 127 else "." for x in data)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def login():
    tn = telnetlib.Telnet(HOST, 23, timeout=8)
    idx, match, data = tn.expect([b"login: ", b"Password: ", b"# ", b"$ "], 6)
    if idx < 0:
        raise RuntimeError("no login prompt: " + clean(data)[-500:])
    if idx == 0:
        tn.write((USER + "\n").encode())
        idx, match, data = tn.expect([b"Password: ", b"# ", b"$ ", b"Login incorrect"], 5)
        if idx == 1 or idx == 2:
            return tn
        if idx != 0:
            raise RuntimeError("login failed: " + clean(data)[-500:])
    if idx == 0 or (match and b"Password" in match):
        tn.write((PASSWORD + "\n").encode())
        idx, match, data = tn.expect([b"# ", b"$ ", b"Login incorrect"], 6)
        if idx not in (0, 1):
            raise RuntimeError("password rejected: " + clean(data)[-500:])
    elif idx == 1 and match == b"Password: ":
        tn.write((PASSWORD + "\n").encode())
        idx, match, data = tn.expect([b"# ", b"$ ", b"Login incorrect"], 6)
        if idx not in (0, 1):
            raise RuntimeError("password rejected: " + clean(data)[-500:])
    # Disable paging noise for tiny BusyBox commands.
    tn.write(b"export TERM=dumb PAGER=cat\n")
    time.sleep(0.2)
    tn.read_very_eager()
    return tn


def run(tn, command, timeout):
    tag = uuid.uuid4().hex[:10]
    marker = "__MR05_DONE_" + tag + "__"
    tn.write(("{\n" + command + "\n} 2>&1\n").encode())
    # Build the marker with printf so the terminal's echo of this input line
    # does not itself contain the marker.  This prevents read_until() from
    # returning before the command has actually finished.
    tn.write(("printf '__MR05_DONE_%s__\\n' " + tag + "\n").encode())
    data = tn.read_until(marker.encode(), timeout)
    text = clean(data)
    text = text[:text.find(marker)] if marker in text else text
    # Drop the echoed command block up to the first newline after the closing brace.
    lines = text.splitlines()
    if lines:
        lines = lines[1:]
    if lines and lines[0].strip() in ("} 2>&1", "}"):
        lines = lines[1:]
    return "\n".join(lines).strip()


def main():
    tn = login()
    command = []
    for raw_line in sys.stdin:
        line = raw_line.rstrip("\r\n")
        if line == "--END--":
            if command:
                cmd = "\n".join(command)
                print(run(tn, cmd, TIMEOUT), flush=True)
                command = []
            continue
        if line == "--SLEEP--":
            time.sleep(1)
            continue
        command.append(line)
    if command:
        print(run(tn, "\n".join(command), TIMEOUT), flush=True)
    tn.close()


if __name__ == "__main__":
    main()

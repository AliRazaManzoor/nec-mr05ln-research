"""Guarded restore of the MR05LN factory MTD from a verified PC backup.

Run only while the router is reachable on its management network. This
performs a NAND write. The caller intentionally separates upload/verify from
the actual mtdblock write so the exact transfer can be checked first.
"""
import base64
import hashlib
import re
import sys
import time
import telnetlib
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
HOST = "192.168.179.1"
GOOD = Path(r"E:\nec research\nec mr05ln repair imei\backups\factory_mtd9_expected_20261222_000937.bin")
DAMAGED = Path("recovery/mtd9_damaged_from_router.bin")
GOOD_SHA = "e75c5438818a5630910833dbfa7eb078780084d208cdc9c4c47e38500b741b84"
DAMAGED_SHA = "e6d12799c96a06182daa12a250c8799ee6ef6c59426531bad0cd08c2eff36395"
REMOTE_GOOD = "/tmp/mr05_factory_restore_e75c.bin"
REMOTE_B64 = "/tmp/mr05_factory_restore_e75c.b64"


def login():
    tn = telnetlib.Telnet(HOST, 23, timeout=10)
    tn.read_until(b"login: ", 8)
    tn.write(b"root\n")
    tn.read_until(b"# ", 8)
    tn.write(b"export TERM=dumb PAGER=cat\n")
    tn.read_until(b"# ", 6)
    return tn


def run(tn, cmd, timeout=30):
    tn.write(cmd.encode("ascii") + b"\n")
    data = tn.read_until(b"# ", timeout)
    if not data.endswith(b"# "):
        raise RuntimeError("command timed out: " + cmd)
    return data.decode("ascii", "backslashreplace").replace("\r", "")


def main():
    good = GOOD.read_bytes()
    bad = DAMAGED.read_bytes()
    assert len(good) == 1048576
    assert len(bad) == 1048576
    assert hashlib.sha256(good).hexdigest() == GOOD_SHA
    assert hashlib.sha256(bad).hexdigest() == DAMAGED_SHA
    print("LOCAL good", GOOD_SHA)
    print("LOCAL damaged snapshot", DAMAGED_SHA)

    tn = login()
    tn.write(b"stty -echo\n")
    echo_off_ack = tn.read_until(b"# ", 6)
    if not echo_off_ack.endswith(b"# "):
        raise RuntimeError("could not synchronize after stty -echo")

    # Confirm the device still holds the exact damaged image we downloaded.
    txt = run(tn, "sha256sum /dev/mtd9")
    print("LIVE mtd9 before:", txt.strip())
    if DAMAGED_SHA not in txt:
        raise SystemExit("ABORT: live mtd9 changed since the safety backup")

    b64 = base64.b64encode(good)
    lines = [b64[i:i + 76] for i in range(0, len(b64), 76)]
    print("Uploading", len(b64), "base64 bytes in", len(lines), "lines ...")
    tn.write(("cat > " + REMOTE_B64 + " <<'__MR05_FACTORY_B64__'\n").encode())
    for idx, line in enumerate(lines):
        tn.write(line + b"\n")
        if idx % 2048 == 0:
            print(" sent line", idx)
    tn.write(b"__MR05_FACTORY_B64__\n")
    tail = tn.read_until(b"# ", 120)
    if not tail.endswith(b"# "):
        raise RuntimeError("upload here-doc timed out")
    print("UPLOAD_DONE")
    out = run(tn, "base64 -d " + REMOTE_B64 + " > " + REMOTE_GOOD + " && wc -c " + REMOTE_GOOD + " && sha256sum " + REMOTE_GOOD)
    print("REMOTE upload verification:\n" + out)
    if GOOD_SHA not in out:
        raise SystemExit("ABORT: uploaded image checksum mismatch; nothing written")

    # Unlock factory write protection only if vendor tooling reports it; the
    # successful old worker relied on /dev/mtdblock9 writes directly. Do not
    # invent any extra hardware commands here.
    print("Writing verified image to /dev/mtdblock9 ...")
    out = run(tn, "dd if=" + REMOTE_GOOD + " of=/dev/mtdblock9 bs=4096 conv=fsync 2>&1; echo DD_RC=$?; sync")
    print("WRITE OUT:\n" + out)
    out2 = run(tn, "sha256sum /dev/mtd9 /dev/mtdblock9", 30)
    print("AFTER WRITE HASHES:\n" + out2)
    out3 = run(tn, "/usr/sbin/pfmgshow imei", 20)
    print("pfmgshow imei after restore:\n" + out3)
    tn.write(b"stty echo\n")
    tn.write(b"exit\n")
    tn.close()


if __name__ == "__main__":
    main()

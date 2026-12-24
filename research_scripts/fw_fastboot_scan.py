"""Inventory fastboot-related strings in every available MR05LN firmware dump."""
from __future__ import annotations
import hashlib, json, lzma, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
E = Path(r"E:\nec research")
OUT = ROOT / "analysis" / "fastboot_scan.json"

patterns = [b"fastboot", b"Fastboot", b"FASTBOOT", b"getvar:", b"download:", b"flash:", b"erase:",
            b"oem unlock", b"oem lock", b"oem verified", b"oem device-info", b"preflash",
            b"fastbootd", b"bootloader", b"reboot-bootloader", b"androidboot"]

def scan(data: bytes):
    rows = []
    low = data.lower()
    for pat in [b"fastboot", b"fastbootd", b"getvar:", b"download:", b"flash:", b"erase:",
                b"oem unlock", b"oem lock", b"oem verified", b"oem device-info", b"preflash"]:
        start = 0
        while True:
            i = low.find(pat, start)
            if i < 0:
                break
            a = max(0, i - 80); b = min(len(data), i + len(pat) + 160)
            # printable context, stops at long nonprintable runs
            frag = data[a:b]
            text = "".join(chr(x) if 32 <= x < 127 else (" " if x in (9,10,13) else ".") for x in frag)
            rows.append({"pattern": pat.decode(), "offset": i, "vaddr_if_file0": hex(i), "text": text})
            start = i + 1
    return rows

artifacts = []
seen = {}

def add(label, path, data):
    h = hashlib.sha256(data).hexdigest()
    rows = scan(data)
    artifacts.append({"label": label, "path": str(path), "size": len(data), "sha256": h,
                      "fastboot_hits": len(rows), "hits": rows})
    print(f"{label:34} {len(data):11} hits={len(rows):4} sha={h[:12]}")

for p in sorted((E / "extracted" / "partitions").glob("*.bin")):
    data = p.read_bytes()
    h = hashlib.sha256(data).hexdigest()
    if h in seen:
        print(f"{p.name:34} duplicate of {seen[h]} (sha={h[:12]})")
        continue
    seen[h] = p.name
    add("partition/" + p.name, p, data)

for p in sorted(ROOT.glob("[0-9]*.bin")):
    if p.name == "partition.bin":
        continue
    data = p.read_bytes()
    if not data:
        continue
    h = hashlib.sha256(data).hexdigest()
    if h in seen:
        print(f"{p.name:34} duplicate of {seen[h]} (sha={h[:12]})")
        continue
    seen[h] = p.name
    add("workspace-raw/" + p.name, p, data)

for p in sorted((ROOT / "decrypt fw" / "split").glob("*.lzma")):
    try:
        data = lzma.decompress(p.read_bytes())
    except Exception as exc:
        print("LZMA FAIL", p.name, exc)
        continue
    h = hashlib.sha256(data).hexdigest()
    if h in seen:
        print(f"{p.name:34} duplicate of {seen[h]} (sha={h[:12]})")
        continue
    seen[h] = p.name
    add("fw431-lzma/" + p.name, p, data)

# Scan the plain-text tinyfs/yaffs and any uncompressed extras that could carry scripts or helpers.
for p in sorted((E / "extracted" / "partitions").glob("12_tinyfs.bin")):
    # already scanned above if unique
    pass

OUT.write_text(json.dumps(artifacts, indent=1), encoding="utf-8")
print("wrote", OUT)

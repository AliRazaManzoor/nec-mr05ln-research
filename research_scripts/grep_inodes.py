"""Grep best-effort recovered UBIFS file content by inode, across both slots.

Usage: python analysis/grep_inodes.py "usb_composition|hsusb_next" [max_hits]
"""
import collections
import json
from pathlib import Path
import re
import sys

BASE = Path(r"E:\nec research\extracted")
LEB = 253952


def clean(data, limit=None):
    text = "".join(chr(x) if x in (9, 10, 13) or 32 <= x < 127 else "." for x in data)
    return text[:limit] if limit else text


pattern = re.compile(sys.argv[1].encode("latin1"), re.I)
try:
    max_hits = int(sys.argv[2]) if len(sys.argv) > 2 else 20
except IndexError:
    max_hits = 20

for image in ("system_rootfs", "system2_rootfs"):
    meta = json.loads((BASE / "catalog" / f"{image}_metadata.json").read_text("utf-8"))
    raw = (BASE / "ubifs_raw" / f"{image}.ubifs").read_bytes()
    paths = {int(k): v for k, v in meta["paths"].items()}
    data = collections.defaultdict(list)
    for node in meta["data_nodes"]:
        data[node["ino"]].append(node)
    print(f"\n=== {image} ===")
    n_report = 0
    for ino, nodes in sorted(data.items()):
        buf = bytearray()
        for node in sorted(nodes, key=lambda n: n["khash"]):
            if node["ctype"] == 0:
                start = node["lnum"] * LEB + node["offs"] + 48
                buf += raw[start:start + node["size"]]
        matches = list(pattern.finditer(bytes(buf)))
        if not matches:
            continue
        print(f"inode {ino} {paths.get(ino, '<unresolved>')} bytes={len(buf)} hits={len(matches)}")
        for match in matches[:3]:
            lo, hi = max(0, match.start() - 100), min(len(buf), match.end() + 180)
            print("  ", clean(buf[lo:hi]).replace("\n", "\\n").replace("\r", "\\r"))
        n_report += 1
        if n_report >= max_hits:
            print("... hit file limit reached ...")
            break

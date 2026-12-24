"""Best-effort reader for an inode carved from the NEC MR05LN UBIFS images.

Usage: python analysis/read_inode.py system2_rootfs 6362 > analysis/usb_composition.txt

Reads the metadata catalog and reconstructed raw UBIFS images in E:\\nec research.
Data nodes are accepted even when their CRC fails because this dump has extensive
page-level bit errors; damaged bytes are shown as '.'.
"""
import json
from pathlib import Path
import sys

BASE = Path(r"E:\nec research\extracted")
LEB = 253952


def printable(data):
    return "".join(chr(x) if x in (9, 10, 13) or 32 <= x < 127 else "." for x in data)


def read_inode(image, ino):
    meta = json.loads((BASE / "catalog" / f"{image}_metadata.json").read_text("utf-8"))
    raw = (BASE / "ubifs_raw" / f"{image}.ubifs").read_bytes()
    inode = meta["inodes"].get(str(ino))
    nodes = sorted(
        (n for n in meta["data_nodes"] if n["ino"] == ino),
        key=lambda n: n["khash"],
    )
    out = bytearray()
    for node in nodes:
        start = node["lnum"] * LEB + node["offs"] + 48
        blob = raw[start:start + node["nlen"] - 48]
        if node["ctype"] == 0:
            out += blob[:node["size"]]
        else:
            out += b"\x00" * node["size"]
    if inode:
        out = out[:inode["size"]]
    return inode, nodes, bytes(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    image = sys.argv[1]
    for text in sys.argv[2:]:
        ino = int(text)
        inode, nodes, data = read_inode(image, ino)
        print(f"=== {image} inode {ino} ===")
        print("inode:", inode)
        print("nodes:", [(n["khash"], n["size"], n["nlen"], n["ctype"], n["sqnum"], n["crc_ok"]) for n in nodes])
        print(printable(data))

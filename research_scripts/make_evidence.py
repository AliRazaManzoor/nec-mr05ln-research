"""Collect the key access-control files from both rootfs slots into evidence/."""
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parent.parent
BASE = Path(r"E:\nec research\extracted")
OUT = ROOT / "evidence"
OUT.mkdir(exist_ok=True)
LEB = 253952

metas = {
    "A": json.loads((BASE / "catalog" / "system_rootfs_metadata.json").read_text("utf-8")),
    "B": json.loads((BASE / "catalog" / "system2_rootfs_metadata.json").read_text("utf-8")),
}
raws = {
    "A": (BASE / "ubifs_raw" / "system_rootfs.ubifs").read_bytes(),
    "B": (BASE / "ubifs_raw" / "system2_rootfs.ubifs").read_bytes(),
}


def best_inode(ino):
    blocks = {}
    for label, meta in metas.items():
        for node in meta["data_nodes"]:
            if node["ino"] != ino:
                continue
            old = blocks.get(node["khash"])
            if old is None:
                blocks[node["khash"]] = (label, node)
            elif node["crc_ok"] and not old[1]["crc_ok"]:
                blocks[node["khash"]] = (label, node)
            elif node["crc_ok"] == old[1]["crc_ok"] and node["sqnum"] > old[1]["sqnum"]:
                blocks[node["khash"]] = (label, node)
    data = bytearray()
    for khash in sorted(blocks):
        label, node = blocks[khash]
        start = node["lnum"] * LEB + node["offs"] + 48
        data += raws[label][start:start + node["size"]]
    return bytes(data), {str(k): [v[0], v[1]["lnum"], v[1]["offs"], v[1]["crc_ok"]] for k, v in blocks.items()}


provenance = {}
for ino, filename in {
    5215: "dbgsys.cgi",
    5920: "etc_necat-startup.sh",
    6098: "etc_telnetd_enable",
    5787: "etc_init.d_adbd",
    5866: "etc_inittab",
    5952: "etc_shadow_non_password",
    6000: "etc_shadow_password",
    6362: "sbin_usb_composition.sh",
    6396: "sbin_usb_target.sh",
    6386: "sbin_usb_composition_052C.sh",
    6376: "sbin_usb_composition_901D.sh",
    6370: "sbin_usb_composition_9059.sh",
    5805: "etc_init.d_usb",
    5809: "etc_init.d_necat_early_start",
    5835: "etc_init.d_necat_start",
}.items():
    data, prov = best_inode(ino)
    (OUT / filename).write_bytes(data)
    provenance[filename] = {"ino": ino, "bytes": len(data), "blocks": prov}
(OUT / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
print("evidence files:", len(provenance))

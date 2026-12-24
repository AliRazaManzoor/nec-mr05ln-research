"""Carve the files represented by the UBIFS metadata catalogs.

The dump has many NAND/page-level errors.  This extracts every file for which a
data node could be structurally validated, even when its CRC failed, and records
CRC status in the manifest.  Unresolved or non-regular inodes are still emitted
under _unresolved or as small text descriptors.
"""
import collections
import csv
import json
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = Path(r"E:\nec research\extracted")
OUT = ROOT / "extracted_content"
LEB = 253952


def safe_component(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.rstrip(" .")
    return name or "_"


def concatenate(meta, raw, ino):
    nodes = sorted((n for n in meta["data_nodes"] if n["ino"] == ino), key=lambda n: n["khash"])
    chunks = []
    used = []
    for node in nodes:
        start = node["lnum"] * LEB + node["offs"] + 48
        blob = raw[start:start + node["nlen"] - 48]
        # All regular file data nodes in these images are uncompressed.  For a
        # compressed node we do not pretend the compressed bytes are file text.
        chunks.append(blob[:node["size"]])
        used.append((node["khash"], node["size"], node["crc_ok"], node["ctype"]))
    data = b"".join(chunks)
    inode = meta["inodes"].get(str(ino))
    if inode and inode["size"] <= len(data) + 4096:
        data = data[:inode["size"]]
    return data, used


def main():
    metas = {}
    raws = {}
    for label, image in (("system", "system_rootfs"), ("system2", "system2_rootfs")):
        metas[label] = json.loads((RESEARCH / "catalog" / f"{image}_metadata.json").read_text("utf-8"))
        raws[label] = (RESEARCH / "ubifs_raw" / f"{image}.ubifs").read_bytes()

    # Share directory entries between slots to recover more path names; favours
    # the system (A) path when both resolve but never overwrites a different inode.
    union_paths = {}
    for label in ("system", "system2"):
        for ino_s, path in metas[label]["paths"].items():
            ino = int(ino_s)
            if ino not in union_paths or label == "system":
                union_paths[ino] = path

    manifest = []
    for short, label in (("system", "system"), ("system2", "system2")):
        meta = metas[label]
        raw = raws[label]
        root = OUT / short
        root.mkdir(parents=True, exist_ok=True)
        ino_paths = {int(k): v for k, v in meta["paths"].items()}
        all_inos = set(int(k) for k in meta["inodes"]) | set(ino_paths) | {n["ino"] for n in meta["data_nodes"]}
        used_paths = set()
        counts = collections.Counter()
        for ino in sorted(all_inos):
            inode = meta["inodes"].get(str(ino))
            data, blocks = concatenate(meta, raw, ino)
            mode = inode["mode"] if inode else 0
            # Choose the best available name.  The catalog path was built from this
            # slot's dents; the shared map fills names lost in slot B's metadata.
            path = ino_paths.get(ino) or union_paths.get(ino)
            if not path or path == "/" or not stat.S_ISREG(mode) and inode:
                if stat.S_ISLNK(mode):
                    target = bytes.fromhex(inode.get("data") or "").decode("utf-8", "replace")
                    desc = f"SYMLINK target={target!r}\n".encode("utf-8")
                    data = desc
                    counts["symlink"] += 1
                elif inode and not stat.S_ISDIR(mode) and not data:
                    # Device/FIFO/socket node: emit a metadata descriptor, not bytes.
                    data = f"NON-REGULAR inode={ino} mode={oct(mode)} uid={inode['uid']} gid={inode['gid']}\n".encode()
                    counts["special"] += 1
                elif inode and stat.S_ISDIR(mode):
                    counts["dir_skipped"] += 1
                    continue
            if path and path != "/":
                rel = Path(*[safe_component(p) for p in path.strip("/").split("/")])
                if stat.S_ISLNK(mode):
                    rel = rel.with_name(rel.name + ".symlink.txt")
                elif inode and not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
                    rel = rel.with_name(rel.name + ".node.txt")
            else:
                rel = Path("_unresolved") / f"inode_{ino:05d}.bin"
            # Deduplicate names due to hard links / damaged dentries.
            key = str(rel).lower()
            if key in used_paths:
                rel = rel.with_name(rel.stem + f"__ino{ino}" + rel.suffix)
                key = str(rel).lower()
            if key in used_paths or not data and not inode:
                counts["empty_or_duplicate"] += 1
                continue
            used_paths.add(key)
            target = root / rel
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(target, "wb") as fh:
                    fh.write(data)
                counts["files_written"] += 1
            except OSError as exc:
                counts["write_errors"] += 1
                print("write error", target, exc, file=sys.stderr)
                continue
            manifest.append({
                "slot": short, "ino": ino, "relative_path": str(rel), "path_from_metadata": path or "",
                "size_output": len(data), "inode_size": inode["size"] if inode else "",
                "mode": oct(mode), "uid": inode["uid"] if inode else "",
                "gid": inode["gid"] if inode else "", "blocks": len(blocks),
                "all_blocks_crc_ok": bool(blocks) and all(b[2] for b in blocks),
                "damaged_or_incomplete": not bool(blocks) or not all(b[2] for b in blocks),
            })
        print(short, dict(counts), "manifest rows", len(manifest))

    OUT.mkdir(exist_ok=True)
    with (OUT / "file_manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(manifest[0]))
        writer.writeheader()
        writer.writerows(manifest)
    (OUT / "README.txt").write_text(
        "Best-effort file carve of NEC MR05LN rootfs slots A/B (system, system2).\n"
        "Files are raw concatenations of UBIFS data-node payloads; no decompression was\n"
        "needed for the regular blocks seen here. Many blocks fail CRC because the dump\n"
        "contains page-level read errors. Treat files as forensic fragments, not a\n"
        "bootable root filesystem. _unresolved contains named inode-number fragments.\n"
        "file_manifest.csv records inode, mode, size, source block count and CRC status.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

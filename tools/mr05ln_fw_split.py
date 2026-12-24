#!/usr/bin/env python3
"""Split and repack the decrypted NEC MR05LN 4.3.1 update container.

Usage:
    python mr05ln_fw_split.py split INPUT_DEC OUTPUT_DIR
    python mr05ln_fw_split.py repack SPLIT_DIR [OUTPUT_DEC] [--force]

The input is the decrypted payload (for example mr05ln_4_3_1.dec), not the
AES-encrypted .bin.  The outer USB ATERM format is:

  0x20-byte file header
  repeated:
    0x18-byte block header (big-endian; checksum field stored little-endian)
    data
    zero padding to a 4-byte boundary
  end block (flags=1, zero data)
  32-byte file-type trailer

Each EXPANSION data block contains a name-length byte, the NUL-terminated name,
marker 00 01 00 02, a 4-byte big-endian payload length, and the payload.
The manifest preserves every wrapper byte needed for an exact rebuild, while
the nested length / outer block length / checksum are recalculated on repack.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys


FILE_HEADER_LEN = 0x20
BLOCK_HEADER_LEN = 0x18
MANIFEST_FORMAT = "mr05ln-usbaterm-split-v1"
EXPANSION_PREFIX_LEN = 0x25


class FormatError(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def le16_sum(data: bytes) -> int:
    """Sum little-endian 16-bit words; an odd final byte contributes its value."""
    if len(data) % 2:
        data = data + b"\0"
    return sum(int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2))


def encode_flags(flags: int) -> int:
    """The low 16 bits store the one's complement of the real flag bits."""
    if not 0 <= flags <= 0xffff:
        raise FormatError(f"flags out of range: 0x{flags:x}")
    return ((flags << 16) | ((~flags) & 0xffff)) & 0xffffffff


def decode_flags(raw: int) -> int:
    flags = raw >> 16
    if (raw & 0xffff) != ((~flags) & 0xffff):
        raise FormatError(f"invalid flags/complement pair: 0x{raw:08x}")
    return flags


def block_checksum(flags_raw: int, total_len: int, header_len: int,
                   load_addr: int, entry_p: int, data: bytes) -> int:
    """Reproduce the USB ATERM block checksum with 32-bit accumulator wrap."""
    hdr = struct.pack(">IIIIII", flags_raw, total_len, header_len, 0,
                      load_addr, entry_p)
    total = (le16_sum(hdr[4:]) + le16_sum(data)) & 0xffffffff
    return 0xffff ^ (total % 0xffff)


def inspect_expansion(data: bytes):
    """Return (name, prefix_bytes, payload, marker) for an EXPANSION block."""
    if len(data) < EXPANSION_PREFIX_LEN:
        return None
    # Common fixed bytes observed in all EXPANSION records. Treat as opaque
    # except for the name and its following payload length.
    if data[4:8] != b"\x00\x00\x00\x09" or data[8:18] != b"EXPANSION\0":
        return None
    name_len = data[0x24]
    if name_len < 2 or EXPANSION_PREFIX_LEN + name_len + 8 > len(data):
        raise FormatError("invalid EXPANSION name length")
    name_field = data[0x25:0x25 + name_len]
    if not name_field.endswith(b"\0"):
        raise FormatError("EXPANSION name is not NUL-terminated")
    try:
        name = name_field[:-1].decode("ascii")
    except UnicodeDecodeError as exc:
        raise FormatError("EXPANSION name is not ASCII") from exc
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise FormatError(f"unsafe EXPANSION name: {name!r}")
    marker_off = 0x25 + name_len
    marker = data[marker_off:marker_off + 4]
    if marker != b"\x00\x01\x00\x02":
        raise FormatError(f"unexpected EXPANSION marker {marker.hex()} for {name}")
    length_off = marker_off + 4
    payload_len = int.from_bytes(data[length_off:length_off + 4], "big")
    payload_off = length_off + 4
    if payload_off + payload_len != len(data):
        raise FormatError(
            f"EXPANSION payload length mismatch for {name}: declared "
            f"{payload_len}, available {len(data) - payload_off}"
        )
    prefix = data[:marker_off + 4]
    return name, prefix, data[payload_off:], marker


def split_firmware(source: Path, outdir: Path) -> int:
    data = source.read_bytes()
    if len(data) < FILE_HEADER_LEN + BLOCK_HEADER_LEN:
        print("ERROR: input is too short for USB ATERM firmware", file=sys.stderr)
        return 2
    if data[:16] != b"USB ATERMWL3050\0" or data[16:FILE_HEADER_LEN] != b"\xff" * 16:
        print("ERROR: not a decrypted 'USB ATERMWL3050' image", file=sys.stderr)
        return 2
    if outdir.exists():
        print(f"ERROR: output directory already exists: {outdir}", file=sys.stderr)
        return 2
    outdir.mkdir(parents=True)

    blocks = []
    pos = FILE_HEADER_LEN
    index = 0
    ended = False
    while pos + BLOCK_HEADER_LEN <= len(data):
        h = data[pos:pos + BLOCK_HEADER_LEN]
        raw_flags, total_len, hdr_len, cksum_stored = struct.unpack_from(">IIII", h, 0)
        load_addr, entry_p = struct.unpack_from(">II", h, 16)
        flags = decode_flags(raw_flags)
        if hdr_len != BLOCK_HEADER_LEN:
            raise FormatError(f"block {index}: header length is {hdr_len}, expected 24")
        if total_len < hdr_len:
            raise FormatError(f"block {index}: total length {total_len} < header length")
        data_len = total_len - hdr_len
        start = pos + hdr_len
        end = start + data_len
        if end > len(data):
            raise FormatError(f"block {index}: data overruns file")
        block_data = data[start:end]
        stored_le = int.from_bytes(h[12:16], "little")
        calculated = block_checksum(raw_flags, total_len, hdr_len,
                                    load_addr, entry_p, block_data)
        if stored_le != calculated:
            raise FormatError(
                f"block {index}: checksum mismatch (stored 0x{stored_le:08x}, "
                f"calculated 0x{calculated:08x})"
            )
        pad_len = (-data_len) % 4
        pad = data[end:end + pad_len]
        if any(pad):
            raise FormatError(f"block {index}: nonzero alignment padding is unsupported")
        pos = end + pad_len

        entry = {
            "index": index,
            "flags": flags,
            "flags_raw": raw_flags,
            "loadaddr": load_addr,
            "entryp": entry_p,
            "data_len": data_len,
        }
        if data_len == 0:
            entry["kind"] = "empty"
            ended = True
        else:
            expansion = inspect_expansion(block_data)
            if expansion is not None:
                name, prefix, payload, marker = expansion
                filename = f"{index:04d}_{name}"
                (outdir / filename).write_bytes(payload)
                entry.update({
                    "kind": "expansion",
                    "inner_name": name,
                    "payload_file": filename,
                    "payload_len": len(payload),
                    "payload_sha256": sha256(payload),
                    "prefix_hex": prefix.hex(),
                })
            else:
                if index == 0:
                    filename = "0000_version.bin"
                elif index == 1:
                    filename = "0001_exec_zeroes.bin"
                else:
                    filename = f"{index:04d}_raw_flag_{flags:04x}.bin"
                (outdir / filename).write_bytes(block_data)
                entry.update({
                    "kind": "raw",
                    "data_file": filename,
                    "data_sha256": sha256(block_data),
                })
        blocks.append(entry)
        index += 1
        if ended:
            break

    if not ended:
        raise FormatError("end-of-image block was not found")
    trailer = data[pos:]
    if len(trailer) != 32:
        raise FormatError(f"expected 32-byte file-type trailer, found {len(trailer)} bytes")
    trailer_name = f"{index:04d}_file_type.bin"
    (outdir / trailer_name).write_bytes(trailer)

    manifest = {
        "format": MANIFEST_FORMAT,
        "source_name": source.name,
        "source_size": len(data),
        "source_sha256": sha256(data),
        "file_header_hex": data[:FILE_HEADER_LEN].hex(),
        "blocks": blocks,
        "trailer": {
            "file": trailer_name,
            "len": len(trailer),
            "sha256": sha256(trailer),
        },
    }
    (outdir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    print(f"Split: {source} ({len(data):,} bytes)")
    for entry in blocks:
        if entry["kind"] == "expansion":
            print(f"  {entry['index']:02d} EXPANSION {entry['inner_name']:<14} "
                  f"{entry['payload_len']:>10,} bytes -> {entry['payload_file']}")
        elif entry["kind"] == "raw":
            print(f"  {entry['index']:02d} raw flag=0x{entry['flags']:04x} "
                  f"{entry['data_len']:>10,} bytes -> {entry['data_file']}")
        else:
            print(f"  {entry['index']:02d} end block (empty data)")
    print(f"  trailer                                      {len(trailer):>10,} bytes -> {trailer_name}")
    print(f"Manifest: {outdir / 'manifest.json'}")
    print(f"Input SHA-256: {sha256(data)}")
    return 0


def repack_firmware(splitdir: Path, output: Path, force: bool = False) -> int:
    manifest_path = splitdir / "manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 2
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != MANIFEST_FORMAT:
        print("ERROR: unsupported split manifest format", file=sys.stderr)
        return 2
    if output.exists() and not force:
        print(f"ERROR: output already exists (use --force to overwrite): {output}", file=sys.stderr)
        return 2

    result = bytearray(bytes.fromhex(manifest["file_header_hex"]))
    if len(result) != FILE_HEADER_LEN:
        raise FormatError("manifest file header is not 32 bytes")

    changed_files = []
    for entry in manifest["blocks"]:
        kind = entry["kind"]
        flags = int(entry["flags"])
        flags_raw = encode_flags(flags)
        if entry.get("flags_raw") is not None and int(entry["flags_raw"]) != flags_raw:
            raise FormatError(f"manifest flags_raw mismatch on block {entry['index']}")
        load_addr = int(entry["loadaddr"])
        entry_p = int(entry["entryp"])
        data = None

        if kind == "empty":
            data = b""
            if int(entry["data_len"]) != 0:
                raise FormatError(f"empty block {entry['index']} has nonzero data_len")
        elif kind == "raw":
            filename = entry["data_file"]
            path = splitdir / filename
            data = path.read_bytes()
            if file_sha256(path) != entry["data_sha256"]:
                changed_files.append(filename)
        elif kind == "expansion":
            filename = entry["payload_file"]
            path = splitdir / filename
            payload = path.read_bytes()
            prefix = bytes.fromhex(entry["prefix_hex"])
            if len(prefix) != EXPANSION_PREFIX_LEN + len(entry["inner_name"]) + 1 + 4:
                raise FormatError(f"invalid EXPANSION prefix length for {filename}")
            # The prefix contains the opaque fixed bytes, name length, name,
            # and the 00 01 00 02 marker. Only the following size field changes.
            data = prefix + struct.pack(">I", len(payload)) + payload
            if file_sha256(path) != entry["payload_sha256"]:
                changed_files.append(filename)
        else:
            raise FormatError(f"unknown block kind {kind!r}")

        if len(data) != int(entry.get("data_len", entry.get("payload_len", 0))) and kind == "empty":
            raise FormatError(f"end block {entry['index']} changed size")
        # The actual new data length may differ from the original after edits.
        total_len = BLOCK_HEADER_LEN + len(data)
        checksum = block_checksum(flags_raw, total_len, BLOCK_HEADER_LEN,
                                  load_addr, entry_p, data)
        hdr = struct.pack(">IIIIII", flags_raw, total_len, BLOCK_HEADER_LEN, 0,
                          load_addr, entry_p)
        hdr = hdr[:12] + struct.pack("<I", checksum) + hdr[16:]
        result.extend(hdr)
        result.extend(data)
        result.extend(b"\0" * ((-len(data)) % 4))

    trailer_entry = manifest["trailer"]
    trailer_path = splitdir / trailer_entry["file"]
    trailer = trailer_path.read_bytes()
    if len(trailer) != int(trailer_entry["len"]):
        raise FormatError("trailer length changed from manifest")
    if file_sha256(trailer_path) != trailer_entry["sha256"]:
        changed_files.append(trailer_entry["file"])
    result.extend(trailer)

    outdata = bytes(result)
    output.write_bytes(outdata)
    out_hash = sha256(outdata)
    print(f"Repacked: {output} ({len(outdata):,} bytes)")
    print(f"Output SHA-256: {out_hash}")
    if changed_files:
        print("Modified component files:")
        for name in changed_files:
            print("  " + name)
        print("WARNING: fwinfo metadata and Signature were not regenerated.")
    if out_hash == manifest["source_sha256"]:
        print("Round-trip: byte-identical to original split source")
    else:
        print(f"Original SHA-256: {manifest['source_sha256']}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Split or repack the decrypted NEC MR05LN USB ATERM update container"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    ps = sub.add_parser("split", help="split a decrypted .dec/.bin into named payloads + manifest")
    ps.add_argument("input", type=Path)
    ps.add_argument("outdir", type=Path)
    pr = sub.add_parser("repack", help="rebuild a decrypted firmware from a split directory")
    pr.add_argument("splitdir", type=Path)
    pr.add_argument("output", type=Path, nargs="?")
    pr.add_argument("--force", action="store_true", help="overwrite an existing output file")
    args = parser.parse_args(argv)
    try:
        if args.command == "split":
            return split_firmware(args.input.resolve(), args.outdir.resolve())
        output = (args.output or Path(str(args.splitdir) + ".repacked.dec")).resolve()
        return repack_firmware(args.splitdir.resolve(), output, args.force)
    except (FormatError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Encrypt/decrypt NEC MR05LN .bin firmware packages.

Format verified against the official MR05LN firmware 4.3.1:

    16-byte plaintext header (big-endian)
      uint32 magic        = 0x20060828
      uint32 reserved     = 0
      uint32 plaintext length
      uint32 reserved     = 0

    ciphertext (AES-256-CBC, zero IV)
      key = b"<MR05LN_FW_KEY>" padded with NUL bytes to 32 bytes
      plaintext is zero-padded to the next AES block boundary

The length stored in the header is the un-padded plaintext length.  Decryption
therefore decrypts ceil(length / 16) blocks and keeps the first length bytes.

This handles only the outer AES layer.  The decrypted NEC update container
still contains compressed firmware components, and the router's VUP verifier
checks RSA/SHA-256 signatures and CRCs before accepting an official update.
Re-encrypting a modified payload does not recreate NEC's signature.

Requires: pip install pycryptodome
"""
from __future__ import annotations

import argparse
import os
import hashlib
import struct
import sys
from pathlib import Path

try:
    from Crypto.Cipher import AES
except ImportError as exc:
    raise SystemExit("PyCryptodome is required: python -m pip install pycryptodome") from exc


MAGIC = 0x20060828
HEADER = struct.Struct(">IIII")
_KEY_TEXT = os.environ.get("MR05LN_FW_KEY", "")
if not _KEY_TEXT:
    raise SystemExit("Set MR05LN_FW_KEY to the model firmware key before using this tool.")
if len(_KEY_TEXT) > 32:
    raise SystemExit("MR05LN_FW_KEY must be at most 32 ASCII bytes.")
KEY = _KEY_TEXT.encode("ascii").ljust(32, b"\0")
IV = b"\0" * 16


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decrypt_firmware(data: bytes, allow_nonzero_padding: bool = False):
    if len(data) < HEADER.size:
        raise ValueError("File is shorter than the 16-byte firmware header")
    magic, reserved1, length, reserved2 = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise ValueError(
            f"Not an MR05LN AES firmware header: magic is 0x{magic:08x}, "
            f"expected 0x{MAGIC:08x}"
        )
    if reserved1 != 0 or reserved2 != 0:
        print(
            f"WARNING: reserved header fields are nonzero: "
            f"0x{reserved1:08x}, 0x{reserved2:08x}",
            file=sys.stderr,
        )
    ciphertext = data[HEADER.size:]
    needed = ((length + 15) // 16) * 16
    if len(ciphertext) != needed:
        raise ValueError(
            f"Ciphertext length is {len(ciphertext)}, expected {needed} "
            f"(plaintext length {length}, rounded up to an AES block)"
        )
    padded = AES.new(KEY, AES.MODE_CBC, IV).decrypt(ciphertext)
    plaintext = padded[:length]
    padding = padded[length:]
    if any(padding) and not allow_nonzero_padding:
        raise ValueError(
            "Decrypted padding is not zero; wrong file, wrong key, or damaged data "
            "(use --allow-nonzero-padding only if you know the image is valid)"
        )
    return plaintext, {
        "magic": magic,
        "length": length,
        "ciphertext_length": len(ciphertext),
        "padding_length": len(padding),
    }


def encrypt_firmware(plaintext: bytes) -> bytes:
    if len(plaintext) > 0xFFFFFFFF:
        raise ValueError("Plaintext is too large for the 32-bit length field")
    padlen = (-len(plaintext)) % 16
    padded = plaintext + b"\0" * padlen
    ciphertext = AES.new(KEY, AES.MODE_CBC, IV).encrypt(padded)
    header = HEADER.pack(MAGIC, 0, len(plaintext), 0)
    return header + ciphertext


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Decrypt or encrypt an NEC MR05LN .bin firmware package"
    )
    parser.add_argument("mode", choices=["decrypt", "encrypt"])
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument(
        "--allow-nonzero-padding",
        action="store_true",
        help="decrypt writes plaintext even when the trailing AES padding is nonzero",
    )
    args = parser.parse_args(argv)
    src = args.input.resolve()
    dst = (
        args.output.resolve()
        if args.output
        else Path(str(src) + (".dec" if args.mode == "decrypt" else ".bin"))
    )
    if src == dst:
        print("ERROR: input and output must be different files", file=sys.stderr)
        return 2
    data = src.read_bytes()
    try:
        if args.mode == "decrypt":
            result, info = decrypt_firmware(data, args.allow_nonzero_padding)
            print(f"decrypted: {src.name} -> {dst}")
            print(
                f"magic=0x{info['magic']:08x} plaintext_len={info['length']} "
                f"ciphertext_len={info['ciphertext_length']} "
                f"zero_padding_len={info['padding_length']}"
            )
            print("preview:", repr(result[:64]))
        else:
            result = encrypt_firmware(data)
            print(f"encrypted: {src.name} -> {dst}")
            print(f"plaintext_len={len(data)} encrypted_len={len(result)}")
            print("header:", result[:16].hex(" "))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    dst.write_bytes(result)
    print(f"output_sha256: {sha256(result)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

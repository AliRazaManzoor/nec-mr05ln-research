# MR05LN firmware encryption / decryption

## Summary

The official MR05LN firmware ZIP is not encrypted.  The inner `.bin` is:

```text
16-byte plaintext header
followed by AES-256-CBC ciphertext
```

The AES key is embedded in `/usr/lib/libvup.so.0`:

```text
ASCII key string: <MR05LN_FW_KEY>
AES key (32 bytes): that 14-character string followed by 18 NUL bytes
IV (16 bytes): all zero
```

This was confirmed by decrypting the official MR05LN firmware 4.3.1 and by
re-encrypting the result to a byte-identical copy of the original `.bin`.

## Firmware blob header

The first 16 bytes are big-endian fields:

```c
uint32_t magic      = 0x20060828
uint32_t reserved   = 0
uint32_t length     = plaintext byte length
uint32_t reserved   = 0
```

Official 4.3.1 example:

```text
20 06 08 28  00 00 00 00  04 08 7f 14  00 00 00 00
magic        reserved     length        reserved
length = 0x04087f14 = 67,665,684 bytes
```

The plaintext is zero-padded to a multiple of 16 bytes.  The header's length is
the un-padded plaintext length.  In this image the zero padding is 12
bytes, so the ciphertext is 67,665,696 bytes.

## Decrypt

1. Read the 16-byte header and check `magic == 0x20060828`.
2. Read `length` as big-endian uint32 at offset 8.
3. Decrypt all bytes after the header with AES-256-CBC, using the padded key
   above and an all-zero IV.
4. Keep the first `length` plaintext bytes (discard zero padding).

Python using PyCryptodome:

```python
from Crypto.Cipher import AES
import struct

blob = open("mr05ln_4_3_1.bin", "rb").read()
magic, _, length, _ = struct.unpack_from(">IIII", blob, 0)
assert magic == 0x20060828

key = b"<MR05LN_FW_KEY>".ljust(32, b"\0")
padded_plain = AES.new(key, AES.MODE_CBC, b"\0" * 16).decrypt(blob[16:])
plain = padded_plain[:length]
open("mr05ln_4_3_1.dec", "wb").write(plain)
```

## Encrypt

1. Zero-pad plaintext to a multiple of 16 bytes.
2. AES-256-CBC encrypt with the same key and zero IV.
3. Prepend the 16-byte big-endian header using the un-padded plaintext
   length.

```python
from Crypto.Cipher import AES
import struct

plain = open("mr05ln_4_3_1.dec", "rb").read()
key = b"<MR05LN_FW_KEY>".ljust(32, b"\0")
padded = plain + b"\0" * ((-len(plain)) % 16)
cipher = AES.new(key, AES.MODE_CBC, b"\0" * 16).encrypt(padded)
header = struct.pack(">IIII", 0x20060828, 0, len(plain), 0)
open("mr05ln_4_3_1.rebuilt.bin", "wb").write(header + cipher)
```

## Working utility

`mr05ln_fw_crypt.py` implements both directions with header, length, and
padding validation:

```powershell
python -m pip install pycryptodome

# Official ZIP extracted to analysis\mr05ln_4_3_1.bin
python mr05ln_fw_crypt.py decrypt analysis\mr05ln_4_3_1.bin analysis\mr05ln_4_3_1.dec
python mr05ln_fw_crypt.py encrypt analysis\mr05ln_4_3_1.dec analysis\mr05ln_4_3_1.rebuilt.bin
```

The utility refuses a wrong magic, ciphertext whose length does not equal
`ceil(plaintext_length / 16) * 16`, and (by default) nonzero decrypted padding.

## Verification against the official firmware

Downloaded source: [NEC official MR05LN software page](https://aterm.jp/support/verup/mr05ln/fw.html)
(the linked file was `mr05ln_4_3_1.zip`).

```text
Official ZIP SHA-256:
  62309c8ed2410a935d16c4abfe6f9bfdcaa0ff1e8e39d48c1731d816181571ef

Official inner mr05ln_4_3_1.bin:
  size 67,665,712
  header: 20 06 08 28 00 00 00 00 04 08 7f 14 00 00 00 00
  SHA-256 5f3bc00ad23b0173b1db941572a0cb4f27b4b17de54461fe17346743b9922413

After decrypt (67,665,684 bytes):
  SHA-256 7231171dd844d4817f601cc14790146f9f5df83cddd661403d4fb60b30a2017a
  starts: "USB ATERMWL3050", "VERSION: 4.3.1", "OEM1 VERSION: 4.3.1"
  component names include boot, system, aboot, modem, sbl, rpm, tznoxpu
  LZMA component filenames include boot.lzma, system.lzma, modem.lzma,
  sbl.lzma, tz.lzma, rpm.lzma, aboot.lzma, tznoxpu.lzma

After re-encrypt:
  byte-for-byte identical to the original inner .bin
  SHA-256 5f3bc00ad23b0173b1db941572a0cb4f27b4b17de54461fe17346743b9922413
```

The extracted decrypted evidence file is `analysis/mr05ln_4_3_1.dec`.

## How this was identified in the firmware

The live full `/usr/lib/libvup.so.0` was retrieved for analysis.  It exports:

```text
create_crypt_desc, parse_crypt, set_crypt_callback
AES_set_decrypt_key, AES_set_encrypt_key, AES_cbc_encrypt,
AES_decrypt, AES_encrypt
```

Disassembly shows:

- `create_crypt_desc` allocates a zeroed `0x164`-byte descriptor, copies the
  supplied string into the key area with `strlcpy`, and zeroes the AES key
  schedule area.
- `parse_crypt` collects the first 16 bytes, byte-reverses the first word and
  compares it against `0x20060828`; it reads the length field from the third
  big-endian word, zeroes the IV and key schedule, and calls
  `AES_set_decrypt_key(..., bits=0x100, ...)`, i.e. AES-256.
- Each following 16-byte block is passed to `AES_cbc_encrypt` with `enc=0`
  (decrypt), zero IV initially, then each plaintext byte is delivered to a
  callback.
- The 14-byte key string `<MR05LN_FW_KEY>` is stored directly in the library and
  is tested here by successfully decrypting the real 4.3.1 payload.

The older OpenWrt
[`nec-enc`](https://raw.githubusercontent.com/openwrt/firmware-utils/master/src/nec-enc.c)
utility is a different, simple repeating XOR encoding for certain other
models.  It is not the outer protection used by the MR05LN official blob.

## Important limit: signature and CRC

This AES layer is reversible obfuscation with an embedded key; it is not a
signature.  After parsing, `libvup` also verifies CRC fields and an RSA/SHA-256
signature using `/etc/openssl/certs/vup_pubkey.pem`:

```text
openssl dgst -sha256 -verify <vup_pubkey.pem> -signature <signature> <file>
```

The private signing key is not in the firmware.  Therefore a modified
plaintext can be encrypted again with the routine above, but that alone does
not make the official WebUI updater accept it.  The script's exact round-trip
result only proves the outer symmetric layer, not update authorization.

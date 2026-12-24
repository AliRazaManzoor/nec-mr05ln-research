# MR05LN decrypted firmware - split and repack

## Files and locations

The splitter/repacker is `mr05ln_fw_split.py`.  A ready-to-edit split of the
official decrypted 4.3.1 firmware is in the `split` folder beside the encrypted
and decrypted firmware copies.

## Commands

From a folder containing the decrypt utility, the split utility, and the
decrypted image:

```powershell
# Decrypt the official .bin first (already done for 4.3.1)
python mr05ln_fw_crypt.py decrypt mr05ln_4_3_1.bin mr05ln_4_3_1.dec

# Split into named payloads + manifest
python mr05ln_fw_split.py split mr05ln_4_3_1.dec split

# Repack from the split folder
python mr05ln_fw_split.py repack split mr05ln_4_3_1.repacked.dec

# Encrypt the repacked decrypted container
python mr05ln_fw_crypt.py encrypt mr05ln_4_3_1.repacked.dec mr05ln_4_3_1.repacked.bin
```

The `split` output directory must not exist; the script will not overwrite an
existing split.  Repack writes a new output file by default and refuses to
overwrite an existing output unless `--force` is supplied.  Keep `manifest.json`
with the other split files.

## Split contents for official 4.3.1

The split folder produced from the official image contains:

```text
manifest.json
0000_version.bin       286 bytes     plaintext version/copyright block
0001_exec_zeroes.bin  4,096 bytes    zero-filled EXEC data block
0002_fwinfo             832 bytes    decoded fwinfo payload (HEAV metadata)
0003_boot.lzma        4,616,065      compressed boot component
0004_system.lzma     29,843,592      compressed system component
0005_modem.lzma      32,437,988      compressed modem component
0006_sbl.lzma           118,430      compressed sbl component
0007_tz.lzma            168,288      compressed tz component
0008_rpm.lzma            78,448      compressed rpm component
0009_aboot.lzma         229,932      compressed aboot component
0010_tznoxpu.lzma       166,661      compressed tznoxpu component
0011_Signature              128     RSA signature payload
0013_file_type.bin           32     file-type trailer
```

Block index 12 is the empty end-of-image block; it has no payload file and is
represented in `manifest.json`.

Every `.lzma` file is a standard LZMA-ALONE stream.  They can be decompressed
with Python's `lzma.decompress(payload, format=lzma.FORMAT_ALONE)`.  The
validated uncompressed sizes are:

```text
boot     6,092,800   (starts with ANDROID! boot-image magic)
system 104,071,168   (UBI image; starts with UBI#)
modem   43,515,904   (UBI image; starts with UBI#)
sbl        226,196
tz         467,584   (ELF)
rpm        161,480   (ELF)
aboot    1,026,864   (ELF)
tznoxpu    463,488   (ELF)
```

These size fields are also stored in the `fwinfo` records and were checked
against `lzma.decompress` output.

## Container layout

The decrypted image uses the NEC USB ATERM format.  OpenWrt's
[`nec-usbatermfw`](https://raw.githubusercontent.com/openwrt/firmware-utils/master/src/nec-usbatermfw.c)
source documents the outer block format.

Outer file:

```text
0x20 bytes: "USB ATERMWL3050\0" + sixteen 0xff bytes
repeated:
  0x18-byte block header
  payload data
  zero padding to 4-byte alignment
end block with empty data
0x20-byte file-type trailer ("Binary LTE007 File END \r\n", ff-padded)
```

Each block header is 24 bytes:

```text
be32 flags_raw     upper 16 bits = real flags; lower 16 = one's complement
be32 total_len     header length + data length
be32 hdr_len       0x18
le32 checksum
be32 load_addr
be32 entryp
```

The checksum is the one's-complement of the 32-bit wrapped sum of:
all little-endian 16-bit words of the header from `total_len` onward (with the
checksum field zero), plus all little-endian 16-bit words of the data (padding
excluded).  This reproduces every original block checksum.

There are four top-level block kinds in this image:

```text
flags 0x0000  plaintext version/copyright data (block 0)
flags 0x0002  EXEC block (block 1; 4096 zero bytes in this image)
flags 0x01ff  EXPANSION block (blocks 2..11)
flags 0x0001  end block (block 12, zero data)
```

The EXPANSION payload wrapper was decoded from the image itself:

```text
fixed 36-byte prefix (common across all EXPANSION blocks)
u8 name_length       includes the terminating NUL
name + NUL
00 01 00 02          entry marker
be32 payload_length
payload
```

The manifest keeps the exact original 36-byte prefix and marker bytes as hex,
the original block flags/load address/entry point, extracted payload hashes,
and original source SHA-256.  On repack the script recalculates:

- each EXPANSION `payload_length`;
- each outer block's `total_len`;
- each outer block checksum;
- zero alignment padding.

## Verification performed

Official decrypted 4.3.1 input:

```text
size   67,665,684 bytes
SHA-256 7231171dd844d4817f601cc14790146f9f5df83cddd661403d4fb60b30a2017a
```

Round trip:

```text
split -> repack output: 67,665,684 bytes
SHA-256 7231171dd844d4817f601cc14790146f9f5df83cddd661403d4fb60b30a2017a
Offline comparison: byte-for-byte identical
```

Structural resize test (on temporary copies only):

```text
Appended 9 bytes to 0000_version.bin
Appended 4 bytes to 0011_Signature
repack output: 67,665,696 bytes, SHA-256 7bf6ee38ef8d7f1a536f1a649832983a5aebc554aacf015be9bfd2bcfe6fefbd
Re-split of that output parsed successfully:
  0000_version.bin = 296 bytes (marker intact)
  0011_Signature   = 132 bytes (original + ABCD)
```

The manifest lists files whose hashes differ from the original; the script then
prints a warning that metadata/signature were not regenerated.

## Important limitations for modified components

This script is a lossless container splitter/repacker.  It recalculates outer
USB ATERM lengths/checksums and the inner EXPANSION payload size.  It does not
regenerate:

- the `fwinfo` records (including component uncompressed sizes and metadata
  values) when a component changes;
- the 128-byte RSA/SHA-256 `Signature`.

The router's update verifier checks CRC and a signature made with NEC's
private key.  The decrypted container has an official signature but editing a
component invalidates it; re-encrypting with `mr05ln_fw_crypt.py` does not
restore a valid signature.  The official updater is therefore expected to
reject a modified repacked/encrypted image unless it is properly signed or the
device's verification is intentionally changed.

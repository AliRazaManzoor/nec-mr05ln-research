# NEC Aterm MR05LN notes

Notes and tools from work on an NEC Aterm MR05LN mobile router. The unit
reported product `MDM9640` in FastBoot and had firmware 4.3.1 installed.

The material covers the firmware package format, FastBoot access handling,
the `mtd9` factory records, the WebUI repair implementation, and a boot hook
for roaming, CA, and update settings.

## Files

| File | Subject |
|---|---|
| `MR05LN_FW_ENCRYPTION.md` | Outer AES-256-CBC wrapper, header layout, signing |
| `MR05LN_FW_SPLIT_REPACK.md` | Splitting the decrypted package and repack tests |
| `MR05LN_FASTBOOT_ANALYSIS.md` | FastBoot commands, access modes, download limit |
| `MR05LN_ACCESS_REPORT.md` | Engineering WebUI and debug flags |
| `MR05LN_AT_SHELL.md` | AT and DIAG command notes |
| `MR05LN_FACTORY_IMEI.md` | Factory record layout before the write |
| `MR05LN_FACTORY_IMEI_WRITE_REPORT.md` | Factory record write and verification |
| `MR05LN_IMEI_REPAIR_REPORT.md` | NV repair and final checks |
| `MR05LN_IMEI_SCRIPT_TEST_REPORT.md` | Test runs for the repair script |
| `MR05LN_IMEI_SCRIPT_README.md`, `MR05LN_IMEI_COMMANDS.md` | Script usage and command reference |
| `MR05LN_LIVE_CHECK.md` | Baseline reads from the running unit |
| `tools/` | Firmware crypto and split tools, repair helper, Windows launcher |
| `webui_imei/` | WebUI CGI, setuid worker, boot worker, menu injection, tests |
| `rootfs_tweaks/roam_ca_update.sh` | Boot-time roaming, CA, and update settings |
| `research_scripts/` | Extraction and inspection helpers used during analysis |
| `artifacts/` | Metadata for the generated FlashBoot package |

## Notes

The official firmware `.bin` has a 16-byte big-endian header starting with
`0x20060828`, followed by AES-256-CBC ciphertext with a zero IV. The key is
embedded in the vendor update library. Decrypting this layer does not affect
the official signature check. The decrypted package has eight LZMA-compressed
firmware payloads and some metadata blocks.

Partition writes require the vendor FastBoot service mode. The access mode is
set with a `getvar "key ..."` request and is lost on reset. In the test session,
`max-download-size` was 128 MiB. The raw `system` image is below that limit.

`/dev/mtd9` holds two `heav` factory records. One unit had its records moved to
the alternate 256 KiB slots and the IMEI field was overwritten. The record was
restored from a validated backup of the same unit. The WebUI worker checks all
four slots, requires two valid records, and verifies its writes by reading the
factory partition and modem NV back.

The roaming/CA/update hook creates `/config/rt_config` from the stock default
when the normal boot extraction did not produce it, edits that file, writes the
two modem NV items, runs `uqdiagcmd ca-control enable`, and leaves the rest of
the boot sequence unchanged. The public UI only contains an LTE bitmap; it has
no 4G+ asset.

## Omitted values

Device identifiers and vendor key material are replaced in these copies:

```text
<MR05LN_FW_KEY>             firmware AES key
<FASTBOOT_MODE1_TOKEN>      FastBoot access token for ordinary flashing
<FASTBOOT_MODE2_TOKEN>      FastBoot service token
<FASTBOOT_MODE3_TOKEN>      FastBoot service token
<MR05LN_ENGINEERING_TOKEN>  engineering WebUI token
<REDACTED_ID>               IMEI-derived number
<REDACTED_MAC>              device MAC address
<TARGET_IMEI>               example IMEI in script usage
```

`tools/mr05ln_fw_crypt.py` reads the omitted key from `MR05LN_FW_KEY`:

```powershell
$env:MR05LN_FW_KEY = "<local key>"
python tools\mr05ln_fw_crypt.py decrypt firmware.bin firmware.dec
```

## Not included

No firmware images, raw flash dumps, EFS or factory backups, runtime logs,
screenshots, configuration backups, or account data are in this repository.
The `.gitignore` covers the working directories and common binary formats from
the original analysis folder.

Some helper scripts in `research_scripts/` still use paths from the analysis
machine. They are kept as records of the investigation rather than as packaged
tools.

Use on hardware you own or are authorised to repair. IMEI changes are limited
by local law to the identifier assigned to that unit. Bootloader and factory
partition writes can leave the router unbootable.

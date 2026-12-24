# Writing the MR05LN factory/NAND IMEI record

> Completed: The factory/NAND IMEI was subsequently written successfully to
> both `mtd9` copies. See
> [MR05LN_FACTORY_IMEI_WRITE_REPORT.md](MR05LN_FACTORY_IMEI_WRITE_REPORT.md)
> for the executed commands, backup hash, and final verification. The sections
> below remain as the pre-write analysis and method description; "No factory
> partition write was performed" applied only to that earlier investigation.

## Current live state

```text
NV IMEI:
  /usr/sbin/uqdiagcmd imeiread c    -> <REDACTED_ID>

Factory/NAND IMEI:
  /usr/sbin/pfmgshow imei           -> <REDACTED_ID>

Factory MTD:
  mtd9, name=factory, size=0x100000, erasesize=0x40000, type=nand, flags=0x400
```

So NV already holds the restored identity, but the factory/NAND copy is still
the previous IMEI.  That is why `uqdiagcmd imeiflush wait` would put the old
IMEI back.

## What the binaries can do

`uqdiagcmd` has no factory-write command.  Its IMEI write path is the modem
NV path.  `libpfmg.so.0` exports only `pfmg_read_imei`; `pfmg_dev.ko` imports
only `mtd_read` and `mtd_block_isbad`, not `mtd_write`.  The kernel module reads
the factory MTD directly:

- `get_mtd_device_nm("factory")`
- scans erase blocks from the start for the first non-0xFF block
- copies the first `0x4144` bytes of that block
- returns the IMEI field at offset `0x124`

The module's disassembly and strings are in `analysis/pfmg_live_binary_analysis.txt`.

## Factory record format on this unit

Live reads of `/dev/mtd9` show two copies:

```text
record 1: MTD offset 0x000000, IMEI field at 0x000124
record 2: MTD offset 0x080000, IMEI field at 0x080124
```

Both records start with ASCII magic `heav`; both IMEI fields contain the same
15-character ASCII value followed by a NUL.  The value currently found there
is `<REDACTED_ID>`.

For the restored original IMEI, the factory field must contain the same vendor
15-character form that `uqdiagcmd imeiwrite` accepts:

```text
<REDACTED_ID>        (14-digit body + required trailing zero)
```

not the display form ending in the Luhn digit.  This is the same convention as
the previous factory value.  `uqdiagcmd imeiread c` then computes the real
check digit and displays `<REDACTED_ID>`.

## Method 1 - bootloader boot-console IMEI writer

`aboot` contains the factory-write path.  Its strings include:

```text
IMEI read/write
IMEI read
IMEI write
write IMEI
# ex) IMEI <REDACTED_ID>
write complete : IMEI = %s
```

This is a boot-console command (`welcome to boot console`, `boot>`), not a
command in the running Linux telnet shell.  The boot console is on the boot
UART; it is not exposed by `fastboot` or by the normal Linux shell in the dump.

The example indicates the form:

```text
IMEI <REDACTED_ID>
```

but query the console's own help first (`help IMEI`, then the read subcommand)
before writing.  Entering the boot console and the exact subcommand syntax
need to be confirmed on the UART; I did not attempt a bootloader write.

## Method 2 - offline/raw patch of the factory partition

This is the low-level alternative and is not recommended as a first move,
because the same `factory` MTD contains other per-device data, the device uses
raw NAND with 256 KiB erase blocks, and the stock Linux rootfs has no
`flash_erase` or `nandwrite` utility.  A plain `dd` write to `/dev/mtd9` is not
a safe NAND update.

If you use a flash tool that handles NAND erase/ECC/bad blocks:

1. Back up the entire 1 MiB factory partition first.
2. Patch both copies:
   - `0x000124`: `<REDACTED_ID>` + NUL
   - `0x080124`: `<REDACTED_ID>` + NUL
3. Erase/program the two affected PEBs through the bootloader/EDL/NAND-aware
   tool, preserving all other factory bytes and bad-block handling.
4. Verify:

```sh
/usr/sbin/pfmgshow imei              # <REDACTED_ID> (raw factory value)
/usr/sbin/uqdiagcmd imeiflush wait   # should report already written
/usr/sbin/uqdiagcmd imeiread c       # <REDACTED_ID>
```

Only after this would `imeiflush` be safe to leave the new NV value in place.

## Live evidence

- `analysis/factory_imei_live.txt` - `pfmgshow imei` vs `uqdiagcmd imeiread c`
- `analysis/factory_mtd_live.txt` - MTD mapping, flags, tool availability
- `analysis/factory_live_head.bin` - first factory record copy, live
- `analysis/factory_live_copy2_head.bin` - second factory record copy, live
- `analysis/pfmg_live_binary_analysis.txt` - symbol/string analysis of
  `libpfmg.so.0`, `pfmgshow`, and `pfmg_dev.ko`
- `analysis/imei_factory_interface_hints.txt` - aboot boot-console and factory
  reader strings

No factory partition write was performed during this investigation.

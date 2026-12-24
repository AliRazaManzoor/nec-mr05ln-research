# MR05LN factory-record IMEI write - completed

## Final state (verified after a second reboot)

```text
uptime: 54.90 seconds

Factory/NAND IMEI:  /usr/sbin/pfmgshow imei       -> <REDACTED_ID>
NV IMEI:            /usr/sbin/uqdiagcmd imeiread c -> <REDACTED_ID>
Flush state:        /usr/sbin/uqdiagcmd imeiflush wait
                    -> IMEI has already been writen(<REDACTED_ID>).
Modem AT readback:  AT+CGSN / ATI IMEI             -> <REDACTED_ID>
Factory MTD hash:   /dev/mtd9 sha256
                    -> 34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
```

The raw factory field is 15 ASCII characters.  This vendor format is the
14-digit IMEI body plus a trailing zero (`<REDACTED_ID>`); `uqdiagcmd imeiread
c` computes the real Luhn check digit and displays the full IMEI
`<REDACTED_ID>`.  The same convention was present before the repair:
factory `<REDACTED_ID>` displayed as `<REDACTED_ID>` in the vendor CLI.

## What was changed

Only the two factory-record copies in the `factory` mtd9 partition were
changed:

```text
copy 1: MTD byte offset 0x000124   (inside erase block 0, offset 0x000000)
copy 2: MTD byte offset 0x080124   (inside erase block 2, offset 0x080000)

old bytes at each offset: <REDACTED_ID>\0
new bytes at each offset: <REDACTED_ID>\0
```

Erase blocks 1 and 3 were not touched.  The mtd9 part is 1 MiB, erase block
size 0x40000, raw NAND, flags `0x400`.

## Backup before writing

The full live 1 MiB `/dev/mtd9` was read over telnet and saved as:

```text
analysis/factory_full_backup_live.bin
SHA-256 7c0f7632dc3927db1bd99946acc4e142af7a411dd8da25ad51dd1b557bc7220e
MD5     cdb999d761dc350e8e69770837b5513e
```

The backup SHA-256 was checked against the live `/dev/mtd9` immediately before
writing and matched exactly.  The backup contains the previous factory IMEI
`<REDACTED_ID>` in both copies.

The intended patched full image is saved as
`analysis/factory_patched_expected.bin`:

```text
SHA-256 34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
```

The live `/dev/mtd9` after both writes matched this hash exactly.

## Commands executed on the router

The stock rootfs has no `nandwrite` or `flash_erase`.  The kernel's
`/dev/mtdblock9` block wrapper was used; its erase/write path was confirmed by
checking the raw `/dev/mtd9` hash after each erase-block write.

Prepare the two patched erase blocks in RAM:

```sh
rm -f /tmp/factory_b0.bin /tmp/factory_b2.bin
dd if=/dev/mtd9 of=/tmp/factory_b0.bin bs=4096 count=64 2>/dev/null
dd if=/dev/mtd9 of=/tmp/factory_b2.bin bs=4096 skip=128 count=64 2>/dev/null

printf '<REDACTED_ID>\000' |
    dd of=/tmp/factory_b0.bin bs=1 seek=292 conv=notrunc 2>/dev/null
printf '<REDACTED_ID>\000' |
    dd of=/tmp/factory_b2.bin bs=1 seek=292 conv=notrunc 2>/dev/null
```

Both prepared 256 KiB blocks had the same expected SHA-256:

```text
89a77fd3ef392a05f8cf28f977a43182353d06b14705525e5ae1dfdee34c0071
```

Write copy 1, flush, verify:

```sh
dd if=/tmp/factory_b0.bin of=/dev/mtdblock9 bs=4096 count=64 conv=fsync
sync
sha256sum /dev/mtd9
# 790e017651ae8909a477a04dd03d670f4e997ccaffb843a007ad795e03d34e82
```

Write copy 2, flush, verify:

```sh
dd if=/tmp/factory_b2.bin of=/dev/mtdblock9 bs=4096 seek=128 count=64 conv=notrunc,fsync
sync
sha256sum /dev/mtd9
# 34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
```

The raw device was then checked at both fields with `hexdump -C`; both read
`<REDACTED_ID>.` (where `.` is the NUL terminator).

`pfmgshow imei` still returned the old value immediately after the write
because the kernel factory-reader cache was populated at boot.  After reboot
it returned the new value.

## Synchronizing NV from the corrected factory record

After the first reboot, factory readback was `<REDACTED_ID>`, while NV still
held the old value.  Running the restore command for the first time now had the
correct source:

```sh
/usr/sbin/uqdiagcmd imeiflush wait
# IMEI write success.(088a<REDACTED_ID>)

/usr/sbin/uqdiagcmd imeiread c
# IMEI = <REDACTED_ID>

/usr/sbin/uqdiagcmd imeiflush wait
# IMEI has already been writen(<REDACTED_ID>).
```

The router was rebooted a second time.  Final verification at uptime 54.90 s:

```text
/usr/sbin/pfmgshow imei              -> <REDACTED_ID>
/usr/sbin/uqdiagcmd imeiread c       -> IMEI = <REDACTED_ID>
/usr/sbin/uqdiagcmd imeiflush wait   -> IMEI has already been writen(...)
AT+CGSN on /dev/smd8                 -> <REDACTED_ID>
ATI IMEI on /dev/smd8                -> <REDACTED_ID>
sha256sum /dev/mtd9                  -> 34dca69a...f30f903
```

`imeiflush wait` is now safe to leave alone: factory and NV agree, so it
reports the IMEI as already written and does not change NV.

## Live evidence

- `analysis/factory_imei_live.txt` - initial factory vs NV mismatch
- `analysis/factory_full_backup_live.bin` - full 1 MiB pre-write backup
- `analysis/factory_patched_expected.bin` - expected full patched image
- `analysis/factory_patch_precheck_live.txt` - prepared-block hashes
- `analysis/factory_write_copy1_live.txt` - first block write and raw hash
- `analysis/factory_write_copy2_live.txt` - second block write and raw hash
- `analysis/factory_after_reboot_live.txt` - factory value after first reboot
- `analysis/factory_sync_nv_live.txt` - flush/readback after corrected factory
- `analysis/factory_final_after_reboot_live.txt` - final post-reboot readbacks

Rollback, only if ever required, is to write the first and second 256 KiB
blocks from `factory_full_backup_live.bin` back through `/dev/mtdblock9`, then
reboot and restore NV from the backup factory value.

# MR05LN IMEI commands - corrected reference

The vendor CLI is `/usr/sbin/uqdiagcmd`.

```text
uqdiagcmd imeiwrite IMEI   IMEI write
uqdiagcmd imeiread [c][p]  IMEI read
uqdiagcmd imeiflush [wait] flush/restore IMEI from NAND to NV items
```

## Write format

`imeiwrite` requires a 15-character argument ending in literal `0`: give the
first 14 IMEI digits followed by `0`.  `imeiread c` computes and shows the
Luhn check digit.  Passing the full 15-digit display IMEI with a non-zero check
digit is rejected with `15th digit must be 0.`

For the restored original IMEI `<REDACTED_ID>`:

```sh
/usr/sbin/uqdiagcmd imeiwrite <REDACTED_ID>
/usr/sbin/uqdiagcmd imeiread c        # IMEI = <REDACTED_ID>
```

## `imeiflush` behavior and final state

`imeiflush wait` copies the factory/NAND IMEI into NV when they differ.  Before
the factory record was fixed, it reverted NV to the old IMEI.  The factory
records on `mtd9` have now been rewritten, so the final verified state is:

```text
pfmgshow imei            -> <REDACTED_ID>   (raw factory value, + trailing 0)
uqdiagcmd imeiread c     -> <REDACTED_ID>   (Luhn-valid display)
uqdiagcmd imeiflush wait -> IMEI has already been writen(...)
```

It is now safe: factory and NV agree, and a post-reboot check confirmed NV
remained `<REDACTED_ID>`.

See [MR05LN_FACTORY_IMEI_WRITE_REPORT.md](MR05LN_FACTORY_IMEI_WRITE_REPORT.md)
for the complete executed factory-write sequence, backup hash, and live logs.

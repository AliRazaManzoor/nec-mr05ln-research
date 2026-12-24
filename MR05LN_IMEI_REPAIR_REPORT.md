# MR05LN IMEI restoration report

> Update: This report records the first-stage NV repair. The factory/NAND
> IMEI was later rewritten successfully at both `mtd9` copies; after a reboot,
> `imeiflush wait` was used to synchronize NV from the corrected factory value.
> `pfmgshow imei` now returns `<REDACTED_ID>`, `uqdiagcmd imeiread c` returns
> `<REDACTED_ID>`, and `imeiflush wait` reports the IMEI as already written.
> See [MR05LN_FACTORY_IMEI_WRITE_REPORT.md](MR05LN_FACTORY_IMEI_WRITE_REPORT.md)
> for the completed factory write. The earlier "do not run imeflush" warning
> applies only to the stage before the factory record was corrected.

## Outcome

The IMEI you identified as the device's original IMEI was validated and written
back:

```text
Original IMEI supplied:  <REDACTED_ID>
Length:                  15 digits
Luhn check digit:        8 (valid)

Before repair (uqdiagcmd imeiread c):  <REDACTED_ID>
Before repair (modem AT+CGSN):         <REDACTED_ID>

After reboot (uqdiagcmd imeiread c):   <REDACTED_ID>
After reboot (modem AT+CGSN / ATI):    <REDACTED_ID>
```

The router was rebooted and came back up.  A post-reboot check showed uptime
`52.23` seconds and the vendor CLI returned the intended full IMEI
`<REDACTED_ID>`.  A second check at uptime `97.66` seconds gave the same
result (`<REDACTED_ID>` from the vendor CLI; `<REDACTED_ID>` from
`AT+CGSN`).

## Important detail about the last digit

`uqdiagcmd imeiwrite` requires a 15-character argument whose **15th character
is literally `0`**.  It stores/uses the first 14 digits; `uqdiagcmd imeiread c`
computes and displays the real Luhn check digit.

Passing the literal full IMEI ending in the real check digit does not work:

```text
/usr/sbin/uqdiagcmd imeiwrite <REDACTED_ID>
15th digit must be 0.(15th is 8)
```

That rejection left the existing value unchanged (although the CLI still
returned exit status 0, so its text output must be read).

The accepted input was the 14-digit body followed by the required zero:

```text
/usr/sbin/uqdiagcmd imeiwrite <REDACTED_ID>
IMEI write success.(088a<REDACTED_ID>)
```

After that, `uqdiagcmd imeiread c` returned `<REDACTED_ID>`.

For this reason the modem's raw AT identity readback prints
`<REDACTED_ID>` (14-digit body + the stored trailing zero), while the vendor
CLI's `c` display prints `<REDACTED_ID>` (the same body with its Luhn check
digit).  The first 14 digits now match the IMEI you supplied.  This last-digit
formatting is how the vendor CLI works; it is not a failed write.  Forcing a
non-zero 15th digit with this CLI is rejected by design.

## Correct write / reboot sequence that was used

```sh
/usr/sbin/uqdiagcmd imeiwrite <REDACTED_ID>
/usr/sbin/uqdiagcmd imeiread c       # verify <REDACTED_ID>
sync
reboot
```

After reconnecting:

```sh
cat /proc/uptime
/usr/sbin/uqdiagcmd imeiread c       # <REDACTED_ID>
```

AT check on `/dev/smd8`:

```sh
atcmd 'AT+CGSN'
atcmd 'ATI'
```

Both returned the raw modem field `<REDACTED_ID>`.

## Why `imeiflush wait` was not used in the final sequence

`uqdiagcmd imeiflush wait` is not a harmless step to run after `imeiwrite`.
On this unit it reverted the newly written NV IMEI to the older
`<REDACTED_ID>`.

The live output and the recovered full binary explain this:

```text
NV IMEI=%s : NAND IMEI=%s
IMEI has already been writen(%s).
```

`imeiflush` reads an IMEI from NAND, compares it with NV, and when they differ
calls the same write routine using the NAND copy as the input.  In other
words it restores NV from the old NAND/factory copy; it does not commit the new
NV value.  Re-running it now would put the previous incorrect IMEI back.

No normal boot script invoked `imeiflush` (a live search of `/etc`, `/sbin`,
and `/usr` for `imeiflush`/`imeiwrite` returned no boot-script references).
After the final `imeiwrite` the router was rebooted without calling
`imeiflush`, and the IMEI survived the reboot.

## Evidence timeline

| Stage | Command/readback | Result |
|---|---|---|
| Before | `uqdiagcmd imeiread c` | `<REDACTED_ID>` |
| Before | `AT+CGSN` on `/dev/smd8` | `<REDACTED_ID>` |
| First attempt | `imeiwrite <REDACTED_ID>` | rejected: `15th digit must be 0.(15th is 8)`; no change |
| Write | `imeiwrite <REDACTED_ID>` | `IMEI write success.(088a<REDACTED_ID>)` |
| After write | `uqdiagcmd imeiread c` | `<REDACTED_ID>` |
| Flush test | `imeiflush wait` | reverted to `<REDACTED_ID>` |
| Final write | `imeiwrite <REDACTED_ID>` | success; `imeiread c` = `<REDACTED_ID>` |
| Reboot | `sync; reboot` | router returned; uptime 52.23 s |
| After reboot | `uqdiagcmd imeiread c` | `<REDACTED_ID>` |
| After reboot | `AT+CGSN` / `ATI` | `<REDACTED_ID>` |

Live logs:

- `analysis/imei_before_write_live.txt`
- `analysis/imei_write_live.txt` (rejected literal check-digit attempt)
- `analysis/imei_write_retry_live.txt`
- `analysis/imei_flush_live.txt`
- `analysis/imei_write_final_before_reboot_live.txt`
- `analysis/imei_reboot_issued.txt`
- `analysis/imei_after_reboot_live.txt`
- `analysis/imei_boot_refs_live.txt`

Dump evidence:

- `/usr/sbin/uqdiagcmd` strings and recovered help:
  `analysis/uqdiagcmd_imei_strings.txt`, `analysis/imei_cli_help_live.txt`
- Full 8,812-byte live binary retrieved over telnet for disassembly:
  `analysis/bin/uqdiagcmd.live`
- Disassembly of the IMEI write/flush/read branches:
  `analysis/uqdiagcmd_disasm.txt`
- Earlier live baseline: `MR05LN_LIVE_CHECK.md`, `analysis/at_probe_live.txt`

## Post-repair checks

Use these read-only checks if you need to confirm the state again:

```sh
/usr/sbin/uqdiagcmd imeiread c
```

This is the authoritative vendor display for the IMEI and should read
`<REDACTED_ID>`.

Do not run `imeiwrite` again unless you intentionally want to rewrite the
number, and do not run `imeiflush` unless you intentionally want to restore the
old NAND copy.  IMEI changes are legally restricted in many jurisdictions; this
repair restored the number you supplied for your owned device.

# MR05LN IMEI script - test report

Date: 2026-12-21 (local PC time, Asia/Karachi)

## Deliverables tested

- `RepairNECMR05LN.cmd`
- `mr05ln_imei_repair.py`

## Test 1 - invalid IMEI rejection

Input to the `.cmd`: `12345`

```text
ERROR: IMEI must contain exactly 15 digits.
Repair FAILED with exit code 2.
```

The Python validator ran before opening a router connection. No backup and no
router write were made.

## Fixed test-harness issues during development

Two early attempts failed before any backup or NAND write:

1. `imei_repair_20261221_214818.log`: Python 3.9 `telnetlib.expect` returns
   `re.Match`; the initial login code tested membership on it. Fixed by
   branching on the returned prompt index.
2. `imei_repair_20261221_214935.log`: the preflight presence check searched
   output text that included the echoed shell command. Fixed by adding a real
   shell return-code marker and checking `last_rc`.

After those fixes, read-only probes confirmed router uptime parsing, factory
IMEI parsing, NV IMEI parsing, returned shell status codes, and MTD hash
parsing before the write tests.

## Test 2 - forced factory rewrite through the `.cmd` (full path)

Command environment used only for automation:

```powershell
$env:MR05LN_NO_PAUSE = '1'
$env:MR05LN_FORCE_FACTORY_WRITE = '1'
'<REDACTED_ID>' | cmd.exe /d /c .\RepairNECMR05LN.cmd
```

`MR05LN_NO_PAUSE` suppresses the final `pause`; the forced setting makes the
script rewrite both factory blocks even though they already held the target
value. This exercises every write/verification branch with the real target.

Result: `CMD_EXIT_CODE=0`

Key log lines:

```text
Factory copy1 IMEI before repair: <REDACTED_ID>
Factory copy2 IMEI before repair: <REDACTED_ID>
Factory backup SHA-256: 34dca69a...f30f903
Patched block hashes verified.
Writing factory copy 1 to NAND...
Factory copy 1 verified by raw MTD hash.
Writing factory copy 2 to NAND...
Both factory copies written and verified by full raw MTD hash.
Router is back; uptime=50.87 seconds
Factory IMEI after write/reboot: <REDACTED_ID>
NV IMEI after imeflush: <REDACTED_ID>
Router is back; uptime=50.70 seconds
FINAL factory IMEI: <REDACTED_ID>
FINAL NV IMEI:      <REDACTED_ID>
FINAL MTD SHA-256:  34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
SUCCESS
```

Artifacts:

- `logs/imei_repair_20261221_215009.log` (9,128 bytes)
- `backups/factory_mtd9_before_20261221_215009.bin` (1,048,576 bytes)
- `backups/factory_mtd9_expected_20261221_215009.bin` (1,048,576 bytes)

## Test 3 - normal default `.cmd` invocation (no force)

The environment variable `MR05LN_FORCE_FACTORY_WRITE` was removed. The `.cmd`
was invoked with only the original IMEI on stdin and `MR05LN_NO_PAUSE=1`.

Result: `DEFAULT_CMD_EXIT_CODE=0`

The script correctly detected both factory copies already equalled the target
raw value and took the no-erase path:

```text
Factory already contains the requested raw value; skipping NAND write.
Factory IMEI after write/reboot: <REDACTED_ID>
NV IMEI after imeflush: <REDACTED_ID>
Router is back; uptime=50.75 seconds
FINAL factory IMEI: <REDACTED_ID>
FINAL NV IMEI:      <REDACTED_ID>
FINAL MTD SHA-256:  34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
SUCCESS
```

Artifacts:

- `logs/imei_repair_20261221_215300.log` (6,425 bytes)
- `backups/factory_mtd9_before_20261221_215300.bin` (1,048,576 bytes)
- `backups/factory_mtd9_expected_20261221_215300.bin` (1,048,576 bytes)

## Test 4 - independent final verification

Using the earlier `analysis/router_telnet.py` helper outside the new script:

```text
uptime                                   67.66 36.84
/usr/sbin/pfmgshow imei                 <REDACTED_ID>
/usr/sbin/uqdiagcmd imeiread c            IMEI = <REDACTED_ID>
/usr/sbin/uqdiagcmd imeiflush wait        IMEI has already been writen(<REDACTED_ID>).
/usr/sbin/uqdiagcmd imeiread c            IMEI = <REDACTED_ID>
sha256sum /dev/mtd9                       34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
```

Log: `analysis/final_independent_after_script.txt`

## Final state

```text
Entire displayed IMEI:          <REDACTED_ID>
Raw factory/NAND field:         <REDACTED_ID>
Factory/NAND readback:          <REDACTED_ID>
NV readback:                    <REDACTED_ID>
Modem AT identity raw field:    <REDACTED_ID>
Factory MTD SHA-256:            34dca69a53de80df224e215a2d0166f17ff47a298585732f698d47d57a30f903
Factory copies verified:        both (offsets 0x124 and 0x80124)
Reboot persistence verified:    yes, after two forced-test reboots and one default-test reboot
```

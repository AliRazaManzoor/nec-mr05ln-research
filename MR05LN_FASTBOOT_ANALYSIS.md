# NEC MR05LN - firmware-wide FastBoot analysis

This report supersedes `MR05LN_FASTBOOT_COMMANDS.md`. It was produced by
scanning every raw partition dump available on the PC, decompressing the
decrypted 4.3.1 firmware components, and following references in the ARM
bootloader code.

## 1. Where FastBoot actually lives

| Artifact | Size | SHA-256 prefix | FastBoot finding |
|---|---:|---|---|
| `E:\nec research\extracted\partitions\05_aboot.bin` | 2,621,440 | `67781bee47e19995` | ARM ELF; real fastboot strings and handlers |
| `E:\nec research\extracted\partitions\19_aboot2.bin` | 2,621,440 | `a09be94d02ff39db` | Slot-B aboot; same strings/capability, separately signed |
| `5-aboot.bin` (workspace raw dump) | 2,621,440 | `bccf24eb291b48ac` | Same live-build ELF family; only 3 bytes differ from E slot A inside the ELF payload |
| `decrypt fw/split/0009_aboot.lzma` -> ELF | 1,026,864 | `e982308cb5e15fdf` | Official 4.3.1 aboot; coherent code/data tables used for the handler trace below |

All aboot variants are 32-bit little-endian ARM `ET_EXEC` images linked at
`0x87300000`, with the ELF payload loaded from file offset `0x8000`.

Other partitions have no FastBoot implementation:

- SBL/TZ/modem `flash:` hits are ordinary flash-driver or secure-erase
  messages.
- `system`/`system2` and the 4.3.1 boot payload contain the init-script
  `/fastboot` marker (meaning "fast boot", skip fsck), plus
  `application/x-shockwave-flash` MIME strings.
- RPM, MIBIB, EFS2, boot, scrub, factory, fwinfo, cache, pad, tinyfs, config
  and kitting partitions have no FastBoot handler.

The raw aboot copies differ from the official 4.3.1 image in layout and code
offsets. In the raw copies, some fastboot table/string targets appear shifted
relative to the official image. The command set below is taken from the
official image's coherent registration/dispatch tables. The raw copies contain
the same named command strings, but their apparent pointer inconsistency is a
reason not to treat an untested fastboot session on those raw builds as proven.

## 2. FastBoot commands actually registered by aboot

The startup routine copies a `0x78`-byte table from `0x87372e64`, walks 14
`{ name, handler }` pairs, and passes each to its handler-registration helper.
Two more handlers are registered separately: `getvar:` and `download:`.

`fastboot <command>` below is the host-side invocation. `flash:<partition>` and
`erase:<partition>` are matched as prefixes; `download:<hex-size>` is normally
issued automatically by the host as the first half of `fastboot flash`.

| Host-side command / protocol prefix | Main handler address | What the handler does |
|---|---:|---|
| `fastboot flash <partition> <image>` -> `flash:<partition>` | `0x8732be78` | Flash/update handler. It selects the flash backend, detects Android sparse image magic `0xED26FF3A` in one path, and inspects image/partition type. The main path is vendor-modified and has special handling/logging for `boot`, `recoveryfs`, `fwinfo`, `opt`, `opt4`, `chkfw`, `kitt`, `sig`, and UBI partitions. It writes the partition and verifies the update. Potentially destructive. |
| `fastboot erase <partition>` -> `erase:<partition>` | `0x8732b050` | Erases the named partition using the selected flash implementation. Destructive. |
| `fastboot boot <image>` -> `boot` | `0x8732abdc` | Boots a staged boot image directly from RAM instead of writing it. The handler checks the Android boot-image path (`ANDROID!` / `ANDROID-BOOT!`, DTB copy, `cmd_boot_fast`) and then enters the boot path. |
| `fastboot continue` -> `continue` | `0x8732a518` | Leaves FastBoot handling and continues the normal boot path; logs `msm_boot_flag`. |
| `fastboot reboot` -> `reboot` | `0x8732817c` | Records a normal reboot request and restarts the device. |
| `fastboot reboot-bootloader` -> `reboot-bootloader` | `0x873272f4` | Reboots with bootloader magic `0x77665500`. It does not erase or flash anything. |
| `fastboot oem unlock` | `0x8732a894` | If not already unlocked or if currently marked verified, sets the `device_info` flags to unlocked=1, verified=0 and calls the device-info writer. Then returns OKAY. This handler has no userdata-wipe loop. Actual acceptance can still be gated by boot state/policy. |
| `fastboot oem lock` | `0x8732a910` | If currently unlocked or verified, clears unlocked=0 and verified=0, then writes device-info and returns OKAY. |
| `fastboot oem verified` | `0x8732a988` | If not already locked-and-verified, sets unlocked=0 and verified=1, writes device-info, and returns OKAY. |
| `fastboot oem device-info` | `0x8732738c` | Read-only query. Returns lines for `Device tampered`, `Device unlocked`, `Charger screen enabled`, and `Display panel` with `true`/`false` or the stored string. |
| `fastboot preflash` | `0x8732734c` | Small no-op compatibility handler: acknowledges with `OKAY` and an empty payload. No write or state change in this handler. |
| `fastboot oem enable-charger-screen` | `0x8732a750` | Sets `device_info.charger_screen_enabled=1`, writes device-info, returns OKAY. |
| `fastboot oem disable-charger-screen` | `0x8732a7b4` | Sets `device_info.charger_screen_enabled=0`, writes device-info, returns OKAY. |
| `fastboot oem select-display-panel <panel>` | `0x8732a818` | Stores the supplied display-panel name in the device-info structure (bounded copy), writes it, returns OKAY. |
| `fastboot getvar:<name>` | `0x8732e1f4` | Looks up the requested name in vendor handlers, published variables and special partition variables, and returns the value. Read-only. |
| `fastboot download:<hex-size>` | `0x8732dfb4` | Parses a hexadecimal download size, rejects oversize data, allocates/uses the RAM download buffer, replies `DATA%08x`, and stages the image bytes for the next flash/boot command. It does not write flash by itself. |

The command parser itself is the routine that prints
`fastboot: processing commands`. It matches registered prefixes with a
case-insensitive string comparison and invokes each handler with the remaining
argument. It also has a mode-dependent allowlist: some boot states restrict
execution to `flash`, `getvar`, `download`, and (in one state) `continue`.
Therefore a command string being registered does not guarantee the currently
running boot mode will accept it.

## 3. getvar keys

### Published values in the official 4.3.1 aboot

| Key | Source / value |
|---|---|
| `product` | `MDM9640` |
| `kernel` | `lk` |
| `serialno` | generated device serial buffer |
| `version` | `0.5` (bootloader/FastBoot version string) |
| `max-download-size` | computed in hex (example formatting `\t0x%x`) |
| `charger-screen-enabled` | decimal value of the stored flag |
| `display-panel` | selected display-panel string |

The platform also builds per-partition variables with the exact prefixes
`partition-size:` and `partition-type:`. The base strings `partition-size` and
`partition-type` without a partition name are not complete published keys.

### Vendor getvar providers

The getvar routine also walks a separate linked list of 23 vendor providers:

```text
mac  add  rand  seri  conf  pkg  cksum  fwinfo  lcdctrl  flash
key  imei  kitt  vup  swap  pkgid  chmod  pmic  gpio  battery
memory  simck  ptnck
```

These are `getvar` names/handlers, not top-level FastBoot commands. In
particular `imei`, `memory`, `fwinfo`, `battery`, `gpio`, `pmic`, `simck`,
`ptnck`, etc. are read by `fastboot getvar <name>`. Some are mode-gated in the
getvar dispatcher.

## 4. Corrections to the older note

- `boot` is a real registered command in the 14-entry core table. The older
  note omitted it.
- `post` and `nobatt` are not FastBoot protocol commands. They are pointers
  in a separate bootloader/internal command-help structure. They are not in
  the 14-entry FastBoot handler table and are not passed to the FastBoot
  registration helper.
- `download-size` is not present. The real key is `max-download-size`.
- A bare `partition-size` is not present. The generated keys are
  `partition-size:<partition>` and `partition-type:<partition>`.
- `reason` was not found as a getvar key or registered variable in the
  official aboot.
- `fastboot getvar all` is not evidenced by this binary. There is no
  standalone `all` comparison string in the getvar routine; it walks exact
  variable names/providers. Query specific keys instead of assuming `all`
  works.
- `memory` and `imei` are real, but they are vendor getvar providers, not
  publicly-described standard variables.

## 5. Practical safe sequence

Only run this when actually connected in FastBoot mode and with a known-good
image/test plan. Do not pipe or automate writes by default.

```text
fastboot devices
fastboot getvar product
fastboot getvar version
fastboot getvar serialno
fastboot getvar max-download-size
fastboot getvar charger-screen-enabled
fastboot getvar display-panel
fastboot oem device-info
```

Useful supported queries from the vendor provider list:

```text
fastboot getvar imei
fastboot getvar memory
fastboot getvar mac
fastboot getvar fwinfo
```

Destructive commands present in the firmware:

```text
fastboot flash <partition> <image>
fastboot erase <partition>
fastboot boot <image>
```

OEM handlers present in the firmware:

```text
fastboot oem unlock
fastboot oem lock
fastboot oem verified
fastboot oem device-info
fastboot oem enable-charger-screen
fastboot oem disable-charger-screen
fastboot oem select-display-panel <panel>
fastboot preflash
```

`preflash` is the only one of those OEM handlers that is just an empty OKAY
compatibility response.

## 6. Raw evidence on disk

- `analysis/fw_fastboot_scan.py` - exhaustive scanner over E partitions,
  workspace raw partitions and decompressed 4.3.1 components.
- `analysis/fastboot_scan.json` - every string hit, offset and context.
- `analysis/aboot_official_fastboot_parser_disasm.txt` - official getvar,
  download and command-dispatch disassembly.
- `analysis/aboot_startup_registration_disasm.txt` - the copied core table,
  vendor-getvar registrations, and published-variable registrations.
- `analysis/fastboot_handlers/` - per-handler disassembly.
- `analysis/aboot_3builds_tables.txt`, `analysis/workspace_aboot_registration_full.txt`
  - build-layout comparison.

Cross-check of generic FastBoot handler roles: Qualcomm LK `app/aboot/aboot.c`
(public reference: <https://android.googlesource.com/kernel/lk/+/f1a4351fedb65e9518cd31dc741509efbecc1a4f/app/aboot/aboot.c>).
MR05LN-specific handler addresses, strings, tables and branches above come
from the local aboot dump, not from that reference.

## 7. Access modes and live `not permit access` behavior

`aboot` keeps a four-value access/boot mode at RAM address `0x8738b708`.
Observed writes in the official image are:

- `0` at file offset `0x28650` - restricted/default state
- `1` at `0x29990` and `0x344c0`
- `2` at `0x299ac`
- `3` at `0x29950`

The vendor `flash:` routine denies a normal partition name unless mode is
`1`. Its code loads the mode at file offsets `0x33a14..0x33a24` and, when it
is zero, emits the two `not permit access` strings at `0x87374898` and
`0x873748ac` through its fail-response path before any NAND write. The raw
workspace/E build has the corresponding comparison at file offsets
`0x33a70..0x33a7c` (`cmp r3,#1; bne restricted`).

The vendor `getvar` routine has the same mode check:

- In mode `0`, the vendor-provider list is allowed only for names beginning
  `lcdctrl` or `key`; `getvar imei` and other vendor values are refused.
- In modes `1`/`2`, the normal vendor lookup is available.
- Mode `3` has a smaller whitelist.

### Vendor access-mode `key` handler

The vendor getvar provider named `key` is implemented by the routine at file
offset `0x29854` (runtime `0x87321854`). It tokenizes its argument, requires the
first token to be `key`, and the second token to match one of three 16-byte
tokens embedded in plaintext in `aboot`:

| Second token | Mode set | Flash significance |
|---|---:|---|
| `<FASTBOOT_MODE1_TOKEN>` | `1` | Normal `flash:` path accepts ordinary partition names |
| `<FASTBOOT_MODE2_TOKEN>` | `2` | Non-default service mode; normal flash still not accepted |
| `<FASTBOOT_MODE3_TOKEN>` | `3` | Restricted/service mode; normal flash still not accepted |

The token handler is reached through the vendor `getvar` lookup, so the
protocol command is `getvar:key <token>` (for a host CLI, quote the complete
argument: `fastboot getvar "key <FASTBOOT_MODE1_TOKEN>"`). This is a vendor service
mechanism embedded in the bootloader; it may be temporary until reset and its
use changes the bootloader's access state. It is not an IMEI command and does
not itself write flash.

### What the observed fastboot console output means

- `FAILED (remote: not permit access)` on `flash system` is the access-mode
  gate above; the download succeeded and the rejection happened at
  `writing 'system'`, before a flash write.
- The `.lzma` file must not be flashed; it is the compressed container.
  `0004_system` is the decompressed raw image.
- `getvar max-download-size` returning `134217728` (128 MiB) proves the
  FastBoot protocol and RAM download buffer work. The raw system image is
  about 101,632 KiB, below that limit.
- `getvar imei` is denied by the vendor-provider mode check in mode 0.
- `oem unlock` returning OKAY is not proof of state: the immediately following
  `oem device-info` reports `Device unlocked: false`. On this live bootloader
  the unlock handler is a no-op or its persistent state write does not take
  effect. The flash permission gate is the separate access-mode value above,
  not this displayed unlock boolean.
- `fastboot oem enable-charger-screen` returns OKAY independently. Re-run
  `fastboot oem device-info` afterwards to see whether `Charger screen
  enabled` actually changes.
- Intermittent `FAILED (command write failed (No error))` followed later by
  `< waiting for any device >` is a USB/client reset. It is not the remote
  permission error; the retry reaches the bootloader. A direct USB port,
  stable power, and a current fastboot client reduce that transient.

### Diagnostic order to try

> Only proceed if you are authorized to use the vendor service mode and have
> a recovery plan. This mode affects bootloader access state.

```text
fastboot getvar "key <FASTBOOT_MODE1_TOKEN>"
fastboot getvar imei
fastboot getvar partition-type:system
fastboot oem device-info
```

If `getvar imei` now returns a value instead of `not permit access`, mode 1 is
active. Then the raw (not `.lzma`) system image could be attempted:

```text
fastboot flash system 0004_system
```

Do not flash the `.lzma` file. A successful upload and `writing 'system'...`
message still do not, by themselves, prove that the image was accepted; wait
for the final `OKAY`/`Finished`.

## 8. Vendor `imei` read/write over FastBoot

There is no standard FastBoot `imei` verb and no `oem imei` registration.
The MR05LN exposes its vendor IMEI handler through the access-controlled
`getvar` provider list. The complete wire argument includes the subcommand.

The `key` mode is needed first in a fresh FastBoot session. The live device
accepted:

```text
fastboot getvar "key <FASTBOOT_MODE1_TOKEN>"
```

and returned `PASS`; after that `fastboot flash system 0004_system` wrote
successfully and returned `OKAY [57.150s]`.

### Read

The vendor handler at file offset `0x299bc` tokenizes its argument:

```text
fastboot getvar "imei re"
fastboot getvar "imei re non-check"
```

- `imei re` uses the normal Luhn/check-digit path.
- `imei re non-check` copies the stored string without the checksum
  normalization. Use this to see the exact stored text.

Bare `fastboot getvar imei` deliberately returns `FAIL`: there is no second
token, so the handler falls to its invalid-argument branch. It is not evidence
that the IMEI is missing.

### Write

```text
fastboot getvar "imei wr <value>"
```

The handler requires at least three tokens. It passes the third token
directly to routine `0x4be00`; there is no digit or Luhn validation in this
write branch. Use only the valid 15-digit IMEI authorized for this specific
unit. This is an identifier write; changing IMEI can be legally restricted,
and cloning another device's identifier is not appropriate.

Important details from the disassembly:

- `imei wr <value>` copies up to 31 characters into the 32-byte IMEI field.
- It copies the field into the vendor's larger configuration buffer and
  calls an internal save/commit routine. Do not assume persistence without a
  readback after a full reboot.
- The command's response is not reliable. The handler formats `PASS`
  unconditionally after calling `0x4be00`, and `0x4be00` itself returns zero
  even if the new value equals the old value or the underlying save fails.
- `imei re non-check` should echo the exact text you wrote. `imei re` runs the
  Luhn/check-digit routine and returns `%s%d`; its last-digit normalization
  can differ from the raw stored text.
- `imei wr` is a write subcommand. Do not type it with a placeholder or trial
  value. The write handler does not validate a value for you.

Recommended verification sequence is:

```text
fastboot getvar "key <FASTBOOT_MODE1_TOKEN>"
fastboot getvar "imei re non-check"
fastboot getvar "imei wr <your-unit-IMEI>"
fastboot getvar "imei re non-check"
fastboot getvar "imei re"
```

Then reboot and check again from the running system and, if needed, a fresh
FastBoot session. If the readback did not change, treat the write as failed
even when the command printed `PASS`.

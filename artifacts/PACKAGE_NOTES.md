# NEC MR05LN - WebUI IMEI repair + roaming/CA FastBoot package

## One-click use

1. Put the router into FastBoot mode and connect it to the PC by USB.
2. Double-click `flash_fb.cmd`.
3. Leave the USB cable and power connected. The script:
   - checks the image SHA-256;
   - waits for exactly one FastBoot device;
   - sends the vendor access key automatically;
   - checks for product `MDM9640` after access is enabled;
   - flashes only the `system` partition;
   - reboots the router when the write reports `OKAY`.

No manual key command is needed. The bootloader's access mode is volatile, so
the script sends the key automatically in each new FastBoot session. You only
need this one click per flash. The mode is not required inside the running
WebUI; after boot, the IMEI repair worker uses root-side NAND/NV tools.

`getvar product` and some other getvars are also access-controlled in mode 0,
so the launcher deliberately sends the key before its product check. If the
script is cancelled before the key step, no flash command has been sent.

On success the window reports `SUCCESS` and closes after a few seconds. The
script pauses on failure so the error can be read. `flash_fb.log` records the
session.

## After the reboot

1. Wait for the router to finish booting. If the page is cached, press
   Ctrl+F5.
2. Open Maintenance -> IMEI repair.
3. Enter the current WebUI administrator password and the correct 15-digit
   IMEI for this unit.
4. Submit and leave power connected. The previous tested repair worker backs
   up the relevant NAND blocks, writes the IMEI, flushes modem NV, reboots,
   and verifies the result.

The WebUI option uses payload version `2026-12-22.2`. Its worker was hardened
after the earlier repair failure: it now scans the four 256 KiB slots in
`/dev/mtd9` and requires exactly two valid `heav` records. It supports both
the normal factory layout (record offsets 0 and 524288) and the rotated layout
observed on this unit (record offsets 262144 and 786432), then patches,
writes, reads back, and computes its expected hash at those actual offsets.
The CGI, boot hook, and menu injection are unchanged from the previously
tested `2026-12-22.1` payload.

This package image also adds the network/update tweak below.

The hook also creates `/config/rt_config` from the stock default when
`/tiny/config.har` is absent. The first v3 image missed this case on the live
unit; the corrected hook was installed and verified live through a reboot.
It then enforces CA NV and also invokes `uqdiagcmd ca-control enable`.

This v5 image was round-trip validated offline; the final combined image was
not flashed by this build step.

## Package contents

| File | Purpose |
|---|---|
| `flash_fb.cmd` | One-click Windows launcher: integrity/model checks, automatic access key, flash, reboot. |
| `system_imei_webui.ubi` | Modified official 4.3.1 system/rootfs UBI image with WebUI IMEI repair, international roaming, carrier aggregation enforcement, and automatic software update disabled. This is the only image flashed. |
| `fastboot.exe` | FastBoot client used by the launcher. |
| `AdbWinApi.dll`, `AdbWinUsbApi.dll`, `libwinpthread-1.dll` | Local runtime files for the bundled client. |
| `SHA256SUMS.txt` | SHA-256 values for the package files. |
| `PACKAGE_INFO.json` | Build provenance and image metadata. |
| `reference\webui_payload\` | Reference copies of the five files installed into the rootfs (already baked into the image). |
| `reference\rootfs_tweaks\` | Reference copies of the new roaming/CA/update hook and its tested config result. |

Use only `flash_fb.cmd` for normal use. The image is a raw UBI image for
`fastboot flash system`, not an `.lzma` archive and not a full-firmware
container.

## Factory restore package

The `factory pkg\` subfolder is a separate, destructive stock 4.3.1 restore
package made from the supplied `mr05ln_4_3_1.dec`. Run
`factory pkg\flash_factory.cmd` only when you want stock firmware instead of
the customized image above. It flashes eight decompressed factory payloads to
14 targets (active names plus `*2` backup names) and reboots only if every
write succeeds. It overwrites the customized system/rootfs and therefore
removes the WebUI IMEI-repair page, roaming/CA hook, and update tweak.

See `factory pkg\README.md` and `factory pkg\factory_flash_manifest.json` for
the exact mapping. The 832-byte `fwinfo` metadata record and outer-container
signature/version blocks are not raw partition images and are deliberately not
flashed. The factory package does not touch `efs2`, `factory`, `mibib`, or
other partitions absent from the container, so it does not erase the modem
IMEI/calibration.

## Rootfs changes baked into `system_imei_webui.ubi`

The official decrypted 4.3.1 `0004_system` was extracted with Unix metadata
preserved, patched offline, and rebuilt as UBIFS/UBI with the original
geometry:

- `/usr/local/www/common/imei_repair.cgi` - password-protected repair form,
  validation, status/API page.
- `/usr/local/www/common/.imei/busybox` - setuid copy of the router's own
  BusyBox for the mini_httpd CGI chroot.
- `/etc/imei_webui/worker.sh` - hardened root-only backup/write/verify state
  machine; detects both normal and rotated factory-record layouts.
- `/etc/imei_webui/boot.sh` - resumes pending work after planned reboots.
- `/etc/imei_webui/VERSION` - `2026-12-22.2`.
- `/usr/local/www/common/menu.js` - original plus the Maintenance menu entry.
- `/etc/necat-startup.sh` - original plus the boot-resume hook.
- `/etc/roam_ca_update.sh` - new root-only boot hook (mode 0755), invoked
  immediately before `/etc/efs_update.sh`. It:
  - creates `/config/rt_config` from `/var/volatile/etc/default_rt.config`
    (or `/etc/default_rt.config`) when the stock archive extraction did not
    create it;
  - inserts exactly `  roaming enable` in the `scm` block of the runtime
    `/config/rt_config`;
  - changes the `auto-version-up` block to `  update mode all-manual`, disabling
    automatic/software-update checking while retaining valid config syntax;
  - waits for the modem, pulls `/nv/item_files/modem/lte/common/ca_disable`,
    and pushes `/etc/nv_files/ca_enable` (`00`) when needed;
  - pulls `/nv/item_files/modem/lte/common/roaming_enable`, and pushes
    `/etc/nv_files/roaming_enable` (`01 00 00 00`) when needed;
  - verifies every NV write by readback and retries up to four times.
  - runs the vendor's own `uqdiagcmd ca-control enable` command after NV
    verification.
- `/etc/necat-startup.sh` now calls `/etc/roam_ca_update.sh` just before
  `efs_update.sh`. That existing script then sees `roaming enable` and selects
  the verified `carrier_policy_roaming_enable.xml` on the modem. The first boot
  after flashing may automatically reboot once while the carrier policy is
  applied; wait for it to return to the WebUI.
- `/etc/imei_webui/backup/` - original menu/startup files for rollback.

The original files are retained in the image before the additive menu/startup
changes. No boot, modem, TZ, aboot, EFS, or factory partitions are included.

## Safety notes

- Intended only for a NEC MR05LN (`product: MDM9640`). The script refuses a
  clearly different product string.
- Do not disconnect USB or remove power while the image is writing. A failed
  or interrupted write can leave the router unbootable.
- Keep a stable power supply. The system image is 106,430,464 bytes and the
  earlier device reported a 128 MiB FastBoot download limit.
- Flash only the IMEI assigned to that device and only where permitted by
  applicable law. The WebUI validates 15 digits and the Luhn check digit; do
  not use a guessed or cloned identifier.
- The script does not erase other partitions and does not alter the bootloader.
  It automatically sends the vendor service key on each new FastBoot session.
  This is why a reboot normally needs no separate manual action when using the
  launcher again.
- The update tweak disables automatic software-update mode (`all-manual`).
  The user-initiated firmware-update page remains present; it is not started or
  scheduled automatically. Roaming/CA are re-applied at each boot by the rootfs
  hook, so they survive reboots and flashing other data such as the IMEI.
- The live CA check before this build already returned `00` (enabled); the new
  hook enforces that value and the roaming NV enabled value again at each boot.
- 4G+ indicator limitation: the stock MR05LN firmware contains only an LTE
  status bitmap (`stat_lte.png`, 30x28, identical in every language/colour
  directory). It contains no `4G+`, `4GPLUS`, or `LTE+` asset or text. Enabling
  CA therefore cannot make this firmware display a 4G+ label; the built-in
  indicator remains LTE. This is a cosmetic/UI limitation, not proof that CA
  is off. Only a modified status icon could show 4G+, and that would be a
  cosmetic relabel rather than a report of active CA.

## Quick verification without touching the device

From this folder:

```text
flash_fb.cmd --check-only
```

This checks that the runtime files exist and that `system_imei_webui.ubi`
matches the SHA-256 embedded in the launcher. It sends no FastBoot command.

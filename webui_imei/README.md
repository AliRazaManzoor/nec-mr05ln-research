# MR05LN WebUI - IMEI repair

## Use

1. Open `http://192.168.179.1/index.cgi/index_contents` and sign in as admin.
2. In the left sidebar, open Maintenance -> IMEI repair. If the old menu is cached, reload with Ctrl+F5.
3. Enter the current WebUI administrator password and the new 15-digit IMEI.
4. Click Submit. The page shows progress across the two automatic restarts and reports SUCCESS or FAILED.

The administrator password is verified against the router's existing WebUI MD5-crypt hash. It is required because the new CGI is under `/common`, outside the existing Basic-auth-protected `index.cgi` route.

## Implemented files on the router

| Path | Purpose |
|---|---|
| `/usr/local/www/common/menu.js` | Original file plus an appended DOM helper that inserts Maintenance -> IMEI repair in the classic sidebar. |
| `/usr/local/www/common/imei_repair.cgi` | Password check, IMEI/Luhn validation, form/status UI, token-protected status API, job creation, detached worker launch. |
| `/usr/local/www/common/.imei/busybox` | Setuid-root copy of the router's own BusyBox (v1.20.2). Used as the CGI interpreter because mini_httpd chroots CGIs to `/usr/local/www`. |
| `/etc/imei_webui/worker.sh` | Root-only repair state machine: full MTD backup, two-copy NAND write, hash verification, `imeiflush wait`, post-reboot verification. |
| `/etc/imei_webui/boot.sh` | Boot hook that resumes a pending job after the factory-record reboot and after the final reboot. |
| `/etc/necat-startup.sh` | Appended hook that calls `/etc/imei_webui/boot.sh` at boot. |
| `/etc/imei_webui/job/` | Latest job state, log, full pre-write factory backup, expected image/blocks. Restricted to root. |
| `/etc/imei_webui/backup/` | Originals of `menu.js` and `necat-startup.sh` for rollback. |

The worker follows the tested PC repair method: the vendor IMEI field stores the
14-digit body plus a literal trailing `0`; `uqdiagcmd imeiread c` reports the
full 15-digit IMEI with its Luhn check digit. Both copies at offsets `0x124` and
`0x80124` in `/dev/mtd9` are updated through `/dev/mtdblock9`, the complete raw
MTD SHA-256 is checked, the router reboots, `uqdiagcmd imeiflush wait` syncs NV,
then a second reboot and a final readback check confirm success.

## Tested behavior

- All shell scripts pass `/bin/busybox sh -n`; the live HTML scripts pass Windows JScript syntax parsing.
- Wrong admin password, short IMEI, non-digit IMEI, and invalid Luhn check digit are rejected before any job/lock is created.
- A forced-write end-to-end WebUI submission with the already-active IMEI completed:
  `WRITING -> WAIT_FACTORY -> reboot -> FLUSHING -> WAIT_FINAL -> reboot -> SUCCESS` in 130.5 seconds.
- It verified factory raw `<REDACTED_ID>` in both copies, NV `<REDACTED_ID>`, and MTD SHA-256 `e75c5438818a5630910833dbfa7eb078780084d208cdc9c4c47e38500b741b84`.
- A second normal submission of the same IMEI completed in 5.5 seconds: already active; no NAND write and no reboot.
- After the tests: no lock, no worker process, and the internal force-write flag is removed.

Existing IMEI values were intentionally unchanged by the tests. No actual new
IMEI was written during testing.

## Test artifacts

- `test_logs/full_success_worker.log` - worker log for the forced two-reboot test
- `test_logs/force_full_success_poll.log` - WebUI polling states for that test
- `test_logs/already_set_success_poll.log` - no-op path polling states
- `backup_original/` - original menu and startup files copied from the router

## Rollback

Run as root over the existing telnet/debug shell:

```sh
cp -p /etc/imei_webui/backup/necat-startup.sh.orig /etc/necat-startup.sh
cp -p /etc/imei_webui/backup/menu.js.orig /usr/local/www/common/menu.js
rm -f /usr/local/www/common/imei_repair.cgi
rm -rf /usr/local/www/common/.imei /etc/imei_webui
```

Rollback only removes the WebUI feature. It does not alter the IMEI or the
factory NAND data. Do not roll back while a repair job is active.

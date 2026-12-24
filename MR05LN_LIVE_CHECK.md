# MR05LN live check - 2026-12-21

Target: `192.168.179.1` over the PC's RNDIS Ethernet link.

## Network and login

- PC interface: `Remote NDIS based Internet Sharing Device #6`
- PC address: `192.168.179.3`
- Router gateway: `192.168.179.1`
- Open ports from the PC: TCP 23 (telnet) and TCP 80 (WebUI)
- `adb devices -l` on the PC: empty
- Telnet login as `root`: successful.  The live login went straight to the root
  prompt without a password prompt, consistent with
  `/tiny/debug_root_non_password` being present.

Router identity:

```text
uid=0(root) gid=0(root) groups=0(root)
Linux mdm9640-perf 3.10.49-g2d477ae #1 PREEMPT Sat Sep 26 23:36:17 JST 2020 armv7l GNU/Linux
/etc/version: <REDACTED_ID>
```

## Debug flags already active

```text
/tiny/debug_qmdl_enable
/tiny/debug_root_non_password
/tiny/debug_telnetd_enable
/tiny/debug_usb_port_sw
```

Running processes included:

```text
7400  root  telnetd
762   root  /usr/bin/atfwd_daemon
12616 root  /sbin/adbd
```

No `qti_ppp` or `pppd` process was present during the check.

## USB state

```text
functions=rndis_qc,diag,ffs:ecm_qc
idVendor=05c6
idProduct=9059
enable=1
state=CONFIGURED
bDeviceClass=0
bDeviceSubClass=0
bDeviceProtocol=0
```

The ADB FunctionFS instance is configured on the router:

```text
ffs aliases: adb
adb on /dev/usb-ffs/adb type functionfs (rw,relatime)
/dev/usb-ffs/adb/ep0, ep1, ep2 exist
```

The kernel log shows USB connect/configure at high speed, RNDIS/ECM binding,
and `diag: USB channel diag connected`.

Host-side result: ADB is not visible on the Windows PC.  Its registry has
only `USB\VID_05C6&PID_9059\001`, described as `Remote NDIS based Internet
Sharing Device #6` and driven by `usbrndis6`.  The PC has no other
`VID_05C6` interface instances.  This is a host driver/composite-interface
visibility issue, not an inactive ADB daemon on the router.  I did not install
or replace Windows drivers.

## Working AT command channel

Live TTY devices included `/dev/smd7`, `/dev/smd8`, `/dev/smd11`,
`/dev/smd21`, `/dev/smd22`, `/dev/smd36`, `/dev/smdcntl0` and
`/dev/smdcntl8`.  `/dev/smd8` works for AT commands.

The working helper uses the BusyBox-specific timeout syntax on this firmware:

```sh
atcmd() {
  dev=/dev/smd8
  exec 3<>"$dev" || return 1
  stty -echo raw 115200 <&3 2>/dev/null
  printf '%s\r' "$*" >&3
  timeout -t 2 cat <&3
  exec 3<&-
  exec 3>&-
}
```

Observed replies:

| Command | Reply |
|---|---|
| `AT` | `OK` |
| `ATI` | `Manufacturer: QUALCOMM INCORPORATED`; `Model: 4105`; `Revision: MPSS.TH.2.0.1.c8.4-00022-M9645LAAAANAZM-1.260836.1 [Feb 20 2020 21:00:00]`; IMEI returned; `+GCAP: +CGSM`; `OK` |
| `AT+CGSN` | IMEI returned |
| `AT+CPIN?` | `+CME ERROR: SIM not inserted` |
| `AT+CSQ` | `ERROR` |
| `AT+COPS?` | `ERROR` |

The SIM-dependent errors are expected while no SIM is inserted.  The `AT`
and `ATI` exchanges prove the command channel itself is working.

Raw command logs from the session:

- `analysis/router_inventory_live.txt`
- `analysis/router_adb_state_live.txt`
- `analysis/router_usb_descriptors_live.txt`
- `analysis/at_probe_live.txt`

No router settings were changed during this live check.

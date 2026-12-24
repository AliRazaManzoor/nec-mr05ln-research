# NEC MR05LN - WebUI access path for telnet, ADB and DIAG

## Result

The firmware contains an undocumented WebUI diagnostic handler,
`/usr/local/www/dbgsys.cgi`, that is the intended switchboard for these debug
interfaces.  It is linked into the web root at boot by `/etc/necat-startup.sh`.
The relevant part of the handler is reachable at:

```text
/dbgsys.cgi/<MR05LN_ENGINEERING_TOKEN>
```

The token is case-sensitive and is embedded twice in the handler.  Use the
router's LAN address (on an Aterm this is commonly `192.168.179.1`; confirm the
default gateway on the connected client).  Sign in with the device's normal
WebUI administrator credentials if the server asks for them.

## WebUI steps

1. Connect the computer to the MR05LN by Wi-Fi or LAN.
2. Open `http://<router-lan-ip>/` and authenticate to the normal WebUI first, so
   the browser has the administrator credentials for the site.
3. Open the hidden page below (substitute the actual LAN address):

   ```text
   http://192.168.179.1/dbgsys.cgi/<MR05LN_ENGINEERING_TOKEN>
   ```

   The page is EUC-JP encoded.  The important ASCII labels are `USB ...`,
   `TELNETD ...`, `ROOT ...`, and `QMDL ...`; each row has ON/OFF buttons.
4. Click ON for the TELNETD row.
5. Click ON for the ROOT row (the empty-password/root-login option).
6. Click ON for the USB debug row.  This is the option associated with
   switching the USB gadget to its diagnostic/ADB composition.
7. Reboot the router from the normal WebUI (or power-cycle it).  Reboot is
   required for the early startup checks and the USB composition to be applied
   consistently.

The handler parses one `name=ON` or `name=OFF` query parameter at a time.  If
the HTML form does not render correctly because of the EUC-JP charset, the
equivalent URLs are:

```text
http://192.168.179.1/dbgsys.cgi/<MR05LN_ENGINEERING_TOKEN>?telnetd=ON
http://192.168.179.1/dbgsys.cgi/<MR05LN_ENGINEERING_TOKEN>?root-non-passwd=ON
http://192.168.179.1/dbgsys.cgi/<MR05LN_ENGINEERING_TOKEN>?usb-debug=ON
```

The handler checks that `.htpasswd` exists and is a real CGI; use the ordinary
administrator account rather than assuming the debug page is anonymous.  If you
only want a shell and already know the normal root password, the ROOT toggle is
optional.  The TELNETD and USB options are independent; the ROOT option is what
makes the easiest `root` + blank-password login work.

## What the firmware does with those flags

`/etc/necat-startup.sh` contains this debug block (run during boot):

```sh
if [ -f /tiny/debug_telnetd_enable ]; then
    /etc/telnetd_enable start
fi
if [ -f /tiny/debug_root_non_password ]; then
    ln -sf /etc/shadow_non_password /etc/shadow
fi
if [ -f /tiny/debug_qmdl_enable ]; then
    diag_mdlog -f /etc/Diag.cfg -o /cache/qmdl &
fi
```

`/etc/telnetd_enable` adds `pts/0` through `pts/9` to `/etc/securetty` and runs
`telnetd`.  `/etc/shadow_non_password` has:

```text
root::16127:0:99999:7:::
```

That is the empty-password root entry.  The normal `/etc/shadow_password`
contains a non-empty root hash.  `/usr/sbin/sysmgr` also references
`/tiny/debug_usb_port_sw`, the state used by the USB-debug option.

The debug handler's option strings are:

```text
usb-debug  debuglog  simlock  telnetd  bridge-ip  root-non-passwd  qmdl-log
```

and it accepts the values `ON` and `OFF` in the query string.

## Connecting after reboot

### Telnet / root shell

From a LAN client:

```sh
telnet 192.168.179.1 23
```

At the login prompt use `root` with an empty password.  Then verify:

```sh
id
uname -a
cat /sys/class/android_usb/android0/functions
```

The LAN address is whatever the normal WebUI uses; the debug bridge option can
set a separate bridge address, so do not confuse the two.

### ADB and Qualcomm DIAG over USB

The stock USB composition is `052C`: RNDIS/ECM networking, with no ADB or DIAG
function.  The debug composition `901D` exists in
`/sbin/usb/compositions/901D` and explicitly does:

```sh
echo 901D > /sys/class/android_usb/android$num/idProduct
echo 05C6 > /sys/class/android_usb/android$num/idVendor
echo diag > /sys/class/android_usb/android0/f_diag/clients
echo diag,adb > /sys/class/android_usb/android$num/functions
echo 1 > /sys/class/android_usb/android$num/enable
/etc/init.d/adbd start
```

So after the WebUI USB-debug option and a reboot, the router should enumerate
over its USB device port as Qualcomm VID:PID `05c6:901d`, exposing both a
Qualcomm diagnostic function and ADB.  Check on Linux with `lsusb` and
`adb devices`; the diagnostic port normally appears through `qcserial` as one of
`/dev/ttyUSB*`.  On Windows, install the Qualcomm HS-USB diagnostics driver and
look for the new COM port in Device Manager.  The exact `/dev/ttyUSBn` number
depends on other serial devices and is not fixed by the dump.

If you already have a root shell and prefer to do the switch manually, the
safest way is the script's interactive menu:

```sh
/sbin/usb/usb_composition
# choose 901D, HSIC n, persistent y, immediate y
```

The equivalent non-interactive invocation, following the argument order parsed
by the script, is:

```sh
# persistent immediate switch, USB side only: DIAG + ADB
/sbin/usb/usb_composition 901D n y y n
```

The script usage is `usb_composition [PID] [HSIC y/n] [PERSISTENT y/n]
[IMMEDIATE y/n] [FROM_ADBD y/n]`.  It updates
`/sbin/usb/boot_hsusb_composition` and writes the selection to
`/sbin/usb/compositions/hsusb_next`.  Because the recovered script text itself
has some damaged characters, verify the link with
`readlink /sbin/usb/boot_hsusb_composition` before relying on persistence.
Composition `9059` is an alternative that
carries `diag,adb` plus RNDIS/ECM networking; `901D` is the dedicated debug
composition and what the system manager references for the debug port switch.
Both `901D` and `9059` were recovered from the rootfs and are included in the
evidence bundle.

If ADB reports `unauthorized`, ADB's key store is separate from the root-login
password; accept the host key from the router side or use the telnet shell to
restart adbd with the desired authorization configuration.

## Serial-console fallback

`/etc/inittab` contains a getty on the kernel serial port:

```text
ttyHSL0 115200 console
```

That is a 115200-baud UART console independent of USB and telnet.  It still
requires a login unless the ROOT blank-password debug flag has been enabled.

## Dump/extraction notes

The raw image is 512 MiB.  The Qualcomm SMEM partition table was taken from the
MIBIB partition at dump offset `0x281000`.  Its entries are 256 KiB blocks:
25 partitions cover all 2048 blocks.  The table has malformed length fields at
`0:tinyfs` and `0:system`; their real extents are bounded by the next partition
starts and are 40 and 560 blocks respectively.  `tinyfs` is 10 MiB of `0xff`.

All 25 raw slices were extracted afresh to
`E:\nec research\extracted\partitions` with SHA-256 manifests.  The supplied
partial exports match the raw dump for several partitions, but the supplied
EFS2, TZ, aboot, boot and modem files differ from the raw slices by 1, 1, 3, 27
and 86 bytes respectively; the dump was treated as the source of truth.

`system` and `system2` are 65 MiB UBI containers (PEB 0x40000, LEB 0x3e000,
516 LEBs).  Many PEBs are erased or damaged.  A large fraction of large file
data nodes fail CRC, characteristic of page-level read errors in this dump.
The metadata was therefore carved by scanning every LEB for UBIFS nodes with a
valid CRC and building the inode/dentry tree.  File data was then assembled
from the newest structurally valid data node per inode/block, accepting damaged
CRC payloads so the content is still browsable.

Extraction totals:

| Slot | Carved manifest entries | Bytes written | Entries with all blocks CRC-valid |
|---|---:|---:|---:|
| system | 4,306 | 57,726,572 | 90 |
| system2 | 4,755 | 69,955,644 | 85 |

The extracted trees are forensic/best-effort views, not mountable filesystems
and not guaranteed byte-perfect.  Entries include regular files, symlink
descriptors and special-device descriptors.  Unresolved paths remain under
`_unresolved/inode_XXXXX.bin`.  See `extracted_content/file_manifest.csv` for
per-entry inode, mode and CRC status.

## Research artifacts

- `extracted_content/system/` and `extracted_content/system2/` - carved content.
- `extracted_content/file_manifest.csv` - per-file manifest.
- `evidence/` - the access-control scripts and binaries named in this report.
- `analysis/bin/dbgsys.cgi` and `evidence/dbgsys.cgi` - recovered debug handler.
- `analysis/dbgsys_disasm.txt` - ARM disassembly used to recover the request logic.
- `E:\nec research\extracted\manifest.csv` - 25 raw partition slices and hashes.
- `E:\nec research\extracted\ubifs_raw\` - reconstructed UBIFS images used for carving.

Public CVE context: NEC Aterm hidden functionality to enable telnet over the
network is tracked as [CVE-2026-4621](https://www.cve.org/CVERecord?id=CVE-2026-4621),
with the broader Aterm advisory at
[JVN#89339669](https://jvn.jp/jp/JVN89339669/).  The specific route and flags
above come from this MR05LN dump, not from the generic advisory text.

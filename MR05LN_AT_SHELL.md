# Sending AT commands from the MR05LN shell

## Interface

The MR05LN is an MDM9640-based router.  The extracted `qti_ppp` SMD transport
for this firmware opens `/dev/smd8` for AT traffic (`qti_smd_tty_file_open`,
string `Open SMD TTY file to receive AT commands from modem`).  That is the
first AT channel to use from the router's root/telnet shell.

Use the `smd8` character device directly; do not use `/dev/smdcntl0` or
`/dev/smdcntl8`, which are QMI data transports.

## First check what the running kernel created

```sh
ls -l /dev/smd* /dev/ttyUSB* /dev/ttyGS* /dev/at* 2>/dev/null
cat /proc/tty/drivers
ps | grep -E 'qti_ppp|pppd|atfwd'
```

`/dev/smd8` is the channel indicated by the dump.  If it is absent on your live
unit, try the other nodes reported by `ls` (commonly `/dev/smd7`, `/dev/smd0`,
or a USB-serial/GS node when a serial USB composition is active).  Set
`AT_DEV` in the helper below to select one without editing the function.

## One-shot AT command helper

Run this in the router shell (telnet or ADB shell).  It opens the device once
read/write, so the write and read use the same SMD channel:

```sh
atcmd() {
    dev="${AT_DEV:-/dev/smd8}"
    exec 3<>"$dev" || return 1
    stty -echo raw 115200 <&3 2>/dev/null
    printf '%s\r' "$*" >&3
    timeout -t 2 cat <&3
    exec 3<&-
    exec 3>&-
}
```

Then:

```sh
atcmd AT
atcmd ATI
atcmd 'AT+CGSN'
atcmd 'AT+CIMI'
atcmd 'AT+CPIN?'
atcmd 'AT+CSQ'
atcmd 'AT+COPS?'
```

Typical healthy output ends in `OK`.  `ERROR`, `+CME ERROR`, silence, or only
garbage means the channel is wrong, busy, or the modem is in a state where it
does not accept that command.

For a different node:

```sh
AT_DEV=/dev/smd7 atcmd ATI
```

## Direct form without a helper

```sh
exec 3<>/dev/smd8
stty -echo raw 115200 <&3 2>/dev/null
printf 'ATI\r' >&3
timeout 2 cat <&3
exec 3<&-
exec 3>&-
```

`timeout` is BusyBox 1.20.2 on this unit, so its syntax is `timeout -t SECS
PROG` (not GNU `timeout SECONDS PROG`).  Opening with
`exec 3<>` keeps the same modem channel open for both directions.  This matters
for SMD TTYs: opening, writing, closing, then opening separate `readlink` or
`cat` processes can race with the modem or with the process that already owns
the port.

## If there is no reply

1. Make sure the modem is up and `atfwd_daemon` / `qti` / `qmuxd` are in the
   process list.
2. Use `ls -l /dev/smd*` and try each SMD tty in turn with `AT`.
3. Check whether `qti_ppp` or `pppd` already owns `/dev/smd8`.  A second reader
   can steal the response.  Stop the DUN/PPP service temporarily if you need to
   use the port interactively; do not stop it while a dial-up data session is
   active.
4. Keep commands short and end every command with carriage return (`\r`).
   The helper does this automatically.  Do not append `\n` if the modem
   returns `ERROR` on blank commands; `AT\r` is standard.
5. UART1/`ttyHSL0` is a Linux console for the application processor, not the
   modem AT command channel.  Sending `AT` there goes to the console login, not
   to the baseband.

## Relevant dump evidence

- `extracted_content/system2/usr/bin/atfwd_daemon` - AT-forwarding daemon.  It
  is a QMI AT service daemon, not a command-line sender; its strings include
  QMI ATCOP messages and `+CFUN`/`$QCPWRDN` handling.
- `extracted_content/system/etc/init.d/atfwd_daemon` - starts the daemon with
  `start-stop-daemon -S -b -a /usr/bin/atfwd_daemon`.
- `analysis/grep_at_interfaces.txt` and `analysis/grep_smd8.txt` - dump search
  results showing the `/dev/smd8` reference in the `qti_ppp_smd_tty` code and
  the QMI `/dev/smdcntl*` transports.
- `analysis/atfwd_daemon_strings.txt` - strings from the AT-forwarding daemon.

## Safety

AT commands can change radio, SIM, network, or power state.  Start with the
read-only identity and signal commands above.  Avoid `AT+CFUN=0/1/4`,
`AT+QCPWRDN`, and any command you have not checked against the modem's 3GPP or
Qualcomm command set while the router is your working uplink.

#!/usr/bin/env python3
"""Automated NEC MR05LN IMEI repair: modem NV plus both mtd9 factory copies.

Run through RepairNECMR05LN.cmd, or directly:
    python mr05ln_imei_repair.py <TARGET_IMEI>

The script connects to the router's root telnet shell, backs up the 1 MiB
factory MTD, writes both factory copies, reboots, synchronizes NV from the
corrected factory value with imeflush, reboots again, and verifies everything.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import os
from pathlib import Path
import re
import sys
import time
import uuid

try:
    import telnetlib
except ImportError as exc:  # Python 3.13+ removed telnetlib
    raise SystemExit("Python 3.9-3.12 is required (telnetlib is missing).") from exc

HERE = Path(__file__).resolve().parent
DEFAULT_HOST = "192.168.179.1"
DEFAULT_USER = "root"
DEFAULT_PASSWORD = "root"

FACTORY_MTD = "/dev/mtd9"
FACTORY_BLOCK = "/dev/mtdblock9"
FACTORY_SIZE = 0x100000
ERASE_BLOCK = 0x40000
COPY1_OFFSET = 0x124
COPY2_OFFSET = 0x80124
FIELD_LEN = 16  # 15 ASCII digits + NUL


class RepairError(RuntimeError):
    pass


def luhn_check(imei: str) -> bool:
    if not re.fullmatch(r"\d{15}", imei):
        return False
    digits = [int(ch) for ch in imei]
    total = 0
    parity = 0
    for digit in reversed(digits):
        if parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
        parity ^= 1
    return total % 10 == 0


def factory_raw_imei(full_imei: str) -> bytes:
    """The vendor field stores the 14-digit body and a literal trailing zero."""
    return full_imei[:14].encode("ascii") + b"0"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Reporter:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = path.open("w", encoding="utf-8", newline="\n")
        self._write("MR05LN IMEI repair log\n" + "=" * 78 + "\n")

    def _write(self, text: str):
        self._fh.write(text)
        self._fh.flush()

    def info(self, text: str = ""):
        for line in str(text).splitlines() or [""]:
            stamped = f"[{time.strftime('%H:%M:%S')}] {line}"
            print(stamped, flush=True)
            self._write(stamped + "\n")

    def close(self):
        self._fh.close()


class Router:
    def __init__(self, host: str, user: str, password: str, report: Reporter):
        self.host = host
        self.user = user
        self.password = password
        self.report = report
        self.tn = None
        self.last_rc = None

    def _log_raw(self, label: str, text: str):
        self.report._write("\n--- " + label + " ---\n" + text + "\n")

    def _connect_once(self, timeout: float = 8.0):
        tn = telnetlib.Telnet(self.host, 23, timeout=timeout)
        idx, match, data = tn.expect([b"login: ", b"Password: ", b"# ", b"$ "], 12)
        if idx < 0:
            tn.close()
            raise RepairError("Router did not give a login prompt: " + repr(data[-200:]))
        if idx == 0:
            # Saw "login:" first. Send the username and classify the next prompt
            # by its index: 0=Password, 1/2=shell prompt, 3=Login incorrect.
            tn.write((self.user + "\n").encode("ascii"))
            idx, match, data = tn.expect([b"Password: ", b"# ", b"$ ", b"Login incorrect"], 8)
            if idx == 0:
                tn.write((self.password + "\n").encode("ascii"))
                idx, match, data = tn.expect([b"# ", b"$ ", b"Login incorrect"], 10)
                if idx not in (0, 1):
                    tn.close()
                    raise RepairError("Router root login failed: " + repr(data[-300:]))
            elif idx not in (1, 2):
                tn.close()
                raise RepairError("Router root login failed: " + repr(data[-300:]))
        elif idx == 1:
            # The router asked for a password without a username prompt.
            tn.write((self.password + "\n").encode("ascii"))
            idx, match, data = tn.expect([b"# ", b"$ ", b"Login incorrect"], 10)
            if idx not in (0, 1):
                tn.close()
                raise RepairError("Router root login failed: " + repr(data[-300:]))
        elif idx not in (2, 3):
            tn.close()
            raise RepairError("Router root login failed: " + repr(data[-300:]))
        tn.write(b"export TERM=dumb PAGER=cat\n")
        time.sleep(0.1)
        try:
            tn.read_very_eager()
        except EOFError:
            pass
        return tn

    def open(self, timeout: float = 30.0):
        deadline = time.time() + timeout
        last_error = None
        while time.time() < deadline:
            try:
                self.tn = self._connect_once()
                return
            except Exception as exc:
                last_error = exc
                time.sleep(2)
        raise RepairError(f"Cannot connect/login to router {self.host}: {last_error}")

    def close(self):
        if self.tn is not None:
            try:
                self.tn.close()
            except Exception:
                pass
            self.tn = None

    @staticmethod
    def _decode(data: bytes) -> str:
        text = data.decode("utf-8", "replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return "".join(ch if ch in "\n\t" or 32 <= ord(ch) < 127 else "." for ch in text)

    def run(self, command: str, timeout: float = 25.0, label: str | None = None) -> str:
        if self.tn is None:
            raise RepairError("Not connected")
        tag = uuid.uuid4().hex[:12]
        marker = f"__MR05_DONE_{tag}__"
        self.tn.write(("{\n" + command + "\n} 2>&1\n").encode("utf-8"))
        self.tn.write(
            ("rc=$?; printf '__MR05_RC_%s__%d__\\n' " + tag + ' "$rc"; '
             "printf '__MR05_DONE_%s__\\n' " + tag + "\n").encode("ascii")
        )
        try:
            data = self.tn.read_until(marker.encode("ascii"), timeout)
        except EOFError as exc:
            self.tn = None
            raise RepairError("Telnet connection closed while running: " + command) from exc
        if marker.encode("ascii") not in data:
            try:
                self.tn.close()
            except Exception:
                pass
            self.tn = None
            raise RepairError(f"Timed out waiting for router command output: {command}")
        text = self._decode(data).split(marker, 1)[0]
        rc_match = re.search(r"__MR05_RC_" + re.escape(tag) + r"__(\d+)__", text)
        self.last_rc = int(rc_match.group(1)) if rc_match else None
        if label is not None:
            self._log_raw(label, text)
        return text

    def backup_factory(self) -> bytes:
        out = self.run(
            f"dd if={FACTORY_MTD} bs=4096 2>/dev/null | base64 | sed 's/^/B64:/'",
            timeout=120,
        )
        chunks = []
        for line in out.splitlines():
            if line.startswith("B64:"):
                chunks.append(line[4:].strip())
        try:
            data = base64.b64decode("".join(chunks), validate=True)
        except Exception as exc:
            raise RepairError(f"Invalid factory backup data: {exc}") from exc
        if len(data) != FACTORY_SIZE:
            raise RepairError(f"Factory backup length is {len(data)}, expected {FACTORY_SIZE}")
        return data

    def mtd_hash(self) -> str:
        out = self.run(f"sha256sum {FACTORY_MTD}", label="raw factory MTD hash")
        match = re.search(r"\b([0-9a-fA-F]{64})\b", out)
        if not match:
            raise RepairError("Could not parse raw factory MTD hash")
        return match.group(1).lower()

    def factory_imei(self) -> str:
        out = self.run("/usr/sbin/pfmgshow imei", label="pfmgshow factory IMEI")
        values = re.findall(r"\b\d{15}\b", out)
        if len(values) != 1:
            raise RepairError(f"Could not parse factory IMEI from pfmgshow; values={values!r}")
        return values[0]

    def nv_imei(self) -> str:
        out = self.run("/usr/sbin/uqdiagcmd imeiread c", label="uqdiagcmd NV IMEI")
        match = re.search(r"IMEI\s*=\s*(\d{15})", out)
        if not match:
            raise RepairError("Could not parse NV IMEI from uqdiagcmd")
        return match.group(1)

    def uptime(self) -> float:
        out = self.run("cat /proc/uptime", label="uptime")
        match = re.search(r"(?m)^\s*(\d+\.\d+)\s+\d+\.\d+\s*$", out)
        if not match:
            raise RepairError("Could not parse uptime")
        return float(match.group(1))

    def reboot_and_wait(self, boot_timeout: float = 180.0):
        self.report.info(f"Rebooting router {self.host} and waiting for telnet to return...")
        if self.tn is None:
            raise RepairError("Not connected for reboot")
        self.tn.write(b"sync; reboot\n")
        time.sleep(2)
        try:
            self._log_raw("reboot output", self._decode(self.tn.read_very_eager()))
        except Exception:
            pass
        self.close()
        # Give the running system time to go down so we do not reconnect to the
        # old session before shutdown.
        time.sleep(12)
        self.open(timeout=boot_timeout)
        up = self.uptime()
        self.report.info(f"Router is back; uptime={up:.2f} seconds")
        if up > 300:
            raise RepairError("Router reconnected but uptime does not look like a fresh boot")
        return up


def validate_backup_image(backup: bytes):
    if backup[:4] != b"heav" or backup[0x80000:0x80004] != b"heav":
        raise RepairError("Unexpected factory MTD layout: missing 'heav' magic in either copy")


def patch_image(backup: bytes, raw_value: bytes) -> bytes:
    patched = bytearray(backup)
    for offset in (COPY1_OFFSET, COPY2_OFFSET):
        patched[offset:offset + FIELD_LEN] = raw_value + b"\0"
    return bytes(patched)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="NEC MR05LN automatic IMEI repair")
    parser.add_argument("imei", nargs="?", help="full 15-digit IMEI")
    parser.add_argument("--host", default=os.environ.get("ROUTER_IP", DEFAULT_HOST))
    parser.add_argument("--user", default=os.environ.get("ROUTER_USER", DEFAULT_USER))
    parser.add_argument("--password", default=os.environ.get("ROUTER_PASSWORD", DEFAULT_PASSWORD))
    parser.add_argument("--force-factory", action="store_true",
                        help="rewrite factory even if it already equals the target")
    parser.add_argument("--no-final-reboot", action="store_true",
                        help="skip the final persistence reboot (for lab debugging)")
    args = parser.parse_args(argv)

    imei = (args.imei or input("Enter the 15-digit IMEI: ")).strip()
    if not re.fullmatch(r"\d{15}", imei):
        print("ERROR: IMEI must contain exactly 15 digits.", file=sys.stderr)
        return 2
    if not luhn_check(imei):
        print("ERROR: IMEI check digit is not valid (Luhn test failed).", file=sys.stderr)
        return 2
    raw_value = factory_raw_imei(imei)

    stamp = time.strftime("%Y%m%d_%H%M%S")
    logdir = HERE / "logs"
    backupdir = HERE / "backups"
    logdir.mkdir(exist_ok=True)
    backupdir.mkdir(exist_ok=True)
    report = Reporter(logdir / f"imei_repair_{stamp}.log")
    report.info("NEC MR05LN automatic IMEI repair")
    report.info(f"Requested full IMEI: {imei}")
    report.info(f"Factory raw value (14 digits + trailing 0): {raw_value.decode('ascii')}")

    router = Router(args.host, args.user, args.password, report)
    success = False
    try:
        router.open(timeout=30)
        identity = router.run("uname -n; cat /proc/version", label="router identity")
        if "mdm9640-perf" not in identity or "3.10.49" not in identity:
            raise RepairError("Connected host does not look like the expected MR05LN/router firmware")
        missing = router.run(
            "for p in /usr/sbin/uqdiagcmd /usr/sbin/pfmgshow /dev/mtd9 /dev/mtdblock9; do "
            "test -e \"$p\" || exit 1; done",
            timeout=10,
            label="required paths check",
        )
        if router.last_rc != 0:
            raise RepairError("One or more required router paths are missing: " + missing)
        report.info("Connected as root; expected router and MTD devices are present.")

        backup = router.backup_factory()
        validate_backup_image(backup)
        backup_sha = sha256_bytes(backup)
        backup_path = backupdir / f"factory_mtd9_before_{stamp}.bin"
        backup_path.write_bytes(backup)
        report.info(f"Factory backup saved: {backup_path}")
        report.info(f"Factory backup SHA-256: {backup_sha}")
        live_hash = router.mtd_hash()
        if live_hash != backup_sha:
            raise RepairError("Factory MTD changed while backing it up; aborting before any write")

        old_values = []
        for label, offset in (("copy1", COPY1_OFFSET), ("copy2", COPY2_OFFSET)):
            value = backup[offset:offset + 15].decode("ascii", "replace")
            old_values.append(value)
            report.info(f"Factory {label} IMEI before repair: {value}")

        patched = patch_image(backup, raw_value)
        patched_sha = sha256_bytes(patched)
        patched_path = backupdir / f"factory_mtd9_expected_{stamp}.bin"
        patched_path.write_bytes(patched)
        report.info(f"Expected patched MTD SHA-256: {patched_sha}")

        force = args.force_factory or os.environ.get("MR05LN_FORCE_FACTORY_WRITE") == "1"
        write_needed = force or any(value.encode("ascii") != raw_value for value in old_values)
        if write_needed:
            report.info("Preparing patched factory erase blocks in router RAM...")
            prep = router.run(
                "rm -f /tmp/mr05ln_f0.bin /tmp/mr05ln_f2.bin\n"
                f"dd if={FACTORY_MTD} of=/tmp/mr05ln_f0.bin bs=4096 count=64 2>/dev/null\n"
                f"dd if={FACTORY_MTD} of=/tmp/mr05ln_f2.bin bs=4096 skip=128 count=64 2>/dev/null\n"
                "printf '%s\\000' '" + raw_value.decode("ascii") + "' | dd of=/tmp/mr05ln_f0.bin bs=1 seek=292 conv=notrunc 2>/dev/null\n"
                "printf '%s\\000' '" + raw_value.decode("ascii") + "' | dd of=/tmp/mr05ln_f2.bin bs=1 seek=292 conv=notrunc 2>/dev/null\n"
                "sha256sum /tmp/mr05ln_f0.bin /tmp/mr05ln_f2.bin",
                timeout=40,
                label="prepare patched factory blocks",
            )
            block0_sha = sha256_bytes(patched[:ERASE_BLOCK])
            block2_sha = sha256_bytes(patched[0x80000:0xC0000])
            hashes = [m.group(1).lower() for m in re.finditer(r"\b([0-9a-fA-F]{64})\b", prep)]
            if hashes[:2] != [block0_sha, block2_sha]:
                raise RepairError(f"Patched block hash mismatch; aborting before NAND write: {hashes[:2]}")
            report.info("Patched block hashes verified.")

            report.info("Writing factory copy 1 to NAND...")
            w1 = router.run(
                f"dd if=/tmp/mr05ln_f0.bin of={FACTORY_BLOCK} bs=4096 count=64 conv=fsync\n"
                "sync\n" + f"sha256sum {FACTORY_MTD}",
                timeout=60,
                label="write factory copy 1",
            )
            expected_after1 = sha256_bytes(patched[:ERASE_BLOCK] + backup[ERASE_BLOCK:])
            got = re.search(r"\b([0-9a-fA-F]{64})\b", w1)
            if not got or got.group(1).lower() != expected_after1:
                raise RepairError("Raw MTD hash mismatch after copy 1 write; stopping before copy 2")
            report.info("Factory copy 1 verified by raw MTD hash.")

            report.info("Writing factory copy 2 to NAND...")
            w2 = router.run(
                f"dd if=/tmp/mr05ln_f2.bin of={FACTORY_BLOCK} bs=4096 seek=128 count=64 conv=notrunc,fsync\n"
                "sync\n" + f"sha256sum {FACTORY_MTD}",
                timeout=60,
                label="write factory copy 2",
            )
            got = re.search(r"\b([0-9a-fA-F]{64})\b", w2)
            if not got or got.group(1).lower() != patched_sha:
                raise RepairError("Raw MTD hash mismatch after copy 2 write")
            report.info("Both factory copies written and verified by full raw MTD hash.")
            router.reboot_and_wait()
        else:
            report.info("Factory already contains the requested raw value; skipping NAND write.")

        factory_now = router.factory_imei()
        report.info(f"Factory IMEI after write/reboot: {factory_now}")
        if factory_now != raw_value.decode("ascii"):
            raise RepairError("Factory readback does not equal requested raw IMEI")

        report.info("Synchronizing NV from the corrected factory record with imeflush wait...")
        flush1 = router.run("/usr/sbin/uqdiagcmd imeiflush wait", timeout=90, label="imeiflush wait (sync)")
        low = flush1.lower()
        if "imei write success" not in low and "already been writ" not in low:
            raise RepairError("Unexpected imeflush output")
        nv_now = router.nv_imei()
        report.info(f"NV IMEI after imeflush: {nv_now}")
        if nv_now != imei:
            raise RepairError("NV readback does not equal the requested full IMEI")

        flush2 = router.run("/usr/sbin/uqdiagcmd imeiflush wait", timeout=90, label="imeiflush wait (confirm equal)")
        if "already been writ" not in flush2.lower():
            raise RepairError("Second imeflush did not report that the IMEI is already written")
        if router.nv_imei() != imei:
            raise RepairError("NV changed unexpectedly on the confirming imeflush")

        if not args.no_final_reboot:
            router.reboot_and_wait()

        up = router.uptime()
        final_factory = router.factory_imei()
        final_nv = router.nv_imei()
        final_hash = router.mtd_hash()
        confirm = router.run("/usr/sbin/uqdiagcmd imeiflush wait", timeout=90, label="final imeflush wait")
        report.info(f"FINAL factory IMEI: {final_factory}")
        report.info(f"FINAL NV IMEI:      {final_nv}")
        report.info(f"FINAL MTD SHA-256:  {final_hash}")
        if final_factory != raw_value.decode("ascii"):
            raise RepairError("Final factory IMEI verification failed")
        if final_nv != imei:
            raise RepairError("Final NV IMEI verification failed")
        if final_hash != patched_sha:
            raise RepairError("Final raw MTD hash verification failed")
        if "already been writ" not in confirm.lower():
            raise RepairError("Final imeflush did not report already written")
        if router.nv_imei() != imei:
            raise RepairError("Final NV value changed after confirming imeflush")

        report.info("")
        report.info("SUCCESS")
        report.info(f"Full IMEI (vendor CLI): {imei}")
        report.info(f"Factory raw IMEI field: {raw_value.decode('ascii')}")
        report.info(f"Uptime after final reboot: {up:.2f} seconds")
        report.info(f"Log file: {report.path}")
        report.info(f"Pre-write factory backup: {backup_path}")
        success = True
        return 0
    except Exception as exc:
        report.info("")
        report.info(f"FAILED: {exc}")
        report.info("No final success was recorded. Inspect the saved factory backup and the log.")
        return 3
    finally:
        router.close()
        report.close()


if __name__ == "__main__":
    sys.exit(main())

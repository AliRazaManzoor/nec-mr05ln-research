#!/bin/sh
# NEC MR05LN WebUI IMEI repair worker (2026-12-22.2).
#
# Runs as root on the real router root filesystem (not in the mini_httpd
# chroot). The CGI starts mode "start". Modes "after_factory" and "after_final"
# are started by /etc/imei_webui/boot.sh after the two planned reboots.
# Factory records are located dynamically at the start of any 256 KiB erase
# block in mtd9. This supports both the normal layout (offsets 0/524288) and
# the observed one-block-rotated layout (offsets 262144/786432).

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
BB=/bin/busybox
UQ=/usr/sbin/uqdiagcmd
PFMG=/usr/sbin/pfmgshow
BASE=/etc/imei_webui
JOB=$BASE/job
STATE=$JOB/state
MSG=$JOB/message
LOG=$JOB/log
LOCK=$BASE/lock
FACTORY=/dev/mtd9
FACTORY_BLOCK=/dev/mtdblock9
umask 077
cd / || exit 1

log() {
    $BB printf '[%s] %s\n' "$($BB date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"
}

set_state() {
    $BB printf '%s\n' "$1" > "$STATE.tmp" || return 1
    $BB mv -f "$STATE.tmp" "$STATE" || return 1
    $BB sync
}

set_message() {
    $BB printf '%s' "$*" | $BB tr '\r\n' '  ' > "$MSG.tmp" || return 1
    $BB mv -f "$MSG.tmp" "$MSG"
}

current_state() {
    $BB cat "$STATE" 2>/dev/null | $BB tr -d '\r\n'
}

fail() {
    log "ERROR: $*"
    set_message "Repair failed: $*"
    set_state FAILED
    $BB rm -rf "$LOCK"
    exit 1
}

sha_file() {
    $BB sha256sum "$1" 2>/dev/null | $BB awk '{print $1}'
}

valid_luhn() {
    $BB printf '%s\n' "$1" | $BB awk '{
        if (length($0) != 15 || $0 !~ /^[0-9]+$/) exit 1;
        s = 0;
        for (i = 15; i >= 1; i--) {
            d = substr($0, i, 1) + 0;
            if ((15 - i) % 2 == 1) {
                d = d * 2;
                if (d > 9) d = d - 9;
            }
            s = s + d;
        }
        exit(s % 10 != 0);
    }'
}

validate_imei() {
    case "$1" in
        ''|*[!0-9]*) return 1 ;;
    esac
    [ "${#1}" -eq 15 ] || return 1
    valid_luhn "$1"
}

get_factory() {
    "$PFMG" imei 2>&1 | $BB tr -cd '0-9\n' | \
        $BB grep -E '^[0-9]{15}$' | $BB tail -n 1
}

get_nv() {
    # This vendor CLI writes its "IMEI = ..." result on stderr.
    "$UQ" imeiread c 2>&1 | $BB tr -cd '0-9\n' | \
        $BB grep -E '^[0-9]{15}$' | $BB tail -n 1
}

flush_is_good() {
    case "$1" in
        *"imei write success"*|*"already been writ"*) return 0 ;;
    esac
    return 1
}

patch_field() {
    # $1=file, $2=offset. IMEI raw value is 14 digits plus literal trailing 0.
    $BB printf '%s\000' "$RAW" | $BB dd of="$1" bs=1 seek="$2" conv=notrunc 2>/dev/null
}

load_job() {
    [ -d "$JOB" ] || fail "Job directory is missing"
    IMEI=$($BB cat "$JOB/imei" 2>/dev/null | $BB tr -d '\r\n')
    RAW="${IMEI%?}0"
    validate_imei "$IMEI" || fail "Stored IMEI is invalid"
    case "$RAW" in
        [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]0) ;;
        *) fail "Could not derive the raw factory value" ;;
    esac
}

reboot_for_state() {
    # $1=message to expose while the reboot is happening
    set_message "$1"
    log "Requesting reboot; uptime=$($BB cut -d' ' -f1 /proc/uptime)"
    $BB sync
    $BB sleep 2
    /sbin/reboot
    # Normally we do not get here. If reboot could not execute, leave the
    # waiting state in place so that manual intervention is possible.
    $BB sleep 5
    exit 0
}

do_flush_and_reboot() {
    set_state FLUSHING || fail "Could not persist flush state"
    set_message "Synchronizing modem NV from the corrected factory record..."
    log "Running uqdiagcmd imeiflush wait..."
    local out rc low
    out=$($BB timeout -t 100 "$UQ" imeiflush wait 2>&1)
    rc=$?
    log "First imeiflush rc=$rc output=$($BB printf '%s' "$out" | $BB tr '\r\n' '|')"
    low=$($BB printf '%s' "$out" | $BB tr 'A-Z' 'a-z')
    flush_is_good "$low" || fail "Modem flush did not report success (rc=$rc)"

    local nv i
    i=0
    nv=""
    while [ "$i" -lt 30 ]; do
        nv=$(get_nv)
        [ "$nv" = "$IMEI" ] && break
        $BB sleep 1
        i=$((i + 1))
    done
    [ "$nv" = "$IMEI" ] || fail "NV IMEI readback does not match the requested IMEI after flush"
    log "NV IMEI after first flush: $nv"

    log "Running confirming imeiflush (expecting already written)..."
    out=$($BB timeout -t 100 "$UQ" imeiflush wait 2>&1)
    rc=$?
    log "Second imeiflush rc=$rc output=$($BB printf '%s' "$out" | $BB tr '\r\n' '|')"
    low=$($BB printf '%s' "$out" | $BB tr 'A-Z' 'a-z')
    case "$low" in
        *"already been writ"*) ;;
        *) fail "Confirming modem flush did not report already written (rc=$rc)" ;;
    esac
    nv=$(get_nv)
    [ "$nv" = "$IMEI" ] || fail "NV IMEI changed unexpectedly during confirming flush"

    set_state WAIT_FINAL || fail "Could not persist final reboot state"
    log "NV synchronized and verified before final reboot: $nv"
    reboot_for_state "Modem NV updated. Rebooting for final verification..."
}

do_start() {
    [ "$(current_state)" = "WRITING" ] || fail "Unexpected initial job state"
    load_job
    log "=== IMEI repair job started ==="
    log "Requested IMEI: $IMEI"
    log "Factory raw target: $RAW"

    local p
    for p in "$UQ" "$PFMG" "$FACTORY" "$FACTORY_BLOCK"; do
        [ -e "$p" ] || fail "Required device path is missing: $p"
    done

    set_message "Backing up the factory record..."
    log "Backing up full /dev/mtd9 to job/backup.bin"
    $BB dd if="$FACTORY" of="$JOB/backup.bin" bs=4096 count=256 2>/dev/null || \
        fail "Could not read the factory MTD"
    local size
    size=$($BB stat -c %s "$JOB/backup.bin" 2>/dev/null)
    [ "$size" = "1048576" ] || fail "Factory backup size is not 1048576 bytes"
    local backup_sha live_sha
    backup_sha=$(sha_file "$JOB/backup.bin")
    live_sha=$(sha_file "$FACTORY")
    [ -n "$backup_sha" ] && [ "$backup_sha" = "$live_sha" ] || \
        fail "Factory MTD changed while it was being backed up"
    log "Factory backup SHA-256: $backup_sha"

    local rec1 rec2 n slot off magic
    rec1=0
    rec2=0
    n=0
    for slot in 0 1 2 3; do
        off=$((slot * 262144))
        magic=$($BB dd if="$JOB/backup.bin" bs=1 skip="$off" count=4 2>/dev/null)
        if [ "$magic" = "heav" ]; then
            n=$((n + 1))
            if [ "$n" -eq 1 ]; then
                rec1=$off
            else
                rec2=$off
            fi
        fi
    done
    [ "$n" -eq 2 ] || \
        fail "Factory MTD layout is unexpected (expected two heav records, found $n)"
    log "Factory record offsets in mtd9: $rec1 and $rec2"

    local old1 old2
    old1=$($BB dd if="$JOB/backup.bin" bs=1 skip=$((rec1 + 292)) count=15 2>/dev/null)
    old2=$($BB dd if="$JOB/backup.bin" bs=1 skip=$((rec2 + 292)) count=15 2>/dev/null)
    log "Factory copy 1 raw value before repair: $old1"
    log "Factory copy 2 raw value before repair: $old2"

    local write_needed force
    write_needed=0
    force=0
    if [ -f "$BASE/test_force_write" ]; then
        force=1
        log "Internal test_force_write flag is present"
    fi
    if [ "$force" = "1" ] || [ "$old1" != "$RAW" ] || [ "$old2" != "$RAW" ]; then
        write_needed=1
    fi

    if [ "$write_needed" = "0" ]; then
        local nvnow
        nvnow=$(get_nv)
        log "Both factory copies already contain the requested raw value"
        log "Current NV IMEI: ${nvnow:-<unavailable>}"
        if [ "$nvnow" = "$IMEI" ]; then
            set_message "Requested IMEI is already active. Confirming modem state..."
            local out low
            out=$($BB timeout -t 100 "$UQ" imeiflush wait 2>&1)
            low=$($BB printf '%s' "$out" | $BB tr 'A-Z' 'a-z')
            log "Existing-state imeiflush output=$($BB printf '%s' "$out" | $BB tr '\r\n' '|')"
            flush_is_good "$low" || fail "Existing IMEI could not be confirmed by imeiflush"
            [ "$(get_nv)" = "$IMEI" ] || fail "Existing NV IMEI changed during confirmation"
            set_message "No change was needed: both factory copies and modem NV already match the requested IMEI."
            log "SUCCESS (no changes needed): $IMEI"
            set_state SUCCESS || fail "Could not persist success state"
            $BB rm -rf "$LOCK"
            exit 0
        fi
        log "Factory record already matches, but NV differs; synchronizing NV"
        do_flush_and_reboot
        exit 0
    fi

    set_message "Preparing patched factory blocks..."
    log "Preparing expected image and the two patched erase blocks in router RAM"
    $BB cp "$JOB/backup.bin" "$JOB/expected.bin" || fail "Could not copy backup for expected image"
    local seek1 seek2
    seek1=$((rec1 / 4096))
    seek2=$((rec2 / 4096))
    $BB dd if="$JOB/backup.bin" of="$JOB/block0.bin" bs=4096 skip="$seek1" count=64 2>/dev/null || \
        fail "Could not prepare factory block 1"
    $BB dd if="$JOB/backup.bin" of="$JOB/block2.bin" bs=4096 skip="$seek2" count=64 2>/dev/null || \
        fail "Could not prepare factory block 2"

    patch_field "$JOB/block0.bin" 292 || fail "Could not patch factory block 1"
    patch_field "$JOB/block2.bin" 292 || fail "Could not patch factory block 2"
    patch_field "$JOB/expected.bin" $((rec1 + 292)) || fail "Could not patch expected copy 1"
    patch_field "$JOB/expected.bin" $((rec2 + 292)) || fail "Could not patch expected copy 2"

    local expected_sha block0_sha block2_sha
    expected_sha=$(sha_file "$JOB/expected.bin")
    block0_sha=$(sha_file "$JOB/block0.bin")
    block2_sha=$(sha_file "$JOB/block2.bin")
    [ -n "$expected_sha" ] && [ -n "$block0_sha" ] && [ -n "$block2_sha" ] || \
        fail "Could not hash prepared factory images"
    $BB printf '%s\n' "$expected_sha" > "$JOB/expected.sha256"
    log "Expected full MTD SHA-256: $expected_sha"
    log "Patched block hashes: copy1=$block0_sha copy2=$block2_sha"

    $BB sync
    set_message "Writing factory copy 1 of 2 to NAND..."
    log "Writing factory block 1 to /dev/mtdblock9 (seek=$seek1)"
    $BB dd if="$JOB/block0.bin" of="$FACTORY_BLOCK" bs=4096 seek="$seek1" count=64 conv=fsync 2>/dev/null || \
        fail "NAND write of factory copy 1 failed"
    $BB sync
    local readback0
    readback0=$($BB dd if="$FACTORY" bs=4096 skip="$seek1" count=64 2>/dev/null | $BB sha256sum | $BB awk '{print $1}')
    [ "$readback0" = "$block0_sha" ] || fail "Factory copy 1 readback hash mismatch"
    log "Factory copy 1 readback verified: $readback0"

    set_message "Writing factory copy 2 of 2 to NAND..."
    log "Writing factory block 2 to /dev/mtdblock9 (seek=$seek2)"
    $BB dd if="$JOB/block2.bin" of="$FACTORY_BLOCK" bs=4096 seek="$seek2" count=64 conv=notrunc,fsync 2>/dev/null || \
        fail "NAND write of factory copy 2 failed"
    $BB sync
    local after_sha
    after_sha=$(sha_file "$FACTORY")
    [ "$after_sha" = "$expected_sha" ] || \
        fail "Raw factory MTD hash mismatch after writing both copies"
    log "Both factory copies written; full raw MTD hash verified: $after_sha"

    set_state WAIT_FACTORY || fail "Could not persist factory-reboot state"
    log "Factory write complete. Scheduling factory-record reboot."
    reboot_for_state "Factory record written and verified. Rebooting to apply it..."
}

do_after_factory() {
    local st
    st=$(current_state)
    case "$st" in
        WAIT_FACTORY|FLUSHING) ;;
        *) log "after_factory called in state '$st'; nothing to do"; exit 0 ;;
    esac
    load_job
    local expected_sha
    expected_sha=$($BB cat "$JOB/expected.sha256" 2>/dev/null | $BB tr -d ' \r\n')
    log "=== Worker resumed after factory reboot (state=$st, uptime=$($BB cut -d' ' -f1 /proc/uptime)) ==="
    set_state FLUSHING || fail "Could not persist flushing state"
    set_message "Waiting for the modem to load the corrected factory record..."

    local i fac nv
    i=0
    fac=""
    nv=""
    while [ "$i" -lt 120 ]; do
        fac=$(get_factory)
        nv=$(get_nv)
        if [ "$fac" = "$RAW" ] && [ -n "$nv" ]; then
            break
        fi
        $BB sleep 2
        i=$((i + 1))
    done
    log "After factory reboot: factory=${fac:-<none>} NV=${nv:-<none>} uptime=$($BB cut -d' ' -f1 /proc/uptime)"
    [ "$fac" = "$RAW" ] || fail "Factory readback does not match the requested raw value after reboot"
    [ -n "$nv" ] || fail "Modem NV IMEI is not readable after factory reboot"

    do_flush_and_reboot
    exit 0
}

do_after_final() {
    local st
    st=$(current_state)
    case "$st" in
        WAIT_FINAL) ;;
        *) log "after_final called in state '$st'; nothing to do"; exit 0 ;;
    esac
    load_job
    local expected_sha
    expected_sha=$($BB cat "$JOB/expected.sha256" 2>/dev/null | $BB tr -d ' \r\n')
    [ -n "$expected_sha" ] || fail "Expected factory hash is missing"
    log "=== Worker resumed after final reboot (uptime=$($BB cut -d' ' -f1 /proc/uptime)) ==="
    set_message "Verifying the repaired IMEI after final restart..."

    local i fac nv hash
    i=0
    fac=""
    nv=""
    hash=""
    while [ "$i" -lt 120 ]; do
        fac=$(get_factory)
        nv=$(get_nv)
        hash=$(sha_file "$FACTORY")
        if [ "$fac" = "$RAW" ] && [ "$nv" = "$IMEI" ] && [ "$hash" = "$expected_sha" ]; then
            break
        fi
        $BB sleep 2
        i=$((i + 1))
    done
    log "Final values before confirmation: factory=${fac:-<none>} NV=${nv:-<none>} MTD_SHA256=${hash:-<none>} uptime=$($BB cut -d' ' -f1 /proc/uptime)"
    [ "$fac" = "$RAW" ] || fail "Final factory IMEI verification failed"
    [ "$nv" = "$IMEI" ] || fail "Final modem NV IMEI verification failed"
    [ "$hash" = "$expected_sha" ] || fail "Final raw factory MTD hash verification failed"

    local out rc low
    out=$($BB timeout -t 100 "$UQ" imeiflush wait 2>&1)
    rc=$?
    low=$($BB printf '%s' "$out" | $BB tr 'A-Z' 'a-z')
    log "Final confirming imeiflush rc=$rc output=$($BB printf '%s' "$out" | $BB tr '\r\n' '|')"
    case "$low" in
        *"already been writ"*) ;;
        *) fail "Final modem flush did not report already written (rc=$rc)" ;;
    esac
    [ "$(get_nv)" = "$IMEI" ] || fail "Modem NV changed during final confirmation"
    [ "$(sha_file "$FACTORY")" = "$expected_sha" ] || fail "Factory MTD changed during final confirmation"

    set_message "IMEI repair completed and verified. Factory copies, modem NV, and raw MTD hash all match."
    log "SUCCESS: requested IMEI verified after final reboot"
    log "Final factory raw: $fac"
    log "Final NV IMEI: $nv"
    log "Final factory MTD SHA-256: $hash"
    set_state SUCCESS || fail "Could not persist final success state"
    $BB rm -rf "$LOCK"
    exit 0
}

case "$1" in
    start) do_start ;;
    after_factory) do_after_factory ;;
    after_final) do_after_final ;;
    *) echo "usage: $0 {start|after_factory|after_final}" >&2; exit 2 ;;
esac

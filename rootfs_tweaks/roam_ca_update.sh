#!/bin/sh
# MR05LN rootfs patch 2026-12-22.3
# Runs as root from /etc/necat-startup.sh before /etc/efs_update.sh.
# - enables the global SCM roaming option in the runtime config
# - switches the software-update (auto-version-up) feature to manual-only
# - forces and verifies the modem CA and roaming NV items

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
BB=/bin/busybox
DIAG=/usr/sbin/diagefs
UQIAG=/usr/sbin/uqdiagcmd
CFG=/config/rt_config
TMP=/tmp/mr05_rt_config.$$
LOG=/tmp/roam_ca_update.log

: > "$LOG"
log() {
    $BB printf '[%s] %s\n' "$($BB date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"
}

# On a fresh rootfs boot /tiny/config.har may be absent, so the stock
# config_extract.sh leaves /config/rt_config uncreated. Build it from the
# stock default first; this hook runs before sysmgr/scmgr read the config.
if [ ! -f "$CFG" ]; then
    $BB mkdir -p /config
    for template in /var/volatile/etc/default_rt.config /etc/default_rt.config; do
        if [ -f "$template" ]; then
            $BB cp "$template" "$CFG" || {
                log "ERROR: could not create $CFG from $template"
                exit 1
            }
            $BB chmod 0666 "$CFG"
            log "created $CFG from $template"
            break
        fi
    done
fi
if [ ! -f "$CFG" ]; then
    log "ERROR: $CFG is missing and no default_rt.config template is available"
    exit 1
fi

# Edit the live runtime config. Keep every unrelated line intact.
$BB awk '
BEGIN { in_scm=0; scm_done=0; seen_scm=0; in_avup=0; av_done=0 }
{
    line=$0
    sub(/\r$/, "", line)
    if (in_avup) {
        if (line == "!") {
            if (!av_done) print "  update mode all-manual"
            print line
            in_avup=0
            next
        }
        if (line ~ /^[ \t]*update mode[ \t]+/) {
            if (!av_done) {
                print "  update mode all-manual"
                av_done=1
            }
            next
        }
        print line
        next
    }
    if (line ~ /^auto-version-up[ \t]*$/) {
        print line
        in_avup=1
        av_done=0
        next
    }
    if (line ~ /^scm[ \t]*$/) {
        print line
        in_scm=1
        scm_done=0
        seen_scm=1
        next
    }
    if (in_scm) {
        if (line ~ /^[ \t]+no[ \t]+roaming enable[ \t]*$/) {
            if (!scm_done) {
                print "  roaming enable"
                scm_done=1
            }
            next
        }
        if (line ~ /^[ \t]+roaming enable[ \t]*$/) {
            if (!scm_done) {
                print "  roaming enable"
                scm_done=1
            }
            next
        }
        if (line ~ /^![ \t]*$/) {
            if (!scm_done) {
                print "  roaming enable"
                scm_done=1
            }
            print line
            in_scm=0
            next
        }
    }
    print line
}
END {
    if (in_avup && !av_done) print "  update mode all-manual"
    if (!seen_scm) {
        print "scm"
        print "  roaming enable"
        print "!"
    }
}
' "$CFG" > "$TMP" 2>> "$LOG"

if ! $BB grep -q '^  roaming enable$' "$TMP"; then
    log "ERROR: roaming enable was not written to candidate config"
    $BB rm -f "$TMP"
    exit 1
fi
if $BB grep -q '^auto-version-up$' "$TMP" && \
   ! $BB grep -q '^  update mode all-manual$' "$TMP"; then
    log "ERROR: software update was not switched to manual-only"
    $BB rm -f "$TMP"
    exit 1
fi
$BB cat "$TMP" > "$CFG" || {
    log "ERROR: could not replace $CFG"
    $BB rm -f "$TMP"
    exit 1
}
$BB rm -f "$TMP"
$BB sync
log "rt_config: roaming enable set; auto-version-up set to mode all-manual"

# Wait for the modem command channel before changing its NV items.
i=0
while [ "$(/etc/check_modem_state 2>/dev/null)" != "ONLINE" ]; do
    i=$((i + 1))
    if [ "$i" -gt 30 ]; then
        log "ERROR: modem stayed offline; CA/roaming NV not checked"
        exit 1
    fi
    $BB sleep 1
done

ensure_nv() {
    nv="$1"
    src="$2"
    tag="$3"
    tmp="/tmp/mr05_${tag}_nv.tmp"
    $BB rm -f "$tmp"
    if $DIAG pull "$nv" "$tmp" >/dev/null 2>&1 && $BB cmp -s "$tmp" "$src"; then
        log "$tag NV already correct: $nv"
        $BB rm -f "$tmp"
        return 0
    fi
    n=0
    while [ "$n" -lt 4 ]; do
        n=$((n + 1))
        $DIAG push "$src" "$nv" >/dev/null 2>&1
        $BB sleep 1
        $BB rm -f "$tmp"
        if $DIAG pull "$nv" "$tmp" >/dev/null 2>&1 && $BB cmp -s "$tmp" "$src"; then
            log "$tag NV set and verified (attempt $n): $nv"
            $BB rm -f "$tmp"
            $BB sync
            return 0
        fi
    done
    log "ERROR: $tag NV verification failed after $n attempts: $nv"
    $BB rm -f "$tmp"
    return 1
}

# ca_enable contains 00 and is intentionally pushed to ca_disable: 0 enables CA.
ensure_nv /nv/item_files/modem/lte/common/ca_disable \
          /etc/nv_files/ca_enable ca_disable
ca_rc=$?

# roaming_enable contains 01 00 00 00.
ensure_nv /nv/item_files/modem/lte/common/roaming_enable \
          /etc/nv_files/roaming_enable roaming_enable
roam_rc=$?

if [ "$ca_rc" -ne 0 ] || [ "$roam_rc" -ne 0 ]; then
    exit 1
fi

# Invoke NEC's explicit CA control command as well as enforcing the NV byte.
if [ ! -x "$UQIAG" ]; then
    log "ERROR: $UQIAG is missing"
    exit 1
fi
$UQIAG ca-control enable > /tmp/mr05_ca_control.out 2>&1
ca_ctl_rc=$?
log "uqdiagcmd ca-control enable rc=$ca_ctl_rc"
if [ "$ca_ctl_rc" -ne 0 ]; then
    log "ERROR: uqdiagcmd ca-control enable failed"
    exit 1
fi

log "SUCCESS: roaming enabled, automatic firmware update disabled, CA NV enabled"
exit 0

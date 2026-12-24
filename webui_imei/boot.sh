#!/bin/sh
# Runs during /etc/necat-startup.sh. Resumes an IMEI repair only when a job is
# in one of the post-reboot states and its ownership lock is still present.

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
BB=/bin/busybox
BASE=/etc/imei_webui
JOB=$BASE/job
umask 077
cd / || exit 1

state=$($BB cat "$JOB/state" 2>/dev/null | $BB tr -d '\r\n')
case "$state" in
    WAIT_FACTORY|FLUSHING) mode=after_factory ;;
    WAIT_FINAL) mode=after_final ;;
    *) exit 0 ;;
esac

[ -f "$BASE/worker.sh" ] || exit 0
[ -d "$BASE/lock" ] || {
    $BB printf '[%s] state=%s but lock is absent; not resuming\n' "$($BB date '+%Y-%m-%d %H:%M:%S')" "$state" >> "$BASE/boot.log"
    exit 0
}

$BB printf '[%s] resuming state=%s mode=%s\n' "$($BB date '+%Y-%m-%d %H:%M:%S')" "$state" "$mode" >> "$BASE/boot.log"
$BB setsid /bin/sh "$BASE/worker.sh" "$mode" </dev/null >> "$BASE/worker.log" 2>&1 &
exit 0

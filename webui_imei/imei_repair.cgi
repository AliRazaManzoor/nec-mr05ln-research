#!/common/.imei/busybox sh
# NEC MR05LN WebUI IMEI repair page and job starter.
#
# This file runs inside mini_httpd's chroot as an unprivileged user, but its
# interpreter is the deliberately installed setuid BusyBox at
# /common/.imei/busybox. It therefore runs with effective UID 0, which allows
# it to reach the real root through /proc/1/root and to start the root worker.

BB=/common/.imei/busybox
REALROOT=/proc/1/root
BASE=$REALROOT/etc/imei_webui
JOB=$BASE/job
LOCK=$BASE/lock
umask 077

html_escape() {
    $BB httpd -e "$1"
}

send_html_headers() {
    # mini_httpd supplies its own HTTP wrapper for CGIs under /common. Keep
    # the response body free of CGI header text.
    :
}

send_text_headers() {
    :
}

page_begin() {
    send_html_headers
    $BB cat <<'EOF'
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IMEI repair - Quick Setting Web</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; padding: 28px 16px; background: #edf2f6; color: #1e2a33; font: 15px/1.55 Arial, Helvetica, sans-serif; }
.card { max-width: 700px; margin: 0 auto; padding: 28px 32px 24px; background: #fff; border: 1px solid #c7d3dc; border-radius: 7px; box-shadow: 0 2px 7px rgba(0,0,0,.09); }
.brand { color: #0874b9; font-weight: bold; text-decoration: none; font-size: 16px; }
h1 { color: #12557c; border-bottom: 2px solid #d6e5ef; padding-bottom: 12px; margin: 12px 0 18px; font-size: 25px; }
h2 { color: #12557c; font-size: 18px; }
p { margin: 10px 0; }
.warn { border-left: 4px solid #e39718; background: #fff8e8; padding: 11px 14px; margin: 14px 0 22px; }
.error { border-left: 4px solid #c43b3b; background: #fff0f0; color: #7d1d1d; padding: 11px 14px; margin: 14px 0; font-weight: bold; }
label { display: block; font-weight: bold; margin: 19px 0 6px; }
input[type=text], input[type=password] { width: 100%; padding: 10px 11px; border: 1px solid #9eb0bd; border-radius: 3px; font-size: 16px; }
input[type=text] { letter-spacing: 1.5px; font-family: Consolas, "Courier New", monospace; }
.hint { color: #526673; font-size: 13px; margin-top: 5px; }
button { margin-top: 24px; padding: 10px 26px; background: #0874b9; color: #fff; border: 0; border-radius: 3px; font-size: 16px; font-weight: bold; cursor: pointer; }
button:disabled { background: #8095a3; cursor: default; }
.footer { border-top: 1px solid #dce5eb; margin-top: 26px; padding-top: 14px; font-size: 13px; }
.footer a { color: #0874b9; }
.small { font-size: 13px; color: #526673; }
.status { border: 1px solid #c7d3dc; border-radius: 5px; background: #f7f9fb; padding: 17px 19px; margin: 18px 0; }
.state { font-weight: bold; color: #12557c; margin-bottom: 7px; font-size: 17px; }
.message { min-height: 24px; }
.progress { height: 9px; background: #dce6ed; border-radius: 5px; overflow: hidden; margin-top: 17px; }
.bar { width: 3%; height: 100%; background: #0874b9; transition: width .3s; }
.progress.ok .bar { background: #248b46; }
.progress.fail .bar { background: #c43b3b; }
.note { color: #8b5a06; font-size: 13px; margin-top: 9px; min-height: 20px; }
.finished { margin-top: 18px; }
.finished a { color: #0874b9; font-weight: bold; }
</style>
</head>
<body>
<div class="card">
<a class="brand" href="/index.cgi/index_contents">Quick Setting Web</a>
EOF
}

page_end() {
    $BB cat <<'EOF'
<div class="footer"><a href="/index.cgi/index_contents">Back to Quick Setting Web</a></div>
</div>
</body>
</html>
EOF
}

render_form() {
    local err="$1"
    page_begin
    $BB cat <<'EOF'
<h1>IMEI repair</h1>
EOF
    if [ -n "$err" ]; then
        $BB printf '<div class="error">%s</div>\n' "$(html_escape "$err")"
    fi
    $BB cat <<'EOF'
<p>Enter a new 15-digit IMEI for this MR05LN. The IMEI check digit is validated before anything is changed.</p>
<div class="warn"><strong>Important:</strong> This operation rewrites both factory copies in NAND and the modem NV IMEI. The router will restart twice while the repair is applied and verified. Keep the router powered during the process. Use only an IMEI legally assigned for this device.</div>
<form method="post" action="/common/imei_repair.cgi" id="repair-form" autocomplete="off">
<label for="password">Administrator password</label>
<input type="password" id="password" name="password" maxlength="128" autocomplete="current-password" required>
<div class="hint">Use the current administrator password for this WebUI.</div>
<label for="imei">New 15-digit IMEI</label>
<input type="text" id="imei" name="imei" inputmode="numeric" pattern="[0-9]{15}" minlength="15" maxlength="15" autocomplete="off" spellcheck="false" required placeholder="15-digit IMEI">
<div class="hint" id="imei-hint">Digits only. The final digit is the Luhn check digit.</div>
<button type="submit" id="submit-button">Submit</button>
</form>
<noscript><p class="small">JavaScript is disabled. The IMEI and password will still be validated by the router after Submit.</p></noscript>
<script>
(function () {
    function luhnOk(value) {
        if (!/^[0-9]{15}$/.test(value)) { return false; }
        var sum = 0;
        var doubleIt = false;
        for (var i = value.length - 1; i >= 0; i--) {
            var digit = parseInt(value.charAt(i), 10);
            if (doubleIt) {
                digit = digit * 2;
                if (digit > 9) { digit -= 9; }
            }
            sum += digit;
            doubleIt = !doubleIt;
        }
        return (sum % 10) === 0;
    }
    var form = document.getElementById('repair-form');
    var imei = document.getElementById('imei');
    var hint = document.getElementById('imei-hint');
    if (!form || !imei) { return; }
    imei.addEventListener('input', function () {
        var clean = imei.value.replace(/[^0-9]/g, '');
        if (clean !== imei.value) { imei.value = clean; }
        if (clean.length === 0) {
            hint.textContent = 'Digits only. The final digit is the Luhn check digit.';
            hint.style.color = '';
        } else if (clean.length < 15) {
            hint.textContent = clean.length + ' of 15 digits entered.';
            hint.style.color = '';
        } else if (!luhnOk(clean)) {
            hint.textContent = 'The 15 digits entered do not pass the IMEI Luhn check.';
            hint.style.color = '#a12a2a';
        } else {
            hint.textContent = 'Format and check digit look valid.';
            hint.style.color = '#217a3d';
        }
    });
    form.addEventListener('submit', function (event) {
        if (imei.value.length !== 15) {
            event.preventDefault();
            alert('The IMEI must contain exactly 15 digits.');
            imei.focus();
            return;
        }
        if (!luhnOk(imei.value)) {
            event.preventDefault();
            alert('The IMEI check digit is not valid. Please check the number.');
            imei.focus();
            return;
        }
        var button = document.getElementById('submit-button');
        if (button) {
            button.disabled = true;
            button.textContent = 'Starting repair...';
        }
    });
})();
</script>
EOF
    page_end
}

render_error_page() {
    local title="$1" message="$2"
    page_begin
    $BB printf '<h1>%s</h1>\n' "$(html_escape "$title")"
    $BB printf '<div class="error">%s</div>\n' "$(html_escape "$message")"
    page_end
}

render_status() {
    local token="$1"
    local st msg cls label width
    st=$($BB cat "$JOB/state" 2>/dev/null | $BB tr -d '\r\n')
    msg=$($BB cat "$JOB/message" 2>/dev/null | $BB tr -d '\r\n')
    [ -n "$st" ] || st="UNKNOWN"
    [ -n "$msg" ] || msg="Waiting for repair status..."
    cls=""
    case "$st" in
        WRITING) label="Preparing factory backup and patch"; width="12%" ;;
        WAIT_FACTORY) label="Restarting to load factory record"; width="45%" ;;
        FLUSHING) label="Synchronizing modem NV"; width="68%" ;;
        WAIT_FINAL) label="Restarting for final verification"; width="86%" ;;
        SUCCESS) label="Completed successfully"; width="100%"; cls="ok" ;;
        FAILED) label="Repair failed"; width="100%"; cls="fail" ;;
        *) label="Starting repair"; width="3%" ;;
    esac
    page_begin
    $BB cat <<'EOF'
<h1>IMEI repair</h1>
EOF
    if [ "$st" = "SUCCESS" ]; then
        $BB cat <<'EOF'
<div class="warn" style="border-left-color:#248b46;background:#eef9f1;"><strong>IMEI repair completed.</strong> The new IMEI was written and verified in both factory copies and in the modem NV. Keeping this page open is no longer required.</div>
EOF
    elif [ "$st" = "FAILED" ]; then
        $BB cat <<'EOF'
<div class="warn" style="border-left-color:#c43b3b;background:#fff0f0;"><strong>The repair did not finish successfully.</strong> Read the message below. A pre-write factory backup was kept on the router for recovery.</div>
EOF
    fi
    $BB cat <<'EOF'
<div class="status">
<div class="state" id="state-label">
EOF
    $BB printf '%s</div>\n' "$(html_escape "$label")"
    $BB printf '<div class="message" id="status-message">%s</div>\n' "$(html_escape "$msg")"
    $BB printf '<div class="progress %s" id="progress"><div class="bar" id="progress-bar" style="width:%s"></div></div>\n' "$cls" "$width"
    $BB cat <<'EOF'
<div class="note" id="connect-note"></div>
</div>
<noscript><p class="small">JavaScript is disabled. Refresh this page to read the latest status.</p></noscript>
<div class="finished" id="finished-link" style="display:none;"><a href="/index.cgi/index_contents">Return to Quick Setting Web</a></div>
<p class="small">The router restarts twice during the repair. If the page temporarily cannot reach it, leave this page open: it reconnects and shows the verified result automatically.</p>
<script>
(function () {
EOF
    $BB printf '    var token = "%s";\n' "$token"
    $BB cat <<'EOF'
    var lastState = "";
    function byId(id) { return document.getElementById(id); }
    function setText(id, text) {
        var el = byId(id);
        if (el) { el.textContent = text; }
    }
    function updateState(state, message) {
        var label = state;
        var width = "40%";
        var cls = "";
        if (state === "WRITING") {
            label = "Preparing factory backup and patch";
            width = "12%";
        } else if (state === "WAIT_FACTORY") {
            label = "Restarting to load factory record";
            width = "45%";
        } else if (state === "FLUSHING") {
            label = "Synchronizing modem NV";
            width = "68%";
        } else if (state === "WAIT_FINAL") {
            label = "Restarting for final verification";
            width = "86%";
        } else if (state === "SUCCESS") {
            label = "Completed successfully";
            width = "100%";
            cls = "ok";
        } else if (state === "FAILED") {
            label = "Repair failed";
            width = "100%";
            cls = "fail";
        }
        setText("state-label", label);
        setText("status-message", message || label);
        var progress = byId("progress");
        var bar = byId("progress-bar");
        if (progress) { progress.className = "progress " + cls; }
        if (bar) { bar.style.width = width; }
        if (state === "SUCCESS" || state === "FAILED") {
            var finished = byId("finished-link");
            if (finished) { finished.style.display = "block"; }
        }
    }
    function poll() {
        var xhr = new XMLHttpRequest();
        var url = "/common/imei_repair.cgi?status=1&job=" + encodeURIComponent(token) + "&_=" + (new Date().getTime());
        xhr.open("GET", url, true);
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== 4) { return; }
            var retry = true;
            if (xhr.status === 200) {
                var lines = xhr.responseText.replace(/\r/g, "").split("\n");
                var data = {};
                for (var i = 0; i < lines.length; i++) {
                    var at = lines[i].indexOf("=");
                    if (at > 0) { data[lines[i].substring(0, at)] = lines[i].substring(at + 1); }
                }
                if (data.state) {
                    lastState = data.state;
                    updateState(data.state, data.message || "");
                    setText("connect-note", "");
                    if (data.state === "SUCCESS" || data.state === "FAILED") {
                        retry = false;
                    }
                } else {
                    setText("connect-note", "The router returned an unexpected status response.");
                }
            } else if (xhr.status === 403 || xhr.status === 404) {
                setText("connect-note", "This repair status is no longer available. Return to the IMEI repair page to start again.");
                retry = false;
            } else {
                setText("connect-note", "The router is restarting or temporarily unreachable. Waiting for it to come back...");
            }
            if (retry) { window.setTimeout(poll, 2000); }
        };
        xhr.send(null);
    }
    if (window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "/common/imei_repair.cgi?job=" + encodeURIComponent(token));
    }
    window.setTimeout(poll, 900);
})();
</script>
EOF
    page_end
}

valid_token() {
    case "$1" in
        ''|*[!0-9a-f]*) return 1 ;;
    esac
    [ "${#1}" -eq 32 ]
}

check_password() {
    [ -r /.htpasswd ] || return 1
    local line hash salt candidate
    line=$($BB head -n 1 /.htpasswd 2>/dev/null)
    hash=${line#*:}
    case "$hash" in
        '$1$'*) ;;
        *) return 1 ;;
    esac
    salt=$($BB printf '%s' "$hash" | $BB cut -d'$' -f3)
    [ -n "$salt" ] || return 1
    candidate=$($BB printf '%s' "$1" | $BB cryptpw -m md5 -S "$salt" -P 0 2>/dev/null)
    [ "$candidate" = "$hash" ]
}

luhn_ok() {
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

url_decode() {
    local plus
    plus=$($BB printf '%s' "$1" | $BB tr '+' ' ')
    $BB httpd -d "$plus"
}

field_from_body() {
    $BB printf '%s\n' "$BODY" | $BB tr '&' '\n' | $BB grep "^$1=" | \
        $BB head -n 1 | $BB cut -d= -f2-
}

get_qs() {
    $BB printf '%s\n' "${QUERY_STRING:-}" | $BB tr '&' '\n' | \
        $BB grep "^$1=" | $BB head -n 1 | $BB cut -d= -f2-
}

state_is_terminal() {
    case "$1" in
        SUCCESS|FAILED) return 0 ;;
    esac
    return 1
}

handle_status_api() {
    local token stored st msg
    token=$1
    send_text_headers
    valid_token "$token" || { $BB printf 'state=FORBIDDEN\nmessage=Invalid status token\n'; return; }
    stored=$($BB cat "$JOB/token" 2>/dev/null | $BB tr -d '\r\n')
    [ "$token" = "$stored" ] || { $BB printf 'state=FORBIDDEN\nmessage=Invalid status token\n'; return; }
    valid_token "$stored" || { $BB printf 'state=FORBIDDEN\nmessage=Invalid status token\n'; return; }
    st=$($BB cat "$JOB/state" 2>/dev/null | $BB tr -d '\r\n')
    msg=$($BB cat "$JOB/message" 2>/dev/null | $BB tr -d '\r\n')
    [ -n "$st" ] || st="UNKNOWN"
    [ -n "$msg" ] || msg="Waiting for repair status..."
    $BB printf 'state=%s\nmessage=%s\n' "$st" "$msg"
}

METHOD=${REQUEST_METHOD:-GET}

if [ "$METHOD" = "GET" ]; then
    status_flag=$(get_qs status)
    job_param=$(get_qs job)
    if [ "$status_flag" = "1" ]; then
        handle_status_api "$job_param"
        exit 0
    fi
    if [ -n "$job_param" ]; then
        stored=$($BB cat "$JOB/token" 2>/dev/null | $BB tr -d '\r\n')
        if valid_token "$job_param" && [ "$job_param" = "$stored" ]; then
            render_status "$job_param"
        else
            render_error_page "Status unavailable" "This repair status is invalid or has been replaced by a newer job."
        fi
        exit 0
    fi
    render_form ""
    exit 0
fi

if [ "$METHOD" != "POST" ]; then
    render_error_page "Method not allowed" "Open the IMEI repair page with a browser and use the Submit button."
    exit 0
fi

CL=${CONTENT_LENGTH:-0}
case "$CL" in
    ''|*[!0-9]*)
        render_form "The request body length was invalid."
        exit 0
        ;;
esac
if [ "$CL" -le 0 ] || [ "$CL" -gt 4096 ]; then
    render_form "The submitted form was empty or too large."
    exit 0
fi
BODY=$($BB dd bs=1 count="$CL" 2>/dev/null)

imei_raw=$(field_from_body imei)
password_raw=$(field_from_body password)
imei=$(url_decode "$imei_raw")
password=$(url_decode "$password_raw")

if [ -z "$password" ] || [ "${#password}" -gt 128 ]; then
    render_form "Enter the current administrator password."
    exit 0
fi
if ! check_password "$password"; then
    render_form "The administrator password is incorrect."
    exit 0
fi

if [ -z "$imei" ]; then
    render_form "Enter a 15-digit IMEI."
    exit 0
fi
case "$imei" in
    *[!0-9]*)
        render_form "IMEI must contain digits only (no spaces or punctuation)."
        exit 0
        ;;
esac
if [ "${#imei}" -ne 15 ]; then
    render_form "IMEI must contain exactly 15 digits."
    exit 0
fi
if ! luhn_ok "$imei"; then
    render_form "The IMEI check digit is not valid. Please check the number and try again."
    exit 0
fi

[ -d "$BASE" ] || { render_error_page "IMEI repair is not installed" "The router-side service directory is missing."; exit 0; }

if [ -d "$LOCK" ]; then
    st_now=$($BB cat "$JOB/state" 2>/dev/null | $BB tr -d '\r\n')
    if state_is_terminal "$st_now"; then
        $BB rm -rf "$LOCK"
    else
        render_form "Another IMEI repair is already in progress. Wait for it to finish before starting another one."
        exit 0
    fi
fi
if [ -f "$JOB/state" ]; then
    st_now=$($BB cat "$JOB/state" 2>/dev/null | $BB tr -d '\r\n')
    case "$st_now" in
        WRITING|FLUSHING|WAIT_FACTORY|WAIT_FINAL)
            render_form "A previous IMEI repair is in an incomplete state. Wait for it to finish before starting another one."
            exit 0
            ;;
    esac
fi

$BB mkdir "$LOCK" 2>/dev/null || {
    render_form "Another IMEI repair is already in progress."
    exit 0
}

abort_start() {
    $BB rm -rf "$LOCK" "$JOB"
    render_error_page "Could not start IMEI repair" "$1"
    exit 0
}

token=$($BB od -An -N16 -tx1 /dev/urandom 2>/dev/null | $BB tr -d ' \n')
valid_token "$token" || abort_start "The router could not generate a secure job token."

$BB rm -rf "$JOB" || abort_start "The previous job state could not be cleared."
$BB mkdir -p "$JOB" || abort_start "The job directory could not be created."
$BB chmod 700 "$JOB" 2>/dev/null
$BB printf '%s\n' "$imei" > "$JOB/imei" || abort_start "The requested IMEI could not be stored."
$BB printf '%s\n' "$token" > "$JOB/token" || abort_start "The job token could not be stored."
$BB printf 'WRITING\n' > "$JOB/state" || abort_start "The initial job state could not be stored."
$BB printf 'Starting IMEI repair...\n' > "$JOB/message" || abort_start "The initial job message could not be stored."
: > "$JOB/log" || abort_start "The job log could not be created."
$BB chmod 600 "$JOB/imei" "$JOB/token" "$JOB/state" "$JOB/message" "$JOB/log" 2>/dev/null
$BB sync

# Launch in the real root namespace, in a new session, fully detached from the
# HTTP request. The worker survives the CGI process and controls its own reboot.
$BB chroot /proc/1/root /bin/busybox setsid /bin/sh /etc/imei_webui/worker.sh start </dev/null >>"$BASE/launch.log" 2>&1 &
$BB sleep 1

render_status "$token"
exit 0

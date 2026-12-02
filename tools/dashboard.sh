#!/usr/bin/env bash
# Control a dashboard service on Linux: the USB screen daemon (the default) or the web API.
#
#   tools/dashboard.sh status               state of the USB screen daemon
#   tools/dashboard.sh -s api restart       restart the web API
#   tools/dashboard.sh logs -n 50 -f        the end of the log, then keep watching
#   tools/dashboard.sh install              start the USB screen at login (XDG autostart)
#   tools/dashboard.sh -s api install --lan the API at login, reachable from the network
#   tools/dashboard.sh start | stop | uninstall    the same, for the other actions
#
# The two services are the ones of dashboard/utils/service.py: the same module, the same
# arguments at start, the same log file (in $XDG_STATE_HOME/dashboard) and the same autostart
# entry. They run from the project folder. PYTHON picks the interpreter (default: python3).
# Start-up at login is written by the Python module (python -m dashboard.<part>.autostart).

set -eu

PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/dashboard"
WAIT_SECONDS=15

usage() {
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
}

# The service's identity: its module, the arguments it starts with, its log file, its
# autostart module and entry. Same values as dashboard/utils/service.py.
configure() {
    case "$SERVICE" in
        usb)
            MODULE="dashboard.usb.daemon"
            ARGS="--wait"
            LOG_NAME="daemon.log"
            AUTOSTART="dashboard.usb.autostart"
            ENTRY="dashboard-usb.desktop"
            ;;
        api)
            MODULE="dashboard.api.metrics_api"
            ARGS="--lan"
            LOG_NAME="api.log"
            AUTOSTART="dashboard.api.autostart"
            ENTRY="dashboard-api.desktop"
            ;;
        *)
            echo "Unknown service: $SERVICE (usb or api)" >&2
            exit 2
            ;;
    esac
    LOG="$STATE/$LOG_NAME"
    CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
}

# The running processes of the service: recognised by their command line, so that no other
# Python program is touched.
running_pids() {
    pgrep -f -- "-m $MODULE( |\$)" || true
}

wait_until() {
    # Wait until the given state holds ("up" or "down"), for at most WAIT_SECONDS.
    local want="$1" i
    for i in $(seq $((WAIT_SECONDS * 2))); do
        if [ "$want" = "up" ] && [ -n "$(running_pids)" ]; then return 0; fi
        if [ "$want" = "down" ] && [ -z "$(running_pids)" ]; then return 0; fi
        sleep 0.5
    done
    return 1
}

start_service() {
    if [ -n "$(running_pids)" ]; then
        echo "Already running."
        return 0
    fi
    mkdir -p "$STATE"
    # Detached from the terminal, with the output in the log file: the service outlives the shell.
    # shellcheck disable=SC2086  # ARGS is a list of words, meant to split.
    (cd "$PROJECT" && nohup "$PYTHON" -m "$MODULE" $ARGS --log "$LOG" >/dev/null 2>&1 &)
    if wait_until up; then
        echo "Started."
    else
        echo "The service did not start. See the log: $0 -s $SERVICE logs" >&2
        return 1
    fi
}

stop_service() {
    if [ -z "$(running_pids)" ]; then
        echo "Not running."
        return 0
    fi
    pkill -f -- "-m $MODULE( |\$)" || true
    if ! wait_until down; then
        pkill -KILL -f -- "-m $MODULE( |\$)" || true
        wait_until down || { echo "The service did not stop." >&2; return 1; }
    fi
    echo "Stopped."
}

show_status() {
    local pids entry="$CONFIG_HOME/autostart/$ENTRY"
    pids="$(running_pids)"
    if [ -n "$pids" ]; then
        echo "Process:   running (pid $(echo "$pids" | tr '\n' ' '))"
    else
        echo "Process:   not running"
    fi
    if [ -f "$entry" ]; then
        echo "Autostart: $entry"
    else
        echo "Autostart: not installed (run: $0 -s $SERVICE install)"
    fi
    if [ -f "$LOG" ]; then
        echo "Log:       $LOG"
        tail -n 3 "$LOG" | sed 's/^/           /'
    else
        echo "Log:       none yet ($LOG)"
    fi
}

show_logs() {
    if [ ! -f "$LOG" ]; then
        echo "There is no log yet: $LOG" >&2
        return 1
    fi
    if [ "$FOLLOW" = "yes" ]; then
        tail -n "$LINES" -f "$LOG"
    else
        tail -n "$LINES" "$LOG"
    fi
}

autostart() {
    # install and uninstall are written by the Python module that knows the entry's contents.
    (cd "$PROJECT" && "$PYTHON" -m "$AUTOSTART" "$@")
}

SERVICE="usb"
LINES=20
FOLLOW="no"
while getopts "s:n:f" option; do
    case "$option" in
        s) SERVICE="$OPTARG" ;;
        n) LINES="$OPTARG" ;;
        f) FOLLOW="yes" ;;
        *) usage; exit 2 ;;
    esac
done
shift $((OPTIND - 1))
if [ $# -eq 0 ]; then
    set -- status
fi
ACTION="$1"
shift
configure

case "$ACTION" in
    status)    show_status ;;
    start)     start_service ;;
    stop)      stop_service ;;
    restart)   stop_service; start_service ;;
    logs)      show_logs ;;
    install)   autostart install "$@" ;;
    uninstall) autostart uninstall ;;
    help)      usage ;;
    *)         echo "Unknown action: $ACTION" >&2; usage; exit 2 ;;
esac

#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PY="$APP_DIR/.venv/bin/python"
PLIST="$HOME/Library/LaunchAgents/com.asunayuuki.simc-webui.plist"
LABEL="com.asunayuuki.simc-webui"
UID_NUM="$(id -u)"

case "${1:-run}" in
  run)
    cd "$APP_DIR"
    exec "$VENV_PY" -m uvicorn backend.main:app --host 0.0.0.0 --port 8765 --log-level info
    ;;
  start)
    launchctl bootstrap "gui/${UID_NUM}" "$PLIST" 2>/dev/null || launchctl kickstart -k "gui/${UID_NUM}/${LABEL}"
    echo "Started ${LABEL}"
    ;;
  stop)
    launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
    echo "Stopped ${LABEL}"
    ;;
  restart)
    launchctl kickstart -k "gui/${UID_NUM}/${LABEL}" 2>/dev/null || (
      launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
      launchctl bootstrap "gui/${UID_NUM}" "$PLIST"
    )
    echo "Restarted ${LABEL}"
    ;;
  status)
    launchctl print "gui/${UID_NUM}/${LABEL}" 2>/dev/null | grep -E "state =|pid =|last exit code" || echo "${LABEL} not loaded"
    curl -sS "http://127.0.0.1:8765/api/health" && echo "" || echo "HTTP health check failed"
    ;;
  logs)
    tail -n 60 -f "$APP_DIR/logs/stdout.log" "$APP_DIR/logs/stderr.log"
    ;;
  *)
    echo "Usage: $0 {run|start|stop|restart|status|logs}"
    exit 1
    ;;
esac

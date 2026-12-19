#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
BASE="$HOME/.local/share/peliane-snowluma"
LOG_TAG="[peliane-runtime]"

log() {
    printf '%s %s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$LOG_TAG" "$*"
}

if ! colima status >/dev/null 2>&1; then
    log "Colima not running; starting default profile..."
    colima start
    log "Colima started."
fi

cd "$BASE"

snow_running="$(docker inspect -f '{{.State.Running}}' snowluma 2>/dev/null || echo false)"
if [ "$snow_running" != "true" ]; then
    log "Starting snowluma container (--no-recreate)..."
    docker compose -f compose.yaml up -d --no-recreate
fi

fwd_running="$(docker inspect -f '{{.State.Running}}' peliane-onebot-forwarder 2>/dev/null || echo false)"
if [ "$fwd_running" != "true" ]; then
    log "Starting peliane-onebot-forwarder container (--no-recreate)..."
    docker compose -f compose.forwarder.yaml up -d --no-recreate
fi

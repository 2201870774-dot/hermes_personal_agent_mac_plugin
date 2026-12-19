#!/bin/zsh
set -eu
cd "$(dirname "$0")/.."
if [[ -n "${HERMES_APP_PAYLOAD:-}" ]]; then
    B="$HERMES_APP_PAYLOAD"
elif [[ -d "/Applications/Hermes Agent.app/Contents/Resources/agent-payload" ]]; then
    B="/Applications/Hermes Agent.app/Contents/Resources/agent-payload"
elif [[ -d "$HOME/Applications/Hermes Agent.app/Contents/Resources/agent-payload" ]]; then
    B="$HOME/Applications/Hermes Agent.app/Contents/Resources/agent-payload"
else
    echo "Hermes Agent payload not found. Set HERMES_APP_PAYLOAD to override." >&2
    exit 1
fi
py="${PELIANE_PYTHON:-$B/venv/bin/python}"
export PYTHONPATH="$PWD/scripts:$PWD:$B/hermes-agent"
export PYTHONDONTWRITEBYTECODE=1
"$py" -c 'from package_owner import package; package()'
"$py" -m unittest discover -s tests
for test in memory_preview growth_preview contact_install contact_rollback; do
    "$py" "tests/$test.py"
done
for dir in plugins/*; do
    "$B/bin/hermes" plugins validate "$PWD/$dir"
done

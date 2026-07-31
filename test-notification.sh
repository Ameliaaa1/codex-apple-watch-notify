#!/bin/sh
set -eu

PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
    echo "error: python3 is required"
    exit 1
fi

CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
NOTIFIER_PATH="$CODEX_DIR/notifiers/apple-reminders/notifier.py"

if [ ! -f "$NOTIFIER_PATH" ]; then
    echo "error: run ./install.sh first"
    exit 1
fi

"$PYTHON_BIN" "$NOTIFIER_PATH" --test
echo "Test reminder scheduled for about 30 seconds from now."

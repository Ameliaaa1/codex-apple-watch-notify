#!/bin/sh
set -eu

PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
    echo "error: python3 is required"
    exit 1
fi

CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
INSTALL_DIR="$CODEX_DIR/notifiers/apple-reminders"
CONFIG_PATH="$CODEX_DIR/config.toml"
STATE_PATH="$INSTALL_DIR/install-state.json"
MANAGER_PATH="$INSTALL_DIR/config_manager.py"
NOTIFIER_PATH="$INSTALL_DIR/notifier.py"

if [ ! -f "$MANAGER_PATH" ]; then
    echo "error: installation not found at $INSTALL_DIR"
    exit 1
fi

"$PYTHON_BIN" "$MANAGER_PATH" uninstall \
    --config "$CONFIG_PATH" \
    --state "$STATE_PATH" \
    --notifier "$NOTIFIER_PATH"

case "$INSTALL_DIR" in
    "$CODEX_DIR"/notifiers/apple-reminders)
        ;;
    *)
        echo "error: refusing to remove unexpected path: $INSTALL_DIR"
        exit 1
        ;;
esac

"$PYTHON_BIN" - "$INSTALL_DIR" <<'PY'
from pathlib import Path
import shutil
import sys

target = Path(sys.argv[1]).resolve()
if target.name != "apple-reminders" or target.parent.name != "notifiers":
    raise SystemExit(f"refusing to remove unexpected path: {target}")
shutil.rmtree(target)
PY

echo "Uninstalled Codex Apple Watch Notify and restored the previous notify command."
echo "The project's UserPromptSubmit hook was removed from hooks.json."
echo "The iCloud Reminders list named Codex was left intact."

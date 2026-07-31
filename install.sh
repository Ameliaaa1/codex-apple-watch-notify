#!/bin/sh
set -eu

if [ "$(uname -s)" != "Darwin" ]; then
    echo "error: this project requires macOS"
    exit 1
fi

PYTHON_BIN="$(command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
    echo "error: python3 is required"
    exit 1
fi

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
CODEX_DIR="${CODEX_HOME:-$HOME/.codex}"
INSTALL_DIR="$CODEX_DIR/notifiers/apple-reminders"
CONFIG_PATH="$CODEX_DIR/config.toml"
STATE_PATH="$INSTALL_DIR/install-state.json"
NO_TEST=0

if [ "${1:-}" = "--no-test" ]; then
    NO_TEST=1
elif [ "$#" -gt 0 ]; then
    echo "usage: ./install.sh [--no-test]"
    exit 2
fi

mkdir -p "$INSTALL_DIR"
cp "$SCRIPT_DIR/src/notifier.py" "$INSTALL_DIR/notifier.py"
cp "$SCRIPT_DIR/src/config_manager.py" "$INSTALL_DIR/config_manager.py"
cp "$SCRIPT_DIR/uninstall.sh" "$INSTALL_DIR/uninstall.sh"
chmod 700 "$INSTALL_DIR/notifier.py" "$INSTALL_DIR/config_manager.py" "$INSTALL_DIR/uninstall.sh"

"$PYTHON_BIN" "$INSTALL_DIR/config_manager.py" install \
    --config "$CONFIG_PATH" \
    --state "$STATE_PATH" \
    --notifier "$INSTALL_DIR/notifier.py" \
    --python "$PYTHON_BIN"

echo "Installed Codex Apple Watch Notify."
echo "Codex config: $CONFIG_PATH"
echo "Installation: $INSTALL_DIR"

if [ "$NO_TEST" -eq 0 ]; then
    echo "Creating a test reminder. Approve Reminders access if macOS asks."
    if "$PYTHON_BIN" "$INSTALL_DIR/notifier.py" --test; then
        echo "Test reminder scheduled for about 30 seconds from now."
    else
        echo "The test failed. See $INSTALL_DIR/notifier.log"
        exit 1
    fi
fi

echo "Restart Codex, then enable Reminders notifications on iPhone and Apple Watch."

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
HOOKS_PATH="$CODEX_DIR/hooks.json"
STATE_PATH="$INSTALL_DIR/install-state.json"
SETTINGS_PATH="$INSTALL_DIR/settings.json"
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
if [ ! -f "$SETTINGS_PATH" ]; then
    cp "$SCRIPT_DIR/settings.example.json" "$SETTINGS_PATH"
    chmod 600 "$SETTINGS_PATH"
fi

"$PYTHON_BIN" "$INSTALL_DIR/config_manager.py" install \
    --config "$CONFIG_PATH" \
    --hooks "$HOOKS_PATH" \
    --state "$STATE_PATH" \
    --notifier "$INSTALL_DIR/notifier.py" \
    --python "$PYTHON_BIN"

echo "Installed Codex Apple Watch Notify."
echo "Codex config: $CONFIG_PATH"
echo "Codex hooks: $HOOKS_PATH"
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

echo "Restart Codex, open /hooks, and trust the UserPromptSubmit hook."
echo "Then enable Reminders notifications on iPhone and Apple Watch."

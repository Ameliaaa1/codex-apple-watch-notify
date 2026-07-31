# Security design

## Data flow

Codex passes a local JSON event to the notifier. The notifier checks only the
top-level `type` field. It never writes or forwards prompt text, assistant
messages, source code, or the working directory to Apple Reminders.

The reminder contains fixed text:

- title: `Codex task complete`
- body: `Codex has finished the current turn.`

Delivery uses the user's configured iCloud Reminders account.

## Existing notifier compatibility

If a supported one-line `notify = [...]` command exists, the installer stores
that string array in a mode-`0600` state file. The dispatcher launches the
previous command with the original Codex payload, preserving its behavior.

The installer refuses multiline, non-string, duplicate, or non-top-level
`notify` definitions instead of trying to reinterpret them.

## Config safety

- Existing config is backed up with a timestamp.
- Writes use a temporary file in the same directory followed by `os.replace`.
- Existing file permissions are preserved.
- Reinstallation does not chain the notifier to itself.
- Uninstall changes the config only if it still points to this notifier.
- The iCloud reminder list is never deleted automatically.

## Logs

Logs contain timestamps and status labels only. They do not contain the Codex
payload. Logs rotate at approximately 64 KiB.

## Trust

The installer changes the user-level Codex configuration and installs files
under the user's Codex directory. Review `install.sh`, `src/config_manager.py`,
and `src/notifier.py` before installation.

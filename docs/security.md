# Security design

## Data flow

Codex passes local JSON events to the notifier. The completion handler uses
the event type, thread ID, turn ID, and working directory. The
`UserPromptSubmit` hook uses its event name, session ID, turn ID, and working
directory. The notifier reads the user-visible conversation name from Codex's
local SQLite state and includes that title in Apple Reminders. It never includes
the full prompt, assistant message, source code, or working-directory path.

Reminders contain a fixed status plus the conversation name:

- completion title: `Codex turn ended · <conversation name>`
- completion body: `This Codex turn has ended.`
- timeout title: `Codex may need attention · <conversation name>`
- timeout body: `No completion signal was received. Open Codex and retry if the task stopped.`
- installation-test title: `Codex notification test`
- installation-test body: `Setup test only — no Codex task was completed.`

Delivery uses the user's configured iCloud Reminders account.

## Existing notifier compatibility

If a supported one-line `notify = [...]` command exists, the installer stores
that string array in a mode-`0600` state file. The dispatcher launches the
previous command with the original Codex payload, preserving its behavior.

The installer refuses multiline, non-string, duplicate, or non-top-level
`notify` definitions instead of trying to reinterpret them.

## Hook compatibility

The installer merges one asynchronous `UserPromptSubmit` command into
`~/.codex/hooks.json`. Existing event groups and handlers are preserved.
Reinstallation deduplicates the project command, and uninstall removes only the
exact command saved in the installation state. Codex requires the user to trust
non-managed hooks through `/hooks` before they run.

## Runtime state and concurrency

`runtime-state.json` stores session IDs, turn IDs, random generation IDs,
timestamps, status labels, Apple reminder IDs, and only the working directory's
basename for title fallback. It does not store prompts, responses, or full
working-directory paths. A file lock and atomic replacement protect updates
from concurrent Codex conversations. Before and after AppleScript delivery,
workers verify that the turn is still current; a reminder produced by a stale
worker is immediately completed.

The watchdog is a detached local process that waits for the configured timeout.
It does not inspect network traffic. A timeout is only a suspected interruption,
and the project never automatically resubmits a prompt.

## Config safety

- Existing config and hooks files are backed up with a timestamp.
- Writes use a temporary file in the same directory followed by `os.replace`.
- Existing file permissions are preserved.
- Reinstallation does not chain the notifier to itself or duplicate its hook.
- Uninstall changes config only if it still points to this notifier.
- Uninstall removes only this project's exact hook command.
- The iCloud reminder list is never deleted automatically.

## Logs

Logs contain timestamps and status labels only. They do not contain the Codex
payload. Logs rotate at approximately 64 KiB.

## Trust

The installer changes the user-level Codex configuration and installs files
under the user's Codex directory. Review `install.sh`, `src/config_manager.py`,
and `src/notifier.py` before installation. Use `/hooks` to review and explicitly
trust the installed lifecycle hook.

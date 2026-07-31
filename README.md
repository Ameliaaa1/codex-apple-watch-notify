# Codex Apple Watch Notify

Get a simple **“Codex task complete”** alert on your iPhone and Apple Watch
when a local Codex turn finishes. It uses only Apple Reminders and iCloud—no
webhook, push provider, API key, or conversation upload.

[简体中文](README.zh-CN.md)

## How it works

```text
Codex agent-turn-complete
        → Codex notify command
        → local Python dispatcher
        → AppleScript
        → iCloud Reminders
        → iPhone / Apple Watch
```

The notifier sends fixed text only. It does not copy the prompt, assistant
message, source code, or working directory into the reminder.

## Requirements

- macOS
- Codex app or another local Codex client that reads `~/.codex/config.toml`
- Python 3.9 or later
- iCloud Reminders enabled on the Mac and iPhone
- An Apple Watch paired with the iPhone for watch delivery

## Install

Review the scripts, then run:

```sh
git clone https://github.com/Ameliaaa1/codex-apple-watch-notify.git
cd codex-apple-watch-notify
./install.sh
```

The installer:

1. copies the notifier into `~/.codex/notifiers/apple-reminders`;
2. backs up `~/.codex/config.toml`;
3. preserves and forwards an existing one-line `notify = [...]` command;
4. configures this notifier as the Codex notification command; and
5. creates a test reminder due in about 30 seconds.

Approve Reminders access if macOS asks. Restart Codex after installation.

The installer intentionally stops instead of rewriting a complex or multiline
existing `notify` value. See [Troubleshooting](docs/troubleshooting.md).

## Apple Watch setup

1. On Mac and iPhone, enable **Apple Account → iCloud → Reminders**.
2. On iPhone, open **Watch → My Watch → Notifications → Reminders**.
3. Allow notifications or mirror the iPhone notification setting.
4. Make sure Focus modes do not silence Reminders.

Apple normally sends an alert to the iPhone while it is unlocked, and to the
unlocked Apple Watch while the iPhone is locked or asleep.

## Test

```sh
./test-notification.sh
```

The project reuses one reminder named `Codex task complete` in an iCloud list
named `Codex`, so repeated turns do not create an unlimited reminder backlog.

## Uninstall

From the cloned repository or the installation directory:

```sh
./uninstall.sh
```

Uninstall restores the previous Codex notification command. It leaves the
`Codex` iCloud Reminders list intact so it never deletes user cloud data.

## Event semantics

Codex currently exposes `agent-turn-complete`. This means **the current agent
turn ended**, not that a thread was closed or archived. A response that asks
the user a question is also a completed turn.

## Security

See [Security](docs/security.md). The short version:

- no third-party network service;
- no API key or webhook;
- no conversation content in reminders or logs;
- atomic config writes and a timestamped backup;
- safe refusal for unsupported config shapes; and
- uninstall restores only the notification setting managed by this project.

## License

MIT

# Codex Apple Watch Notify

Get simple Codex lifecycle alerts on your iPhone and Apple Watch. Version 0.2.1
notifies you when a turn completes, warns when a completion signal is missing,
and automatically completes the previous reminder when you continue that
conversation. It uses only Apple Reminders and iCloud—no webhook, push provider,
API key, or conversation upload.

[简体中文](README.zh-CN.md)

## How it works

```text
New prompt → UserPromptSubmit hook → complete the previous reminder
                                 └─→ start a per-turn watchdog

Normal completion → agent-turn-complete → cancel watchdog → completion reminder
No completion signal before timeout ─────────────────────→ attention reminder
```

Each reminder includes the Codex conversation name so parallel conversations
are distinguishable. It does not copy the full prompt, assistant message, source
code, or working directory into the reminder. If the local Codex title cannot
be read, the working-directory name is used as a fallback.

The timeout alert is deliberately phrased **“Codex may need attention.”** Codex's
legacy notification command does not report failures, so a missing completion
signal can indicate a reconnect failure, a stopped app, or simply a turn that is
still running. The project never reruns a task automatically.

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
2. backs up `~/.codex/config.toml` and `~/.codex/hooks.json`;
3. preserves and forwards an existing one-line `notify = [...]` command;
4. merges one `UserPromptSubmit` handler while preserving existing hooks;
5. installs settings at `~/.codex/notifiers/apple-reminders/settings.json`; and
6. creates a test reminder due in about 30 seconds.

Approve Reminders access if macOS asks. Restart Codex, open `/hooks`, and trust
the installed `UserPromptSubmit` hook. Codex requires explicit trust for
user-level hooks.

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

The project keeps one reminder per Codex conversation in an iCloud list named
`Codex`. Starting the next turn completes that conversation's previous reminder,
so ignored alerts do not build up indefinitely. Parallel conversations keep
separate reminders.

## Settings

Edit `~/.codex/notifiers/apple-reminders/settings.json`, then restart Codex:

```json
{
  "reminder_delay_seconds": 30,
  "failure_watchdog_enabled": true,
  "failure_timeout_minutes": 10,
  "complete_previous_on_prompt": true
}
```

- `failure_timeout_minutes` controls how long to wait for a completion signal.
  Increase it if normal tasks often take longer than ten minutes.
- Set `failure_watchdog_enabled` to `false` to keep completion notifications and
  automatic cleanup without timeout warnings.
- Set `complete_previous_on_prompt` to `false` if reminders should remain open
  until completed manually.

## Uninstall

From the cloned repository or installation directory:

```sh
./uninstall.sh
```

Uninstall restores the previous Codex notification command and removes only this
project's hook. It leaves other hooks and the `Codex` iCloud Reminders list
intact, so it never deletes user cloud data.

## Event semantics and limitation

Codex's legacy [`notify` integration](https://developers.openai.com/codex/config-advanced/#notify)
exposes `agent-turn-complete`. This means
**the current agent turn ended**, not that a conversation was closed or
archived. A response that asks the user a question is also a completed turn.

The failure watchdog is an inference, not an exact disconnect event. For exact
`completed`, `interrupted`, and `failed` statuses, a client would need to own a
[Codex app-server](https://developers.openai.com/codex/app-server/) connection;
this lightweight project intentionally works with the existing desktop app
instead. See the official [Codex Hooks](https://developers.openai.com/codex/hooks/)
documentation for the prompt hook and trust model.

## Security

See [Security](docs/security.md). The short version:

- no third-party network service;
- no API key or webhook;
- only the conversation title—not full prompts or responses—is added to reminders;
- atomic config writes and timestamped backups;
- per-conversation, race-safe lifecycle state;
- safe refusal for unsupported config shapes; and
- uninstall restores only the notification and hook settings managed here.

## License

MIT

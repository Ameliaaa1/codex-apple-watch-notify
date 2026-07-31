# Troubleshooting

## No alert appears

1. Run `./test-notification.sh`.
2. Approve the macOS Reminders automation prompt.
3. Check `~/.codex/notifiers/apple-reminders/notifier.log`.
4. Confirm iCloud Reminders is enabled on both Mac and iPhone.
5. Open the iPhone Watch app and allow Reminders notifications.
6. Check Focus and notification-summary settings.
7. Restart Codex so it reloads `~/.codex/config.toml`.

## The alert appears on iPhone but not Apple Watch

Apple routes most notifications to one active device. When the iPhone is
unlocked, the alert generally stays on the iPhone. Lock the iPhone, keep the
Watch unlocked on your wrist, then run another test.

## Installer rejects the existing notify value

The automatic installer supports a top-level, one-line array of strings:

```toml
notify = ["/path/to/program", "argument"]
```

It intentionally rejects multiline arrays and unusual TOML forms. Convert the
existing value to the supported one-line form, rerun the installer, then check
that the previous notifier still works.

## No iCloud account error

Open System Settings → Apple Account → iCloud → See All, then enable
Reminders. Open the Reminders app once and rerun the test.

## Permission denied

Open System Settings → Privacy & Security → Automation and allow the terminal,
Python, or Codex to control Reminders. The exact responsible application shown
by macOS can vary between installation testing and a real Codex completion.

## Restore manually

The installer records a timestamped config backup next to
`~/.codex/config.toml`. Prefer `./uninstall.sh`, because it restores only the
managed `notify` value. Use the full backup only when the config itself has
become unreadable, and inspect both files before replacing anything.

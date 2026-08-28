# Changelog

## 0.2.1

- Include the Codex conversation name in completion and attention reminders.
- Rename completion alerts to “Codex turn ended” because the Codex notification
  event means a turn ended, not that the entire task succeeded.
- Give installation tests a distinct title that cannot be mistaken for a real
  task notification.

## 0.2.0

- Add a configurable watchdog that sends a cautious attention reminder when no
  completion signal arrives.
- Complete the previous reminder automatically when the user continues the same
  Codex conversation.
- Track reminders independently for parallel conversations and reject stale
  worker deliveries.
- Merge and safely remove a `UserPromptSubmit` hook without disturbing existing
  hooks.
- Add local settings for reminder delay, watchdog timeout, and lifecycle features.

## 0.1.0

- Send fixed-text Codex turn-completion notifications through Apple Reminders.
- Preserve an existing one-line Codex `notify` command during install/uninstall.

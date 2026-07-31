#!/usr/bin/env python3
"""Send Codex turn-complete notifications through Apple Reminders."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


INSTALL_DIR = Path(__file__).resolve().parent
STATE_PATH = INSTALL_DIR / "install-state.json"
LOG_PATH = INSTALL_DIR / "notifier.log"
MAX_LOG_BYTES = 64 * 1024
REMINDER_TITLE = "Codex task complete"
REMINDER_BODY = "Codex has finished the current turn."
REMINDER_LIST = "Codex"
REMINDER_DELAY_SECONDS = 30


def log(message: str) -> None:
    """Write small, content-free diagnostics without exposing Codex messages."""
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            LOG_PATH.replace(LOG_PATH.with_suffix(".log.old"))
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"{timestamp} {message}\n")
    except OSError:
        pass


def load_state() -> dict[str, Any]:
    try:
        value = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def forward_previous_notifier(payload: str, state: dict[str, Any]) -> None:
    """Preserve a notifier that existed before this project was installed."""
    command = state.get("previous_notify")
    if not (
        isinstance(command, list)
        and command
        and all(isinstance(item, str) for item in command)
    ):
        return

    try:
        subprocess.Popen(
            [*command, payload],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        log(f"previous-notifier-error type={type(exc).__name__}")


def apple_script(
    list_name: str = REMINDER_LIST,
    title: str = REMINDER_TITLE,
    body: str = REMINDER_BODY,
    delay_seconds: int = REMINDER_DELAY_SECONDS,
) -> str:
    """Build AppleScript using argv values instead of interpolating user data."""
    return f'''
on run argv
    set listName to item 1 of argv
    set reminderTitle to item 2 of argv
    set reminderBody to item 3 of argv
    set notificationTime to (current date) + {int(delay_seconds)}

    tell application "Reminders"
        set iCloudAccounts to every account whose name is "iCloud"
        if (count of iCloudAccounts) is 0 then
            error "No iCloud Reminders account is enabled"
        end if
        set targetAccount to item 1 of iCloudAccounts

        set matchingLists to every list of targetAccount whose name is listName
        if (count of matchingLists) is 0 then
            set targetList to make new list at end of lists of targetAccount ¬
                with properties {{name:listName}}
        else
            set targetList to item 1 of matchingLists
        end if

        set matchingReminders to every reminder of targetList ¬
            whose name is reminderTitle
        if (count of matchingReminders) is 0 then
            make new reminder at end of reminders of targetList with properties ¬
                {{name:reminderTitle, body:reminderBody, ¬
                 due date:notificationTime, remind me date:notificationTime}}
        else
            set targetReminder to item 1 of matchingReminders
            set completed of targetReminder to false
            set body of targetReminder to reminderBody
            set due date of targetReminder to notificationTime
            set remind me date of targetReminder to notificationTime
        end if
    end tell
end run
'''


def create_reminder(wait: bool = False) -> bool:
    command = [
        "osascript",
        "-e",
        apple_script(),
        REMINDER_LIST,
        REMINDER_TITLE,
        REMINDER_BODY,
    ]
    if not wait:
        try:
            with LOG_PATH.open("a", encoding="utf-8") as error_log:
                subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=error_log,
                    start_new_session=True,
                )
        except OSError as exc:
            log(f"reminder-error type={type(exc).__name__}")
            return False
        log("reminder-dispatched")
        return True

    try:
        result = subprocess.run(
            command,
            check=False,
            timeout=45,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"reminder-error type={type(exc).__name__}")
        return False

    if result.returncode != 0:
        detail = " ".join(result.stderr.strip().split())[-240:]
        log(f"reminder-error exit={result.returncode} detail={detail!r}")
        return False

    log("reminder-created")
    return True


def handle_payload(payload: str) -> int:
    state = load_state()
    forward_previous_notifier(payload, state)

    try:
        event = json.loads(payload)
    except json.JSONDecodeError:
        log("ignored-invalid-json")
        return 0

    if not isinstance(event, dict) or event.get("type") != "agent-turn-complete":
        log("ignored-unsupported-event")
        return 0

    return 0 if create_reminder() else 1


def main(argv: list[str]) -> int:
    if argv == ["--test"]:
        return 0 if create_reminder(wait=True) else 1
    if len(argv) != 1:
        print("usage: notifier.py '<codex-event-json>' | --test", file=sys.stderr)
        return 2
    return handle_payload(argv[0])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Send lifecycle-aware Codex notifications through Apple Reminders."""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


INSTALL_DIR = Path(__file__).resolve().parent
INSTALL_STATE_PATH = INSTALL_DIR / "install-state.json"
RUNTIME_STATE_PATH = INSTALL_DIR / "runtime-state.json"
RUNTIME_LOCK_PATH = INSTALL_DIR / "runtime-state.lock"
SETTINGS_PATH = INSTALL_DIR / "settings.json"
LOG_PATH = INSTALL_DIR / "notifier.log"
MAX_LOG_BYTES = 64 * 1024
REMINDER_LIST = "Codex"
SUCCESS_BODY = "This Codex turn has ended."
FAILURE_BODY = "No completion signal was received. Open Codex and retry if the task stopped."
TEST_TITLE = "Codex notification test"
TEST_BODY = "Setup test only — no Codex task was completed."
SUCCESS_PREFIX = "Codex turn ended"
FAILURE_PREFIX = "Codex may need attention"
DEFAULT_SETTINGS: dict[str, Any] = {
    "reminder_delay_seconds": 30,
    "failure_watchdog_enabled": True,
    "failure_timeout_minutes": 10,
    "complete_previous_on_prompt": True,
}
SESSION_RETENTION_SECONDS = 30 * 24 * 60 * 60
MAX_SESSION_NAME_LENGTH = 80


def codex_home() -> Path:
    configured = os.environ.get("CODEX_HOME")
    if configured:
        return Path(configured).expanduser()
    if INSTALL_DIR.name == "apple-reminders" and INSTALL_DIR.parent.name == "notifiers":
        return INSTALL_DIR.parent.parent
    return Path.home() / ".codex"


def normalize_session_name(value: str) -> str:
    normalized = " ".join(value.split())
    if len(normalized) <= MAX_SESSION_NAME_LENGTH:
        return normalized
    return normalized[: MAX_SESSION_NAME_LENGTH - 1].rstrip() + "…"


def read_session_name(session_id: str) -> str | None:
    """Read the user-visible name from Codex's local state, when available."""
    for database_path in (
        codex_home() / "state_5.sqlite",
        codex_home() / "sqlite" / "state_5.sqlite",
    ):
        if not database_path.is_file():
            continue
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(
                database_path.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=0.2,
            )
            try:
                row = connection.execute(
                    "SELECT COALESCE(NULLIF(name, ''), NULLIF(title, '')) "
                    "FROM threads WHERE id = ?",
                    (session_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                row = connection.execute(
                    "SELECT NULLIF(title, '') FROM threads WHERE id = ?",
                    (session_id,),
                ).fetchone()
        except sqlite3.Error:
            continue
        finally:
            if connection is not None:
                connection.close()
        if row and isinstance(row[0], str):
            name = normalize_session_name(row[0])
            if name:
                return name
    return None


def working_directory_name(cwd: Any) -> str | None:
    if not isinstance(cwd, str) or not cwd:
        return None
    name = normalize_session_name(Path(cwd).name)
    return name or None


def session_name(session_id: str, directory_name: str | None) -> str:
    stored_name = read_session_name(session_id)
    if stored_name:
        return stored_name
    if isinstance(directory_name, str) and directory_name:
        return normalize_session_name(directory_name)
    return f"session {session_id[:8]}"


def reminder_text(kind: str, conversation_name: str | None) -> tuple[str, str] | None:
    if kind == "test":
        return TEST_TITLE, TEST_BODY
    display_name = normalize_session_name(conversation_name or "Codex session")
    if kind == "success":
        return f"{SUCCESS_PREFIX} · {display_name}", SUCCESS_BODY
    if kind == "failure":
        return f"{FAILURE_PREFIX} · {display_name}", FAILURE_BODY
    return None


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


def load_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def load_settings() -> dict[str, Any]:
    settings = dict(DEFAULT_SETTINGS)
    candidate = load_json_object(SETTINGS_PATH)

    delay = candidate.get("reminder_delay_seconds")
    if isinstance(delay, int) and 0 <= delay <= 3600:
        settings["reminder_delay_seconds"] = delay

    timeout = candidate.get("failure_timeout_minutes")
    if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and 0 < timeout <= 1440:
        settings["failure_timeout_minutes"] = timeout

    for key in ("failure_watchdog_enabled", "complete_previous_on_prompt"):
        if isinstance(candidate.get(key), bool):
            settings[key] = candidate[key]
    return settings


@contextmanager
def locked_runtime_state() -> Iterator[dict[str, Any]]:
    RUNTIME_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with RUNTIME_LOCK_PATH.open("a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        state = load_json_object(RUNTIME_STATE_PATH)
        sessions = state.get("sessions")
        if not isinstance(sessions, dict):
            state["sessions"] = {}
        try:
            yield state
            atomic_write_json(RUNTIME_STATE_PATH, state)
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def prune_sessions(state: dict[str, Any], now: float) -> None:
    sessions = state.setdefault("sessions", {})
    stale = []
    for session_id, session in sessions.items():
        if not isinstance(session, dict):
            stale.append(session_id)
            continue
        updated_at = session.get("updated_at", session.get("started_at", 0))
        if not isinstance(updated_at, (int, float)) or now - updated_at > SESSION_RETENTION_SECONDS:
            stale.append(session_id)
    for session_id in stale:
        sessions.pop(session_id, None)


def load_install_state() -> dict[str, Any]:
    return load_json_object(INSTALL_STATE_PATH)


def forward_previous_notifier(payload: str, install_state: dict[str, Any]) -> None:
    """Preserve a notifier that existed before this project was installed."""
    command = install_state.get("previous_notify")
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


def reminder_upsert_script(delay_seconds: int) -> str:
    return f'''
on run argv
    set listName to item 1 of argv
    set reminderTitle to item 2 of argv
    set reminderBody to item 3 of argv
    set reminderId to item 4 of argv
    set notificationTime to (current date) + {int(delay_seconds)}

    tell application "Reminders"
        set targetReminder to missing value
        if reminderId is not "" then
            try
                set targetReminder to reminder id reminderId
            end try
        end if

        if targetReminder is missing value then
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
            set targetReminder to make new reminder at end of reminders of targetList ¬
                with properties {{name:reminderTitle, body:reminderBody}}
        end if

        set name of targetReminder to reminderTitle
        set body of targetReminder to reminderBody
        set completed of targetReminder to false
        set due date of targetReminder to notificationTime
        set remind me date of targetReminder to notificationTime
        return id of targetReminder
    end tell
end run
'''


def reminder_complete_script() -> str:
    return '''
on run argv
    set reminderId to item 1 of argv

    tell application "Reminders"
        set targetReminder to reminder id reminderId
        set completed of targetReminder to true
        return "completed-by-id"
    end tell
end run
'''


def run_osascript(script: str, arguments: list[str], timeout: int = 45) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            ["osascript", "-e", script, *arguments],
            check=False,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"reminder-error type={type(exc).__name__}")
        return False, ""
    if result.returncode != 0:
        detail = " ".join(result.stderr.strip().split())[-240:]
        log(f"reminder-error exit={result.returncode} detail={detail!r}")
        return False, ""
    return True, result.stdout.strip()


def complete_reminder(reminder_id: str) -> bool:
    ok, _ = run_osascript(
        reminder_complete_script(),
        [reminder_id],
    )
    log("reminder-completed" if ok else "reminder-complete-failed")
    return ok


def upsert_reminder(
    reminder_id: str | None,
    kind: str,
    delay_seconds: int,
    conversation_name: str | None = None,
) -> tuple[bool, str]:
    text = reminder_text(kind, conversation_name)
    if text is None:
        return False, ""
    title, body = text
    ok, output = run_osascript(
        reminder_upsert_script(delay_seconds),
        [REMINDER_LIST, title, body, reminder_id or ""],
    )
    reminder_id_out = output.removeprefix("reminder id ").strip()
    if ok and reminder_id_out:
        log(f"reminder-delivered kind={kind}")
        return True, reminder_id_out
    log(f"reminder-delivery-failed kind={kind}")
    return False, ""


def deliver_test_reminder() -> bool:
    """Reuse one manual-test reminder instead of creating a backlog."""
    session_id = "__manual_test__"
    with locked_runtime_state() as state:
        current = state["sessions"].get(session_id)
        reminder_id = current.get("reminder_id") if isinstance(current, dict) else None
        if not isinstance(reminder_id, str):
            reminder_id = None

    settings = load_settings()
    ok, delivered_id = upsert_reminder(
        reminder_id,
        "test",
        int(settings["reminder_delay_seconds"]),
    )
    if not ok:
        return False
    now = time.time()
    with locked_runtime_state() as state:
        state["sessions"][session_id] = {
            "status": "test",
            "reminder_id": delivered_id,
            "updated_at": now,
        }
    return True


def spawn_worker(arguments: list[str]) -> bool:
    try:
        with LOG_PATH.open("a", encoding="utf-8") as error_log:
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), *arguments],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=error_log,
                start_new_session=True,
            )
    except OSError as exc:
        log(f"worker-error type={type(exc).__name__}")
        return False
    return True


def handle_user_prompt_submit(payload: dict[str, Any]) -> int:
    if payload.get("hook_event_name") != "UserPromptSubmit":
        log("ignored-unexpected-hook")
        return 0
    session_id = payload.get("session_id")
    turn_id = payload.get("turn_id")
    if not isinstance(session_id, str) or not isinstance(turn_id, str):
        log("ignored-hook-missing-ids")
        return 0

    settings = load_settings()
    now = time.time()
    generation = uuid.uuid4().hex
    previous_reminder_id: str | None = None
    with locked_runtime_state() as state:
        prune_sessions(state, now)
        sessions = state["sessions"]
        previous = sessions.get(session_id)
        if isinstance(previous, dict) and isinstance(previous.get("reminder_id"), str):
            previous_reminder_id = previous["reminder_id"]
        sessions[session_id] = {
            "turn_id": turn_id,
            "generation": generation,
            "status": "running",
            "started_at": now,
            "updated_at": now,
            "reminder_id": previous_reminder_id,
            "directory_name": working_directory_name(payload.get("cwd")),
        }

    if settings["complete_previous_on_prompt"] and previous_reminder_id:
        spawn_worker(["--complete-reminder", previous_reminder_id])

    if settings["failure_watchdog_enabled"]:
        timeout_seconds = int(float(settings["failure_timeout_minutes"]) * 60)
        spawn_worker(
            ["--watchdog", session_id, turn_id, generation, str(timeout_seconds)]
        )
    log("turn-started")
    return 0


def handle_completion(payload_text: str) -> int:
    install_state = load_install_state()
    forward_previous_notifier(payload_text, install_state)
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        log("ignored-invalid-json")
        return 0
    if not isinstance(payload, dict) or payload.get("type") != "agent-turn-complete":
        log("ignored-unsupported-event")
        return 0

    session_id = payload.get("thread-id")
    turn_id = payload.get("turn-id")
    if not isinstance(session_id, str) or not isinstance(turn_id, str):
        log("ignored-completion-missing-ids")
        return 0

    now = time.time()
    generation = ""
    with locked_runtime_state() as state:
        prune_sessions(state, now)
        sessions = state["sessions"]
        current = sessions.get(session_id)
        if isinstance(current, dict) and current.get("turn_id") not in (None, turn_id):
            log("ignored-stale-completion")
            return 0
        if not isinstance(current, dict):
            current = {"turn_id": turn_id, "generation": uuid.uuid4().hex}
            sessions[session_id] = current
        generation = str(current.get("generation") or uuid.uuid4().hex)
        current["generation"] = generation
        current["status"] = "completed"
        current["updated_at"] = now
        directory_name = working_directory_name(payload.get("cwd"))
        if directory_name:
            current["directory_name"] = directory_name

    return 0 if spawn_worker(["--deliver", "success", session_id, turn_id, generation]) else 1


def run_watchdog(session_id: str, turn_id: str, generation: str, timeout_seconds: int) -> int:
    if timeout_seconds <= 0:
        return 0
    time.sleep(timeout_seconds)
    now = time.time()
    with locked_runtime_state() as state:
        current = state["sessions"].get(session_id)
        if not (
            isinstance(current, dict)
            and current.get("turn_id") == turn_id
            and current.get("generation") == generation
            and current.get("status") == "running"
        ):
            return 0
        current["status"] = "suspected_failed"
        current["updated_at"] = now
    return deliver_if_current("failure", session_id, turn_id, generation)


def deliver_if_current(kind: str, session_id: str, turn_id: str, generation: str) -> int:
    expected_status = "completed" if kind == "success" else "suspected_failed"
    settings = load_settings()
    with locked_runtime_state() as state:
        current = state["sessions"].get(session_id)
        if not (
            isinstance(current, dict)
            and current.get("turn_id") == turn_id
            and current.get("generation") == generation
            and current.get("status") == expected_status
        ):
            log(f"ignored-stale-delivery kind={kind}")
            return 0
        reminder_id = current.get("reminder_id")
        if not isinstance(reminder_id, str):
            reminder_id = None
        directory_name = (
            current.get("directory_name")
            if isinstance(current.get("directory_name"), str)
            else None
        )

    delay = int(settings["reminder_delay_seconds"]) if kind == "success" else 1
    conversation_name = session_name(session_id, directory_name)
    ok, delivered_id = upsert_reminder(reminder_id, kind, delay, conversation_name)
    if not ok:
        return 1

    stale = False
    with locked_runtime_state() as state:
        current = state["sessions"].get(session_id)
        if not (
            isinstance(current, dict)
            and current.get("turn_id") == turn_id
            and current.get("generation") == generation
            and current.get("status") == expected_status
        ):
            stale = True
        else:
            current["reminder_id"] = delivered_id
            current["updated_at"] = time.time()
    if stale:
        complete_reminder(delivered_id)
        log(f"completed-stale-delivery kind={kind}")
    return 0


def main(argv: list[str]) -> int:
    if argv == ["--test"]:
        return 0 if deliver_test_reminder() else 1
    if argv == ["--hook", "user-prompt-submit"]:
        try:
            payload = json.load(sys.stdin)
        except json.JSONDecodeError:
            log("ignored-invalid-hook-json")
            return 0
        return handle_user_prompt_submit(payload if isinstance(payload, dict) else {})
    if len(argv) == 2 and argv[0] == "--complete-reminder":
        return 0 if argv[1] and complete_reminder(argv[1]) else 2
    if len(argv) == 5 and argv[0] == "--watchdog":
        try:
            timeout_seconds = int(argv[4])
        except ValueError:
            return 2
        return run_watchdog(argv[1], argv[2], argv[3], timeout_seconds)
    if len(argv) == 5 and argv[0] == "--deliver":
        return deliver_if_current(argv[1], argv[2], argv[3], argv[4])
    if len(argv) == 1:
        return handle_completion(argv[0])
    print("usage: notifier.py '<codex-event-json>' | --hook user-prompt-submit | --test", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

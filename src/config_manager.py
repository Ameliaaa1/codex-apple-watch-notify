#!/usr/bin/env python3
"""Safely install and remove Codex notify and lifecycle-hook configuration."""

from __future__ import annotations

import argparse
import ast
import json
import os
import shlex
import shutil
import stat
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any


STATE_VERSION = 2
HOOK_EVENT = "UserPromptSubmit"


class ConfigError(RuntimeError):
    pass


def parse_notify_line(line: str) -> list[str]:
    left, separator, right = line.partition("=")
    if not separator or left.strip() != "notify":
        raise ConfigError("not a top-level notify assignment")
    try:
        value = ast.literal_eval(right.strip())
    except (SyntaxError, ValueError) as exc:
        raise ConfigError(
            "the existing notify value is not a supported one-line string array"
        ) from exc
    if not (
        isinstance(value, list)
        and value
        and all(isinstance(item, str) for item in value)
    ):
        raise ConfigError("notify must be a non-empty array of strings")
    return value


def find_notify(lines: list[str]) -> tuple[int | None, list[str] | None]:
    table_started = False
    found: tuple[int, list[str]] | None = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and not stripped.startswith("[["):
            table_started = True
        if line.lstrip().startswith("notify") and "=" in line:
            if table_started:
                raise ConfigError(
                    "notify appears inside or after a table; move it to the top level"
                )
            if found is not None:
                raise ConfigError("multiple notify assignments were found")
            found = (index, parse_notify_line(line))
    return found if found is not None else (None, None)


def render_notify(command: list[str]) -> str:
    return f"notify = {json.dumps(command, ensure_ascii=False)}\n"


def atomic_write(path: Path, text: str, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temporary_path, stat.S_IMODE(mode))
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def read_config(path: Path) -> tuple[list[str], int]:
    if not path.exists():
        return [], 0o600
    return path.read_text(encoding="utf-8").splitlines(keepends=True), path.stat().st_mode


def read_hooks(path: Path) -> tuple[dict[str, Any], int, bool]:
    if not path.exists():
        return {"hooks": {}}, 0o600, True
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} is not valid JSON") from exc
    if not isinstance(value, dict):
        raise ConfigError("hooks.json must contain a JSON object")
    hooks = value.get("hooks")
    if hooks is None:
        value["hooks"] = {}
    elif not isinstance(hooks, dict):
        raise ConfigError("hooks.json 'hooks' must be an object")
    return value, path.stat().st_mode, False


def is_our_notifier(command: list[str] | None, notifier_path: Path) -> bool:
    if not command or len(command) < 2:
        return False
    try:
        return Path(command[1]).expanduser().resolve() == notifier_path.resolve()
    except OSError:
        return False


def load_state(path: Path) -> dict[str, Any]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return state if isinstance(state, dict) else {}


def hook_command(python_path: Path, notifier_path: Path) -> str:
    return shlex.join(
        [
            str(python_path.resolve()),
            str(notifier_path.resolve()),
            "--hook",
            "user-prompt-submit",
        ]
    )


def hook_handler(command: str) -> dict[str, Any]:
    return {
        "type": "command",
        "command": command,
        "async": True,
        "timeout": 30,
        "statusMessage": "Acknowledging the previous Codex reminder",
    }


def remove_hook_command(document: dict[str, Any], commands: set[str]) -> int:
    hooks = document.get("hooks")
    if not isinstance(hooks, dict):
        return 0
    groups = hooks.get(HOOK_EVENT)
    if not isinstance(groups, list):
        return 0
    removed = 0
    remaining_groups: list[Any] = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            remaining_groups.append(group)
            continue
        handlers = []
        for handler in group["hooks"]:
            if isinstance(handler, dict) and handler.get("command") in commands:
                removed += 1
            else:
                handlers.append(handler)
        if handlers:
            updated_group = dict(group)
            updated_group["hooks"] = handlers
            remaining_groups.append(updated_group)
    if remaining_groups:
        hooks[HOOK_EVENT] = remaining_groups
    else:
        hooks.pop(HOOK_EVENT, None)
    return removed


def add_hook_command(document: dict[str, Any], command: str) -> None:
    hooks = document.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ConfigError("hooks.json 'hooks' must be an object")
    groups = hooks.setdefault(HOOK_EVENT, [])
    if not isinstance(groups, list):
        raise ConfigError(f"hooks.json '{HOOK_EVENT}' must be an array")
    groups.append({"hooks": [hook_handler(command)]})


def render_hooks(document: dict[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def make_backup(path: Path, timestamp: str) -> Path | None:
    if not path.exists():
        return None
    backup = path.with_name(f"{path.name}.backup-{timestamp}")
    shutil.copy2(path, backup)
    return backup


def install(
    config_path: Path,
    state_path: Path,
    notifier_path: Path,
    python_path: Path,
    hooks_path: Path | None = None,
) -> None:
    lines, config_mode = read_config(config_path)
    index, current_notify = find_notify(lines)
    old_state = load_state(state_path)

    if is_our_notifier(current_notify, notifier_path):
        previous_notify = old_state.get("previous_notify")
        if previous_notify is not None and not (
            isinstance(previous_notify, list)
            and all(isinstance(item, str) for item in previous_notify)
        ):
            raise ConfigError("the existing installation state is invalid")
    else:
        previous_notify = current_notify

    installed_notify = [str(python_path.resolve()), str(notifier_path.resolve())]
    new_line = render_notify(installed_notify)
    if index is None:
        if lines and lines[0].strip():
            lines.insert(0, "\n")
        lines.insert(0, new_line)
    else:
        lines[index] = new_line

    hooks_document: dict[str, Any] | None = None
    hooks_mode = 0o600
    hooks_created = False
    installed_hook_command: str | None = None
    if hooks_path is not None:
        hooks_document, hooks_mode, hooks_created = read_hooks(hooks_path)
        commands_to_remove = {
            command
            for command in (old_state.get("installed_hook_command"),)
            if isinstance(command, str)
        }
        installed_hook_command = hook_command(python_path, notifier_path)
        commands_to_remove.add(installed_hook_command)
        remove_hook_command(hooks_document, commands_to_remove)
        add_hook_command(hooks_document, installed_hook_command)

    config_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    config_backup = make_backup(config_path, timestamp)
    hooks_backup = make_backup(hooks_path, timestamp) if hooks_path else None

    original_config = config_path.read_text(encoding="utf-8") if config_path.exists() else None
    try:
        atomic_write(config_path, "".join(lines), config_mode)
        if hooks_path is not None and hooks_document is not None:
            atomic_write(hooks_path, render_hooks(hooks_document), hooks_mode)
    except Exception:
        if original_config is None:
            config_path.unlink(missing_ok=True)
        else:
            atomic_write(config_path, original_config, config_mode)
        raise

    state = {
        "state_version": STATE_VERSION,
        "installed_notify": installed_notify,
        "previous_notify": previous_notify,
        "config_path": str(config_path.resolve()),
        "config_backup_path": str(config_backup.resolve()) if config_backup else None,
        "hooks_path": str(hooks_path.resolve()) if hooks_path else None,
        "hooks_backup_path": str(hooks_backup.resolve()) if hooks_backup else None,
        "hooks_file_created": hooks_created,
        "installed_hook_command": installed_hook_command,
    }
    atomic_write(state_path, json.dumps(state, ensure_ascii=False, indent=2) + "\n", 0o600)


def uninstall(config_path: Path, state_path: Path, notifier_path: Path) -> bool:
    state = load_state(state_path)
    if not state:
        raise ConfigError("installation state was not found")

    lines, config_mode = read_config(config_path)
    index, current_notify = find_notify(lines)
    if not is_our_notifier(current_notify, notifier_path):
        raise ConfigError(
            "Codex notify no longer points to this project; config was left unchanged"
        )

    previous_notify = state.get("previous_notify")
    if previous_notify is None:
        if index is not None:
            del lines[index]
            if lines and not lines[0].strip():
                del lines[0]
    elif (
        isinstance(previous_notify, list)
        and previous_notify
        and all(isinstance(item, str) for item in previous_notify)
    ):
        assert index is not None
        lines[index] = render_notify(previous_notify)
    else:
        raise ConfigError("saved previous_notify is invalid")

    hooks_path_value = state.get("hooks_path")
    hook_command_value = state.get("installed_hook_command")
    hooks_path = Path(hooks_path_value) if isinstance(hooks_path_value, str) else None
    hooks_document: dict[str, Any] | None = None
    hooks_mode = 0o600
    remove_hooks_file = False
    if hooks_path is not None and hooks_path.exists() and isinstance(hook_command_value, str):
        hooks_document, hooks_mode, _ = read_hooks(hooks_path)
        remove_hook_command(hooks_document, {hook_command_value})
        hooks_value = hooks_document.get("hooks")
        remove_hooks_file = bool(state.get("hooks_file_created")) and hooks_value == {}

    atomic_write(config_path, "".join(lines), config_mode)
    if hooks_path is not None and hooks_document is not None:
        if remove_hooks_file:
            hooks_path.unlink(missing_ok=True)
        else:
            atomic_write(hooks_path, render_hooks(hooks_document), hooks_mode)
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "uninstall"):
        child = subparsers.add_parser(name)
        child.add_argument("--config", type=Path, required=True)
        child.add_argument("--state", type=Path, required=True)
        child.add_argument("--notifier", type=Path, required=True)
        if name == "install":
            child.add_argument("--python", type=Path, required=True)
            child.add_argument("--hooks", type=Path, required=True)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "install":
            install(args.config, args.state, args.notifier, args.python, args.hooks)
        else:
            uninstall(args.config, args.state, args.notifier)
    except (ConfigError, OSError, UnicodeError) as exc:
        print(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

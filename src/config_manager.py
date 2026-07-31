#!/usr/bin/env python3
"""Safely install and remove the Codex notify configuration."""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import stat
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any


STATE_VERSION = 1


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


def install(
    config_path: Path,
    state_path: Path,
    notifier_path: Path,
    python_path: Path,
) -> None:
    lines, mode = read_config(config_path)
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

    config_path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path: Path | None = None
    if config_path.exists():
        backup_path = config_path.with_name(f"{config_path.name}.backup-{timestamp}")
        shutil.copy2(config_path, backup_path)

    atomic_write(config_path, "".join(lines), mode)
    state = {
        "state_version": STATE_VERSION,
        "installed_notify": installed_notify,
        "previous_notify": previous_notify,
        "config_path": str(config_path.resolve()),
        "backup_path": str(backup_path.resolve()) if backup_path else None,
    }
    atomic_write(
        state_path,
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        0o600,
    )


def uninstall(config_path: Path, state_path: Path, notifier_path: Path) -> bool:
    state = load_state(state_path)
    if not state:
        raise ConfigError("installation state was not found")

    lines, mode = read_config(config_path)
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

    atomic_write(config_path, "".join(lines), mode)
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
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "install":
            install(args.config, args.state, args.notifier, args.python)
        else:
            uninstall(args.config, args.state, args.notifier)
    except (ConfigError, OSError, UnicodeError) as exc:
        print(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

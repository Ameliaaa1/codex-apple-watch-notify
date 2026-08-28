from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import notifier


class NotifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        replacements = {
            "INSTALL_STATE_PATH": self.root / "install-state.json",
            "RUNTIME_STATE_PATH": self.root / "runtime-state.json",
            "RUNTIME_LOCK_PATH": self.root / "runtime-state.lock",
            "SETTINGS_PATH": self.root / "settings.json",
            "LOG_PATH": self.root / "notifier.log",
        }
        self.patchers = [mock.patch.object(notifier, name, value) for name, value in replacements.items()]
        self.patchers.append(
            mock.patch.dict(notifier.os.environ, {"CODEX_HOME": str(self.root)})
        )
        for patcher in self.patchers:
            patcher.start()

    def tearDown(self) -> None:
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.temporary.cleanup()

    def runtime_state(self) -> dict:
        return json.loads(notifier.RUNTIME_STATE_PATH.read_text(encoding="utf-8"))

    def test_prompt_submit_completes_previous_and_starts_watchdog(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "thread-1": {
                        "turn_id": "old-turn",
                        "status": "completed",
                        "reminder_id": "old-reminder",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        payload = {
            "hook_event_name": "UserPromptSubmit",
            "session_id": "thread-1",
            "turn_id": "new-turn",
            "prompt": "private content must not be stored",
        }
        with mock.patch.object(notifier, "spawn_worker", return_value=True) as spawn:
            self.assertEqual(notifier.handle_user_prompt_submit(payload), 0)

        current = self.runtime_state()["sessions"]["thread-1"]
        self.assertEqual(current["turn_id"], "new-turn")
        self.assertEqual(current["status"], "running")
        self.assertEqual(current["reminder_id"], "old-reminder")
        self.assertNotIn("prompt", json.dumps(current))
        self.assertEqual(spawn.call_args_list[0].args[0], ["--complete-reminder", "old-reminder"])
        watchdog = spawn.call_args_list[1].args[0]
        self.assertEqual(watchdog[:3], ["--watchdog", "thread-1", "new-turn"])
        self.assertEqual(watchdog[-1], "600")

    def test_matching_completion_marks_turn_complete(self) -> None:
        with mock.patch.object(notifier, "spawn_worker", return_value=True) as spawn:
            notifier.handle_user_prompt_submit(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "thread-1",
                    "turn_id": "turn-1",
                }
            )
            spawn.reset_mock()
            result = notifier.handle_completion(
                json.dumps(
                    {
                        "type": "agent-turn-complete",
                        "thread-id": "thread-1",
                        "turn-id": "turn-1",
                    }
                )
            )
        self.assertEqual(result, 0)
        current = self.runtime_state()["sessions"]["thread-1"]
        self.assertEqual(current["status"], "completed")
        delivery = spawn.call_args.args[0]
        self.assertEqual(delivery[:4], ["--deliver", "success", "thread-1", "turn-1"])

    def test_first_prompt_does_not_complete_another_sessions_reminder(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "other-thread": {
                        "turn_id": "other-turn",
                        "status": "completed",
                        "reminder_id": "other-reminder",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        with mock.patch.object(notifier, "spawn_worker", return_value=True) as spawn:
            notifier.handle_user_prompt_submit(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "new-thread",
                    "turn_id": "new-turn",
                }
            )
        self.assertEqual(spawn.call_count, 1)
        self.assertEqual(spawn.call_args.args[0][0], "--watchdog")

    def test_stale_completion_does_not_alert(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "thread-1": {
                        "turn_id": "new-turn",
                        "generation": "new-generation",
                        "status": "running",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        with mock.patch.object(notifier, "spawn_worker") as spawn:
            result = notifier.handle_completion(
                json.dumps(
                    {
                        "type": "agent-turn-complete",
                        "thread-id": "thread-1",
                        "turn-id": "old-turn",
                    }
                )
            )
        self.assertEqual(result, 0)
        spawn.assert_not_called()
        self.assertEqual(self.runtime_state()["sessions"]["thread-1"]["status"], "running")

    def test_watchdog_alerts_only_for_current_running_turn(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "thread-1": {
                        "turn_id": "turn-1",
                        "generation": "generation-1",
                        "status": "running",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        with (
            mock.patch.object(notifier.time, "sleep"),
            mock.patch.object(notifier, "deliver_if_current", return_value=0) as deliver,
        ):
            result = notifier.run_watchdog("thread-1", "turn-1", "generation-1", 600)
        self.assertEqual(result, 0)
        self.assertEqual(
            self.runtime_state()["sessions"]["thread-1"]["status"], "suspected_failed"
        )
        deliver.assert_called_once_with("failure", "thread-1", "turn-1", "generation-1")

    def test_completed_turn_cancels_watchdog(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "thread-1": {
                        "turn_id": "turn-1",
                        "generation": "generation-1",
                        "status": "completed",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        with (
            mock.patch.object(notifier.time, "sleep"),
            mock.patch.object(notifier, "deliver_if_current") as deliver,
        ):
            result = notifier.run_watchdog("thread-1", "turn-1", "generation-1", 600)
        self.assertEqual(result, 0)
        deliver.assert_not_called()

    def test_delivery_records_reminder_id(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "thread-1": {
                        "turn_id": "turn-1",
                        "generation": "generation-1",
                        "status": "completed",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        with mock.patch.object(
            notifier, "upsert_reminder", return_value=(True, "reminder-1")
        ):
            result = notifier.deliver_if_current(
                "success", "thread-1", "turn-1", "generation-1"
            )
        self.assertEqual(result, 0)
        self.assertEqual(
            self.runtime_state()["sessions"]["thread-1"]["reminder_id"], "reminder-1"
        )

    def test_manual_test_reuses_its_reminder(self) -> None:
        notifier.atomic_write_json(
            notifier.RUNTIME_STATE_PATH,
            {
                "sessions": {
                    "__manual_test__": {
                        "status": "test",
                        "reminder_id": "test-reminder",
                        "updated_at": notifier.time.time(),
                    }
                }
            },
        )
        with mock.patch.object(
            notifier, "upsert_reminder", return_value=(True, "test-reminder")
        ) as upsert:
            self.assertTrue(notifier.deliver_test_reminder())
        upsert.assert_called_once_with("test-reminder", "test", 30)

    def test_session_name_prefers_user_name_from_local_state(self) -> None:
        database = sqlite3.connect(self.root / "state_5.sqlite")
        database.execute(
            "CREATE TABLE threads (id TEXT PRIMARY KEY, title TEXT, name TEXT)"
        )
        database.execute(
            "INSERT INTO threads (id, title, name) VALUES (?, ?, ?)",
            ("thread-1", "Generated title", "My renamed session"),
        )
        database.commit()
        database.close()
        self.assertEqual(
            notifier.session_name("thread-1", "project"),
            "My renamed session",
        )

    def test_session_name_falls_back_to_working_directory(self) -> None:
        self.assertEqual(
            notifier.session_name("thread-1", "my-project"),
            "my-project",
        )

    def test_only_directory_name_is_kept_for_fallback(self) -> None:
        with mock.patch.object(notifier, "spawn_worker", return_value=True):
            notifier.handle_user_prompt_submit(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "session_id": "thread-1",
                    "turn_id": "turn-1",
                    "cwd": "/private/work/my-project",
                }
            )
        current = self.runtime_state()["sessions"]["thread-1"]
        self.assertEqual(current["directory_name"], "my-project")
        self.assertNotIn("/private/work", json.dumps(current))

    def test_reminder_text_includes_session_name_and_accurate_status(self) -> None:
        title, body = notifier.reminder_text("success", "Fix checkout bug") or ("", "")
        self.assertEqual(title, "Codex turn ended · Fix checkout bug")
        self.assertEqual(body, "This Codex turn has ended.")
        self.assertNotIn("task complete", f"{title} {body}".lower())

    def test_manual_test_does_not_claim_a_task_completed(self) -> None:
        title, body = notifier.reminder_text("test", None) or ("", "")
        self.assertEqual(title, "Codex notification test")
        self.assertIn("no Codex task was completed", body)

    def test_invalid_json_is_ignored(self) -> None:
        with mock.patch.object(notifier, "spawn_worker") as spawn:
            self.assertEqual(notifier.handle_completion("not-json"), 0)
        spawn.assert_not_called()

    def test_scripts_do_not_embed_conversation_content(self) -> None:
        script = notifier.reminder_upsert_script(30)
        self.assertIn("item 2 of argv", script)
        self.assertNotIn("last-assistant-message", script)
        self.assertNotIn("input-messages", script)


if __name__ == "__main__":
    unittest.main()

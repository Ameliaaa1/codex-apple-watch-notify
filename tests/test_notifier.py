from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import notifier


class NotifierTests(unittest.TestCase):
    def test_turn_complete_creates_reminder(self) -> None:
        with (
            mock.patch.object(notifier, "load_state", return_value={}),
            mock.patch.object(notifier, "create_reminder", return_value=True) as create,
        ):
            result = notifier.handle_payload(
                json.dumps({"type": "agent-turn-complete"})
            )
        self.assertEqual(result, 0)
        create.assert_called_once_with()

    def test_other_event_does_not_create_reminder(self) -> None:
        with (
            mock.patch.object(notifier, "load_state", return_value={}),
            mock.patch.object(notifier, "create_reminder") as create,
            mock.patch.object(notifier, "log"),
        ):
            result = notifier.handle_payload(
                json.dumps({"type": "approval-requested"})
            )
        self.assertEqual(result, 0)
        create.assert_not_called()

    def test_invalid_json_is_ignored(self) -> None:
        with (
            mock.patch.object(notifier, "load_state", return_value={}),
            mock.patch.object(notifier, "create_reminder") as create,
            mock.patch.object(notifier, "log"),
        ):
            result = notifier.handle_payload("not-json")
        self.assertEqual(result, 0)
        create.assert_not_called()

    def test_apple_script_does_not_embed_message_content(self) -> None:
        script = notifier.apple_script()
        self.assertIn("item 2 of argv", script)
        self.assertNotIn("last-assistant-message", script)


if __name__ == "__main__":
    unittest.main()

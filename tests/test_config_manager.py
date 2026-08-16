from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import config_manager


class ConfigManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.config = self.root / "config.toml"
        self.state = self.root / "install-state.json"
        self.hooks = self.root / "hooks.json"
        self.notifier = self.root / "notifier.py"
        self.python = Path(sys.executable)
        self.notifier.write_text("# test\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_install_without_existing_notify(self) -> None:
        self.config.write_text('model = "gpt-test"\n', encoding="utf-8")
        config_manager.install(
            self.config, self.state, self.notifier, self.python
        )
        text = self.config.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("notify = "))
        self.assertIn('model = "gpt-test"', text)
        self.assertIsNone(json.loads(self.state.read_text())["previous_notify"])

    def test_install_preserves_existing_notify(self) -> None:
        original = ["/usr/bin/printf", "done"]
        self.config.write_text(
            f"{config_manager.render_notify(original)}model = \"gpt-test\"\n",
            encoding="utf-8",
        )
        config_manager.install(
            self.config, self.state, self.notifier, self.python
        )
        state = json.loads(self.state.read_text())
        self.assertEqual(state["previous_notify"], original)

    def test_uninstall_restores_existing_notify(self) -> None:
        original = ["/usr/bin/printf", "done"]
        original_text = (
            f"{config_manager.render_notify(original)}model = \"gpt-test\"\n"
        )
        self.config.write_text(original_text, encoding="utf-8")
        config_manager.install(
            self.config, self.state, self.notifier, self.python
        )
        config_manager.uninstall(self.config, self.state, self.notifier)
        self.assertEqual(self.config.read_text(encoding="utf-8"), original_text)

    def test_reinstall_does_not_chain_itself(self) -> None:
        original = ["/usr/bin/printf", "done"]
        self.config.write_text(
            config_manager.render_notify(original), encoding="utf-8"
        )
        config_manager.install(
            self.config, self.state, self.notifier, self.python
        )
        config_manager.install(
            self.config, self.state, self.notifier, self.python
        )
        state = json.loads(self.state.read_text())
        self.assertEqual(state["previous_notify"], original)

    def test_install_merges_user_prompt_hook(self) -> None:
        existing_handler = {
            "type": "command",
            "command": "/usr/bin/true",
        }
        self.hooks.write_text(
            json.dumps(
                {
                    "description": "user hooks",
                    "hooks": {
                        "UserPromptSubmit": [{"hooks": [existing_handler]}],
                        "Stop": [{"hooks": [existing_handler]}],
                    },
                }
            ),
            encoding="utf-8",
        )
        config_manager.install(
            self.config,
            self.state,
            self.notifier,
            self.python,
            self.hooks,
        )
        document = json.loads(self.hooks.read_text())
        groups = document["hooks"]["UserPromptSubmit"]
        commands = [handler["command"] for group in groups for handler in group["hooks"]]
        self.assertIn("/usr/bin/true", commands)
        self.assertEqual(sum("user-prompt-submit" in command for command in commands), 1)
        self.assertIn("Stop", document["hooks"])

    def test_reinstall_deduplicates_project_hook(self) -> None:
        config_manager.install(
            self.config, self.state, self.notifier, self.python, self.hooks
        )
        config_manager.install(
            self.config, self.state, self.notifier, self.python, self.hooks
        )
        document = json.loads(self.hooks.read_text())
        groups = document["hooks"]["UserPromptSubmit"]
        commands = [handler["command"] for group in groups for handler in group["hooks"]]
        self.assertEqual(sum("user-prompt-submit" in command for command in commands), 1)

    def test_uninstall_removes_only_project_hook(self) -> None:
        existing_handler = {"type": "command", "command": "/usr/bin/true"}
        self.hooks.write_text(
            json.dumps(
                {"hooks": {"UserPromptSubmit": [{"hooks": [existing_handler]}]}}
            ),
            encoding="utf-8",
        )
        original = ["/usr/bin/printf", "done"]
        self.config.write_text(config_manager.render_notify(original), encoding="utf-8")
        config_manager.install(
            self.config, self.state, self.notifier, self.python, self.hooks
        )
        config_manager.uninstall(self.config, self.state, self.notifier)
        document = json.loads(self.hooks.read_text())
        self.assertEqual(
            document["hooks"]["UserPromptSubmit"], [{"hooks": [existing_handler]}]
        )
        self.assertEqual(
            config_manager.find_notify(self.config.read_text().splitlines(keepends=True))[1],
            original,
        )

    def test_uninstall_removes_hooks_file_created_by_installer(self) -> None:
        config_manager.install(
            self.config, self.state, self.notifier, self.python, self.hooks
        )
        self.assertTrue(self.hooks.exists())
        config_manager.uninstall(self.config, self.state, self.notifier)
        self.assertFalse(self.hooks.exists())

    def test_complex_multiline_notify_fails_safely(self) -> None:
        self.config.write_text(
            'notify = [\n  "/usr/bin/printf",\n  "done",\n]\n',
            encoding="utf-8",
        )
        with self.assertRaises(config_manager.ConfigError):
            config_manager.install(
                self.config, self.state, self.notifier, self.python
            )


if __name__ == "__main__":
    unittest.main()

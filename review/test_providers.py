import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from providers import cli_answer


class ProviderTest(unittest.TestCase):
    @patch.dict("os.environ", {"OPENAI_API_KEY": "test", "ANTHROPIC_API_KEY": "test"})
    @patch("providers.shutil.which", side_effect=lambda name, path: name)
    @patch("providers._run")
    def test_account_login_and_prompt(self, run, which):
        def respond(command, cwd, env, prompt="", timeout=0):
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertNotIn("ANTHROPIC_API_KEY", env)
            if not prompt:
                if command[0] == "claude":
                    return SimpleNamespace(
                        returncode=0,
                        stdout=json.dumps(
                            {
                                "loggedIn": True,
                                "authMethod": "claude.ai",
                                "apiProvider": "firstParty",
                            }
                        ),
                    )
                return SimpleNamespace(
                    returncode=0, stdout="", stderr="Logged in using ChatGPT"
                )
            self.assertNotIn("打九索", str(command))
            self.assertIn("打九索", prompt)
            self.assertIn("前の質問", prompt)
            if command[0] == "codex":
                self.assertIn("read-only", command)
                self.assertIn("--ignore-user-config", command)
                self.assertIn("--ephemeral", command)
                Path(cwd, "answer.txt").write_text("回答")
            else:
                self.assertIn("--strict-mcp-config", command)
                self.assertEqual(command[command.index("--tools") + 1], "")
            return SimpleNamespace(returncode=0, stdout="回答")

        run.side_effect = respond
        for provider in ["codex", "claude"]:
            self.assertEqual(
                cli_answer(
                    provider,
                    {"実戦": "打九索"},
                    "なぜ？",
                    [{"role": "質問", "text": "前の質問"}],
                ),
                "回答",
            )

    @patch("providers.shutil.which", return_value="cli")
    @patch("providers._run")
    def test_reject_api_key_logins(self, run, which):
        for provider in ["codex", "claude"]:
            run.reset_mock()
            run.return_value = SimpleNamespace(
                returncode=0,
                stdout='{"loggedIn":true,"authMethod":"api_key"}',
                stderr="Logged in using an API key",
            )
            with self.assertRaisesRegex(RuntimeError, "ログイン"):
                cli_answer(provider, {}, "質問", [])
            run.assert_called_once()

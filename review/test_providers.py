import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from providers import (
    InvalidSelection,
    cli_answer,
    codex_models,
    codex_usage,
    token_usage,
)


class ProviderTest(unittest.TestCase):
    @patch(
        "providers.model_options",
        return_value={
            "codex": {"": ["low"], "gpt-test": ["high"]},
            "claude": {"": ["low"], "sonnet": ["medium", "max"]},
        },
    )
    @patch.dict("os.environ", {"OPENAI_API_KEY": "test", "ANTHROPIC_API_KEY": "test"})
    @patch("providers.shutil.which", side_effect=lambda name, path: name)
    @patch("providers._run")
    def test_account_login_and_prompt(self, run, which, models):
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
                self.assertIn("--json", command)
                Path(cwd, "answer.txt").write_text("回答")
                output = '{"type":"thread.started"}\n' + json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {
                            "input_tokens": 1000,
                            "cached_input_tokens": 800,
                            "output_tokens": 72,
                            "reasoning_output_tokens": 40,
                        },
                    }
                )
            else:
                self.assertIn("--strict-mcp-config", command)
                self.assertEqual(command[command.index("--tools") + 1], "")
                self.assertEqual(command[command.index("--output-format") + 1], "json")
                output = json.dumps(
                    {
                        "type": "result",
                        "result": "回答",
                        "is_error": False,
                        "usage": {
                            "input_tokens": 150,
                            "cache_read_input_tokens": 800,
                            "cache_creation_input_tokens": 50,
                            "output_tokens": 72,
                        },
                        "modelUsage": {
                            "sample": {"inputTokens": 150, "outputTokens": 72}
                        },
                    }
                )
            return SimpleNamespace(returncode=0, stdout=output)

        run.side_effect = respond
        for provider in ["codex", "claude"]:
            self.assertEqual(
                cli_answer(
                    provider,
                    {"実戦": "打九索"},
                    "なぜ？",
                    [{"role": "質問", "text": "前の質問"}],
                ),
                (
                    "回答",
                    {
                        "input_tokens": 1000,
                        "output_tokens": 72,
                        "cached_input_tokens": 800,
                        "cache_creation_input_tokens": 50
                        if provider == "claude"
                        else 0,
                    },
                ),
            )

            command = run.call_args.args[0]
            self.assertNotIn("--model", command)
            self.assertNotIn("--effort", command)
            self.assertFalse(
                any(x.startswith("model_reasoning_effort=") for x in command)
            )
            model, effort = (
                ("gpt-test", "high") if provider == "codex" else ("sonnet", "max")
            )
            cli_answer(
                provider,
                {"実戦": "打九索"},
                "なぜ？",
                [{"role": "質問", "text": "前の質問"}],
                model=model,
                effort=effort,
                style="結論から、200字以内。\n押し引き重視",
            )
            self.assertNotIn("押し引き重視", str(run.call_args.args[0]))
            data = json.loads(run.call_args.args[3].splitlines()[-1])
            self.assertEqual(
                data["希望する回答の書き方"], "結論から、200字以内。\n押し引き重視"
            )
            self.assertEqual(data["質問"], "なぜ？")
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--model") + 1], model)
            if provider == "codex":
                idx = command.index('model_reasoning_effort="high"')
                self.assertEqual(command[idx - 1], "-c")
            else:
                self.assertEqual(command[command.index("--effort") + 1], "max")

    def test_catalog_and_selection_validation(self):
        public = {
            "visibility": "list",
            "slug": "gpt-test",
            "supported_reasoning_levels": [{"effort": "low"}, {"effort": "xhigh"}],
        }
        models = codex_models(
            {
                "models": [
                    public,
                    {**public, "visibility": "hide", "slug": "hidden"},
                    {**public, "slug": "--help"},
                ]
            }
        )
        self.assertEqual(models, {"gpt-test": ["low", "xhigh"]})
        with (
            patch("providers.model_options", return_value={"codex": models}),
            patch("providers._run") as run,
        ):
            for model, effort in [
                ("gpt-test", "max"),
                ("hidden", "low"),
                ("--help", "low"),
                ([], "low"),
                ("gpt-test", None),
            ]:
                with self.assertRaises(InvalidSelection):
                    cli_answer("codex", {}, "質問", [], model=model, effort=effort)
            run.assert_not_called()

    @patch(
        "providers.model_options", return_value={"codex": {"": []}, "claude": {"": []}}
    )
    @patch("providers.shutil.which", return_value="cli")
    @patch("providers._run")
    def test_reject_api_key_logins(self, run, which, models):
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

    def test_missing_or_invalid_usage_is_unknown(self):
        self.assertIsNone(codex_usage('note\n{"type":"turn.completed"}'))
        for raw in (
            None,
            {},
            {"input_tokens": 1},
            {"input_tokens": -1, "output_tokens": 0},
            {"input_tokens": 3, "cached_input_tokens": 5, "output_tokens": 1},
            {"input_tokens": True, "output_tokens": 2},
        ):
            self.assertIsNone(token_usage(raw, "codex"))

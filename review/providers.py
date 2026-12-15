"""Run subscription-backed CLIs on a single, explicitly selected position."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from functools import cache
from pathlib import Path

CLI_NAMES = {"codex": "Codex CLI", "claude": "Claude Code"}
INSTRUCTIONS = """四人麻雀の牌譜を一緒に振り返るつもりで、自然な日本語で答えてください。
質問された点から書き始め、複数の問いにはそれぞれ答えます。打牌を比べるなら牌名を挙げ、
切った後の形や受入がどう変わるか、局面の数字とともに説明します。
あいさつ、質問への賛辞、結論の繰り返し、絵文字、Markdown は省きます。
渡された JSON の局面だけを根拠にし、ツール、ファイル、外部検索は使いません。
MAKA 評価は高いほど推奨されます。確率や点数に換算せず、評価のない候補は不明とします。
受入は見えている牌を引く前の種類数です。河には鳴かれた牌も含まれます。
牌譜から分かる事実と読みを区別し、MAKA の内部判断は断定しません。"""


EFFORTS = ("low", "medium", "high", "xhigh", "max")


def codex_models(catalog):
    """Keep only public model names and their supported effort levels."""
    models = {}
    if not isinstance(catalog, dict) or not isinstance(catalog.get("models"), list):
        return models
    for entry in catalog["models"]:
        if not isinstance(entry, dict) or entry.get("visibility") != "list":
            continue
        slug = entry.get("slug")
        levels = entry.get("supported_reasoning_levels")
        if not isinstance(slug, str) or not re.fullmatch(
            r"[a-z0-9][a-z0-9._-]{0,79}", slug
        ):
            continue
        if not isinstance(levels, list):
            continue
        models[slug] = [
            level["effort"]
            for level in levels
            if isinstance(level, dict)
            and level.get("effort")
            in (*EFFORTS, "minimal", "none", "ultra", "persistent")
        ]
    return models


@cache
def model_options():
    """Read Codex's visible catalog without refreshing it over the network."""
    try:
        cache = (
            Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
            / "models_cache.json"
        )
        models = codex_models(json.loads(cache.read_text(encoding="utf-8")))
    except (ValueError, OSError):
        models = {}
    if not models:
        try:
            bundled = subprocess.run(
                ["codex", "debug", "models", "--bundled"],
                capture_output=True,
                timeout=5,
                check=True,
            )
            models = codex_models(json.loads(bundled.stdout))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return {
        "codex": {"": EFFORTS[:4], **models},
        "claude": {
            alias: EFFORTS for alias in ("", "sonnet", "opus", "haiku", "fable")
        },
    }


class InvalidSelection(ValueError):
    """The selected model or effort is unavailable for this provider."""


def model_args(provider, model, effort):
    if not isinstance(model, str) or not isinstance(effort, str):
        raise InvalidSelection
    levels = model_options()[provider].get(model)
    if levels is None or (effort and effort not in levels):
        raise InvalidSelection
    args = ["--model", model] if model else []
    if effort:
        if provider == "codex":
            args.extend(["-c", f'model_reasoning_effort="{effort}"'])
        else:
            args.extend(["--effort", effort])
    return args


def _run(command, cwd, env, prompt="", timeout=10):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        input=prompt,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _logged_in(provider, binary, cwd, env):
    if provider == "codex":
        status = _run([binary, "login", "status"], cwd, env)
        return status.returncode == 0 and "Logged in using ChatGPT" in (
            status.stdout + status.stderr
        )
    status = _run([binary, "--restricted", "auth", "status", "--json"], cwd, env)
    try:
        auth = json.loads(status.stdout)
    except ValueError:
        return False
    return (
        status.returncode == 0
        and isinstance(auth, dict)
        and auth.get("loggedIn")
        and auth.get("authMethod") == "claude.ai"
        and auth.get("apiProvider") == "firstParty"
    )


def token_usage(raw, provider):
    """Count cached input once and keep missing usage distinct from zero."""
    if not isinstance(raw, dict):
        return None
    read_key = (
        "cache_read_input_tokens" if provider == "claude" else "cached_input_tokens"
    )
    inputs = raw.get("input_tokens")
    outputs = raw.get("output_tokens")
    read = raw.get(read_key, 0)
    written = raw.get("cache_creation_input_tokens", 0) if provider == "claude" else 0
    if any(type(n) is not int or n < 0 for n in (inputs, outputs, read, written)):
        return None
    if provider == "claude":
        inputs += read + written
    if read > inputs:
        return None
    return {
        "input_tokens": inputs,
        "output_tokens": outputs,
        "cached_input_tokens": read,
        "cache_creation_input_tokens": written,
    }


def codex_usage(stdout):
    for line in reversed(stdout.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            return token_usage(event.get("usage"), "codex")
    return None


def cli_answer(provider, facts, question, history, *, model="", effort="", style=""):
    options = model_args(provider, model, effort)
    name = CLI_NAMES[provider]
    # Finder launches with a minimal PATH. Never inherit API keys or provider overrides.
    env = {
        k: os.environ[k] for k in ("HOME", "USER", "LANG", "TMPDIR") if k in os.environ
    }
    env["PATH"] = os.pathsep.join(
        [
            os.environ.get("PATH", os.defpath),
            "/opt/homebrew/bin",
            "/usr/local/bin",
            str(Path.home() / ".local/bin"),
        ]
    )
    binary = shutil.which(provider, path=env["PATH"])
    if not binary:
        raise RuntimeError(
            f"{name} が見つかりません。インストール先を確認してください。"
        )
    request = {"局面": facts, "会話": history, "質問": question}
    if style:
        request["希望する回答の書き方"] = style
    payload = json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    with tempfile.TemporaryDirectory(prefix="mjcap-question-") as cwd:
        if not _logged_in(provider, binary, cwd, env):
            login = (
                "codex login（ChatGPT）"
                if provider == "codex"
                else "claude auth login（Claude.ai）"
            )
            raise RuntimeError(
                f"{name} のログインを確認できません。端末で {login} を実行してください。"
            )
        if provider == "codex":
            output = Path(cwd) / "answer.txt"
            command = [
                binary,
                "exec",
                "--ephemeral",
                "--json",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "-c",
                'approval_policy="never"',
                "-c",
                'web_search="disabled"',
                "--disable",
                "shell_tool",
                "--disable",
                "apps",
                "--disable",
                "plugins",
                "--disable",
                "hooks",
                "--disable",
                "multi_agent",
                *options,
                "--output-last-message",
                str(output),
                "-",
            ]
            result = _run(command, cwd, env, INSTRUCTIONS + "\n" + payload, timeout=120)
            usage = codex_usage(result.stdout)
            text = output.read_text(encoding="utf-8") if output.is_file() else ""
        else:
            command = [
                binary,
                "--print",
                "--output-format",
                "json",
                "--restricted",
                "--strict-mcp-config",
                "--tools",
                "",
                "--permission-mode",
                "dontAsk",
                "--disable-slash-commands",
                "--no-session-persistence",
                *options,
                "--system-prompt",
                INSTRUCTIONS,
            ]
            result = _run(command, cwd, env, payload, timeout=120)
            try:
                response = json.loads(result.stdout)
            except ValueError:
                response = None
            if not isinstance(response, dict) or response.get("is_error"):
                response = {}
            text = response.get("result")
            usage = token_usage(response.get("usage"), "claude")
        if result.returncode or not isinstance(text, str) or not text.strip():
            raise RuntimeError(
                f"{name} から回答を取得できません。モデル・Effort、ログイン、利用上限、CLIのバージョンを確認してください。"
            )
        return text.strip(), usage

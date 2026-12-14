"""Run subscription-backed CLIs on a single, explicitly selected position."""

import json
import os
import shutil
import subprocess
import tempfile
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


def cli_answer(provider, facts, question, history):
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
    payload = json.dumps(
        {"局面": facts, "会話": history, "質問": question}, ensure_ascii=False
    )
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
                "--output-last-message",
                str(output),
                "-",
            ]
            result = _run(command, cwd, env, INSTRUCTIONS + "\n" + payload, timeout=120)
            text = output.read_text(encoding="utf-8") if output.is_file() else ""
        else:
            command = [
                binary,
                "--print",
                "--restricted",
                "--strict-mcp-config",
                "--tools",
                "",
                "--permission-mode",
                "dontAsk",
                "--disable-slash-commands",
                "--no-session-persistence",
                "--system-prompt",
                INSTRUCTIONS,
            ]
            result = _run(command, cwd, env, payload, timeout=120)
            text = result.stdout
        if result.returncode or not text.strip():
            raise RuntimeError(
                f"{name} から回答を取得できません。ログイン、利用上限、CLIのバージョンを確認してください。"
            )
        return text.strip()

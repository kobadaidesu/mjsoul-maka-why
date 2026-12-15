"""Look up one replay and manage a single, user-started passive mjcap scan."""

import json
import mmap
import os
import re
import secrets
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from records import ROOT, load_games

GAMES_DIR = ROOT / "data/games"
GAME_ID = re.compile(r"[0-9]{6}-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
SHARE = re.compile(
    r"https://game\.mahjongsoul\.com/(?:index\.html)?\?paipu=("
    + GAME_ID.pattern
    + r")(?:_a[0-9]+)?",
    re.ASCII | re.IGNORECASE,
)
LOCK = threading.Lock()
current = None


def has_payload(path, needle):
    # Private JSONL journals store the original WebSocket payload as hex.
    # This is only a prefilter. The decoder verifies the game ID and binding.
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        return False
    with (
        path.open("rb") as source,
        mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        return data.find(needle) >= 0


def recover_game(game_id):
    captures = ROOT / "data/captures"
    evidence = ROOT / ".cache/mjcap"
    needle = game_id.encode("ascii").hex().encode("ascii")
    journals = sorted(
        captures.glob("*.jsonl"), key=lambda path: path.stat().st_mtime, reverse=True
    )
    candidates = (path for path in journals if has_payload(path, needle))
    metadata = list(evidence.glob("liqi/*.meta.json"))
    protocols = list(evidence.glob("protocol/*.json"))
    best = None
    GAMES_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=GAMES_DIR) as staging:
        for index, path in enumerate(candidates):
            if len(metadata) != 1 or len(protocols) != 1:
                return "evidence"
            target = Path(staging) / str(index)
            command = [
                ROOT / "bin/mjcap",
                "decode",
                "--game-uuid",
                game_id,
                "--liqi-meta",
                metadata[0],
                "--protocol",
                protocols[0],
                "--games-dir",
                target,
                "--login-from-captures",
                captures,
                path,
            ]
            result = subprocess.run(
                command,
                check=False,
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            file = target / (game_id + ".json")
            if result.returncode or not file.is_file():
                continue
            game = json.loads(file.read_bytes())["game"]
            if game.get("game_uuid") != game_id:
                continue
            if game.get("maka_uuid") == game_id:
                best = file
                break
            if best is None:
                best = file
        if best is not None:
            try:
                os.link(best, GAMES_DIR / best.name)
            except FileExistsError:
                pass
            return "saved"
    return "missing"


def take_link(path):
    # A single user click opens one validated share link in the dedicated profile.
    with LOCK:
        if not current or not current.link or path != "/open/" + current.ticket:
            return None
        link, current.link = current.link, None
        if current.stop.is_set() or time.monotonic() > current.expires:
            return None
        return link


class Scan:
    def __init__(self, game_id, link=None):
        self.ticket = secrets.token_hex(16) if link else None
        self.link = link
        self.expires = time.monotonic() + 20
        self.game_id = game_id
        self.state = "starting"
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.record = False
        self.report = False

    def progress(self, line):
        # Only consume progress markers from scripts/maka. Never forward logs.
        if line.startswith("[..] スキャン中"):
            self.state = "listening"
            self.ready.set()
        elif line.startswith("[rx] 牌譜 "):
            self.record = True
        elif line.startswith("[rx] MAKA 評価 "):
            self.report = True
        if self.report and self.record:
            self.stop.set()

    def run(self):
        try:
            GAMES_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=GAMES_DIR) as staging:
                self.capture(staging)
                path = self.game_id + ".json"
                try:
                    # Publish only the requested game, never overwrite another scan.
                    os.link(os.path.join(staging, path), GAMES_DIR / path)
                except FileExistsError:
                    pass
                except FileNotFoundError:
                    self.state = "mismatch" if self.record else "empty"
                    return
                self.state = "saved"
        except (OSError, subprocess.SubprocessError):
            self.state = "failed"
        finally:
            with LOCK:
                self.link = None

    def capture(self, staging):
        command = [ROOT / "scripts/maka", "--duration", "5m", "--games-dir", staging]
        env = os.environ.copy()
        env.pop("MJCAP_REVIEW_TICKET", None)
        if self.ticket:
            env["MJCAP_REVIEW_TICKET"] = self.ticket
            command.extend(["--replay-id", self.game_id])
        with subprocess.Popen(
            command,
            env=env,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        ) as proc:

            def read_progress():
                for line in proc.stderr:
                    self.progress(line)
                self.ready.set()
                self.stop.set()

            reader = threading.Thread(target=read_progress, daemon=True)
            reader.start()
            self.stop.wait(315)
            self.ready.wait(1 if self.ticket else 10)
            if proc.poll() is None and (self.state == "listening" or self.ticket):
                self.state = "decoding"
                proc.send_signal(signal.SIGINT)
            try:
                code = proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            reader.join()
            if code and (self.state == "starting" or self.record):
                raise subprocess.CalledProcessError(code, command)


def replay_request(req, register):
    global current
    game_id, action = req.get("id"), req.get("action")
    if not isinstance(game_id, str) or not GAME_ID.fullmatch(game_id):
        raise ValueError
    if action not in ("lookup", "start", "status", "finish"):
        raise ValueError
    with LOCK:
        stored = GAMES_DIR / (game_id + ".json")
        active = current and current.thread.is_alive()
        if (
            action == "lookup"
            and not stored.is_file()
            and not (active and current.game_id == game_id)
            and recover_game(game_id) == "evidence"
        ):
            return {"state": "evidence"}
        if stored.is_file():
            games = load_games(game_id)
            if not games:
                return {"state": "unsupported"}
            return register(games[0])
        if active:
            if current.game_id != game_id:
                return {"state": "busy"}
            if action == "finish":
                current.stop.set()
            return {"state": current.state, "record": current.record}
        if action == "start":
            link = req.get("link")
            if link is not None:
                match = (
                    SHARE.fullmatch(link)
                    if isinstance(link, str) and len(link) <= 300
                    else None
                )
                if not match or match[1].lower() != game_id:
                    raise ValueError
            current = Scan(game_id, link)
            current.thread = threading.Thread(target=current.run, daemon=True)
            current.thread.start()
            return {"state": "starting"}
        if action in ("status", "finish") and current and current.game_id == game_id:
            return {"state": current.state}
        return {"state": "missing"}

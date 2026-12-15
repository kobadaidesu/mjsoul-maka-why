"""Look up one replay and manage a single, user-started passive mjcap scan."""

import os
import re
import signal
import subprocess
import tempfile
import threading

from records import ROOT, load_games

GAMES_DIR = ROOT / "data/games"
GAME_ID = re.compile(r"[0-9]{6}-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
LOCK = threading.Lock()
current = None


class Scan:
    def __init__(self, game_id):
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

    def capture(self, staging):
        command = [ROOT / "scripts/maka", "--duration", "5m", "--games-dir", staging]
        with subprocess.Popen(
            command,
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
            self.ready.wait(10)
            if proc.poll() is None and self.state == "listening":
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
        if (GAMES_DIR / (game_id + ".json")).is_file():
            games = load_games(game_id)
            if not games:
                return {"state": "unsupported"}
            return register(games[0])
        if current and current.thread.is_alive():
            if current.game_id != game_id:
                return {"state": "busy"}
            if action == "finish":
                current.stop.set()
            return {"state": current.state, "record": current.record}
        if action == "start":
            current = Scan(game_id)
            current.thread = threading.Thread(target=current.run, daemon=True)
            current.thread.start()
            return {"state": "starting"}
        if action in ("status", "finish") and current and current.game_id == game_id:
            return {"state": current.state}
        return {"state": "missing"}

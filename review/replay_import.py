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
import weakref
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from records import ROOT, game_key, load_games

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


_locks = weakref.WeakValueDictionary()
_checked = OrderedDict()


def game_lock(game_id):
    with LOCK:
        return _locks.setdefault(game_id, threading.Lock())


def stamp(path):
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def sources():
    evidence = ROOT / ".cache/mjcap"
    paths = [
        *(ROOT / "data/captures").glob("*.jsonl"),
        *evidence.glob("liqi/*.meta.json"),
        *evidence.glob("protocol/*.json"),
    ]
    return tuple(sorted((path, stamp(path)) for path in paths if not path.is_symlink()))


@lru_cache(maxsize=512)
def contains_id(path, version, needle):
    # Include the file version in the key so growing journals are rescanned.
    return has_payload(path, needle)


def add_evaluation(stored, candidate):
    """Upgrade a saved game only when the original sequence and boards agree."""
    version = stamp(stored)
    document = json.loads(stored.read_bytes())
    old, new = document["game"], candidate["game"]
    if (
        old.get("maka_uuid")
        or new.get("maka_uuid") != stored.stem
        or old.get("game_uuid") != stored.stem
        or new.get("game_uuid") != stored.stem
        or document.get("schema_version") != candidate.get("schema_version")
        or old.get("record_version") != new.get("record_version")
        or old.get("seats") != new.get("seats")
        or not old.get("rounds")
        or len(old["rounds"]) != len(new["rounds"])
    ):
        return False
    for before, after in zip(old["rounds"], new["rounds"], strict=True):
        for field in (
            "hand_index",
            "first_action_index",
            "dealer_seat",
            "scores_start",
            "end_scores",
        ):
            if before.get(field) != after.get(field):
                return False
        if len(before["decisions"] or []) != len(after["decisions"] or []):
            return False
        for actual, updated in zip(
            before["decisions"] or [], after["decisions"] or [], strict=True
        ):
            if actual != {k: v for k, v in updated.items() if k != "maka"}:
                return False
            if "maka" in updated:
                actual["maka"] = updated["maka"]
        for field in ("maka_ratings", "maka_side_evaluations"):
            if field in after:
                before[field] = after[field]
        if after.get("issues"):
            before["issues"] = list(
                dict.fromkeys((before.get("issues") or []) + after["issues"])
            )
    if new.get("issues"):
        old["issues"] = list(dict.fromkeys((old.get("issues") or []) + new["issues"]))
    old["maka_uuid"] = stored.stem
    # Preserve self seat and capture time from the original reconstruction.
    with tempfile.TemporaryDirectory(dir=stored.parent) as staging:
        with tempfile.NamedTemporaryFile(dir=staging, delete=False) as out:
            out.write(json.dumps(document, ensure_ascii=False, indent=2).encode())
            out.flush()
            os.fsync(out.fileno())
        if stamp(stored) != version:
            return False
        Path(out.name).replace(stored)
    return True


def recover_game(game_id, snapshot=None):
    snapshot = sources() if snapshot is None else snapshot
    stored = GAMES_DIR / (game_id + ".json")
    upgrade = stored.is_file()
    needle = game_id.encode("ascii").hex().encode("ascii")
    metadata = [p for p, _ in snapshot if p.name.endswith(".meta.json")]
    protocols = [p for p, _ in snapshot if p.parent.name == "protocol"]
    candidates = [
        path
        for path, version in sorted(snapshot, key=lambda pair: -pair[1][2])
        if path.suffix == ".jsonl" and contains_id(path, version, needle)
    ]
    if not candidates:
        return "missing"
    if len(metadata) != 1 or len(protocols) != 1:
        return "evidence"
    GAMES_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=GAMES_DIR) as staging:

        def decode(path, report=None):
            target = Path(tempfile.mkdtemp(dir=staging)) / "games"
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
                ROOT / "data/captures",
            ]
            if report:
                command.extend(["--report-capture", report])
            result = subprocess.run(
                [*command, path],
                check=False,
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            file = target / stored.name
            if result.returncode or not file.is_file():
                return None
            doc = json.loads(file.read_bytes())
            if doc["game"].get("game_uuid") != game_id:
                return None
            if not upgrade:
                try:
                    os.link(file, stored)
                except FileExistsError:
                    pass
                return "saved"
            if doc["game"].get("maka_uuid") == game_id:
                return "saved" if add_evaluation(stored, doc) else "conflict"
            return "board"

        board = None
        for path in candidates:
            result = decode(path)
            if result == "saved":
                return result
            if result == "board" and board is None:
                board = path
        if board:
            for path in candidates:
                if path != board and decode(board, path) == "saved":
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
                file = Path(staging) / (self.game_id + ".json")
                with game_lock(self.game_id):
                    if not file.is_file():
                        self.state = "mismatch" if self.record else "empty"
                        return
                    stored = GAMES_DIR / file.name
                    try:
                        os.link(file, stored)
                    except FileExistsError:
                        add_evaluation(stored, json.loads(file.read_bytes()))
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


def recover_changed(game_id, stored):
    # Coalesce concurrent requests and retry an unsuccessful search only when
    # a journal, its binding, or the stored reconstruction changes.
    snapshot = sources()
    token = (stamp(stored) if stored.is_file() else None, snapshot)
    key = game_key(game_id)
    with LOCK:
        if _checked.get(key) == token:
            return "unchanged"
    state = recover_game(game_id, snapshot)
    if state == "missing":
        with LOCK:
            _checked[key] = token
            if len(_checked) > 64:
                _checked.popitem(last=False)
    return state


@lru_cache(maxsize=4)
def read_stored(stored, version):
    # Call under the per-game lock. A replacement inode invalidates this edition.
    return load_games(stored.stem)


@lru_cache(maxsize=64)
def saved_report(stored, version):
    game = json.loads(stored.read_bytes())["game"]
    if game.get("game_uuid") != stored.stem:
        raise ValueError
    return game.get("maka_uuid") == stored.stem


def refresh_game(req, register):
    # Background requests only carry an opaque key from the local viewer.
    key = req.get("key")
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError
    stored = next(
        (
            p
            for p in GAMES_DIR.glob("*.json")
            if GAME_ID.fullmatch(p.stem) and game_key(p.stem) == key
        ),
        None,
    )
    if not stored:
        return {"state": "missing"}
    with game_lock(stored.stem):
        # A second tab or an offline import may have updated the same file.
        if not saved_report(stored, stamp(stored)):
            state = recover_changed(stored.stem, stored)
            if state != "saved":
                return {"state": "evidence" if state == "evidence" else "unchanged"}
        games = read_stored(stored, stamp(stored))
        if not games:
            return {"state": "unsupported"}
        return register(games[0])


def replay_request(req, register):
    global current
    game_id, action = req.get("id"), req.get("action")
    if action in ("refresh", "stop"):
        with LOCK:
            receiving = bool(
                current
                and current.thread.is_alive()
                and not current.stop.is_set()
                and game_key(current.game_id) == req.get("key")
            )
            if action == "stop":
                if receiving:
                    current.stop.set()
                return {"state": "stopped"}
        result = refresh_game(req, register)
        if receiving:
            result["receiving"] = True
        return result
    if not isinstance(game_id, str) or not GAME_ID.fullmatch(game_id):
        raise ValueError
    if action not in ("lookup", "start", "status", "finish"):
        raise ValueError
    with game_lock(game_id):
        stored = GAMES_DIR / (game_id + ".json")
        with LOCK:
            active = current and current.thread.is_alive()
            same = active and current.game_id == game_id
            if same and action == "finish":
                current.stop.set()
            if same and not (action == "status" and current.record):
                return {"state": current.state, "record": current.record}
        if (
            not stored.is_file()
            and (action == "lookup" or same)
            and recover_changed(game_id, stored) == "evidence"
        ):
            return {"state": "evidence"}
        if stored.is_file():
            games = read_stored(stored, stamp(stored))
            if not games:
                return {"state": "unsupported"}
            if action != "start" or games[0].get("evaluated"):
                return register(games[0])
    with LOCK:
        if current and current.thread.is_alive():
            if current.game_id != game_id:
                return {"state": "busy"}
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

"""Read stored four-player discard decisions from the local mjcap MCP server."""

import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "review-qa"


sys.path.insert(0, str(ROOT / "internal"))
from privacy.replay import replay_key


def game_key(game_id):
    return replay_key(game_id, ROOT / "data/privacy.key")


def collect_games(call, game_id=None):
    games = []
    params = {"game_uuid": game_id} if game_id else {}
    for meta in call("list_games", params).get("games") or []:
        if game_id is not None and meta["game_uuid"] != game_id:
            continue
        if meta["seats"] != 4:
            continue
        date = "日時不明"
        if meta.get("start_time"):
            date = datetime.fromtimestamp(meta["start_time"]).strftime("%Y/%m/%d %H:%M")
        rounds = []
        for index in range(meta["rounds"]):
            hand = call(
                "get_round", {"game_uuid": meta["game_uuid"], "hand_index": index}
            )["round"]
            decisions = [
                d for d in hand.get("decisions") or [] if d.get("board_before")
            ]
            if decisions:
                rounds.append(
                    {
                        "hand_index": hand.get("hand_index", index),
                        "dealer_seat": hand["dealer_seat"],
                        "label": hand["label"],
                        "maka_ratings": hand.get("maka_ratings") or [],
                        "decisions": decisions,
                    }
                )
        if rounds:
            game = {
                "key": game_key(meta["game_uuid"]),
                "seats": 4,
                "self": meta.get("self_seat"),
                "date": date,
                "rounds": rounds,
                "evaluated": bool(meta.get("maka_joined")),
            }
            game["revision"] = hashlib.sha256(
                json.dumps(game, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()[:20]
            games.append(game)
    return games


def load_games(game_id=None):
    command = [ROOT / "bin/mjcap", "mcp", "--games-dir", ROOT / "data/games"]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8"
    ) as proc:
        sequence = 0

        def request(method, params, notify=False):
            nonlocal sequence
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notify:
                sequence += 1
                msg["id"] = sequence
            print(json.dumps(msg), file=proc.stdin, flush=True)
            if notify:
                return
            for line in proc.stdout:
                reply = json.loads(line)
                if "id" not in reply:
                    continue
                if reply["id"] != sequence or "result" not in reply:
                    raise RuntimeError(f"MCP request failed: {method}")
                return reply["result"]
            raise RuntimeError("mjcap stopped before sending a response")

        def call(name, args):
            result = request("tools/call", {"name": name, "arguments": args})
            if result.get("isError"):
                raise RuntimeError(f"mjcap failed: {name}")
            return result["structuredContent"]

        request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "local-review-table", "version": "1"},
            },
        )
        request("notifications/initialized", {}, notify=True)
        return collect_games(call, game_id)

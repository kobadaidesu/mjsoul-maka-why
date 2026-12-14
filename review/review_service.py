import json
import re
import subprocess
import sys
import threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from providers import CLI_NAMES, cli_answer
from records import CACHE

HTML = CACHE.parent / "mjcap-review-table.html"
PORT = 18749
HOST = f"127.0.0.1:{PORT}"
MODEL = threading.BoundedSemaphore(2)
SUITS = "mpsz"
HONORS = "東南西北白發中"
NUMBERS = "〇一二三四五六七八九"


def tile_name(tile):
    digit, suit = tile
    if suit == "z":
        return HONORS[int(digit) - 1]
    return ("赤五" if digit == "0" else NUMBERS[int(digit)]) + {
        "m": "萬",
        "p": "筒",
        "s": "索",
    }[suit]


def tile_index(tile):
    return 9 * SUITS.index(tile[1]) + (int(tile[0]) or 5) - 1


@lru_cache(maxsize=100000)
def standard(counts, sets, partial, pair):
    if not any(counts):
        return 8 - 2 * sets - min(partial, 4 - sets) - pair
    i = next(i for i, n in enumerate(counts) if n)

    def take(indices, s=0, t=0, p=0):
        rest = list(counts)
        for j in indices:
            rest[j] -= 1
        return standard(tuple(rest), sets + s, partial + t, pair + p)

    best = take([i])
    if counts[i] >= 3 and sets < 4:
        best = min(best, take([i] * 3, s=1))
    if counts[i] >= 2:
        if not pair:
            best = min(best, take([i] * 2, p=1))
        if partial < 4:
            best = min(best, take([i] * 2, t=1))
    if i < 27:
        if i % 9 <= 6 and counts[i + 1] and counts[i + 2] and sets < 4:
            best = min(best, take([i, i + 1, i + 2], s=1))
        for offset in (1, 2):
            if i % 9 + offset < 9 and counts[i + offset] and partial < 4:
                best = min(best, take([i, i + offset], t=1))
    return best


def shanten(counts, melds):
    result = standard(tuple(counts), melds, 0, 0)
    if melds == 0:
        terminals = [counts[i] for i in (0, 8, 9, 17, 18, 26, *range(27, 34))]
        result = min(
            result,
            6 - sum(n >= 2 for n in counts) + max(0, 7 - sum(n > 0 for n in counts)),
            13 - sum(n > 0 for n in terminals) - int(any(n >= 2 for n in terminals)),
        )
    return result


def shape(hand, discard):
    remaining = list(hand)
    remaining.remove(discard)
    counts = [0] * 34
    for tile in remaining:
        counts[tile_index(tile)] += 1
    melds = (13 - len(remaining)) // 3
    if len(remaining) not in (1, 4, 7, 10, 13):
        return None
    distance = shanten(counts, melds)
    improvements = []
    for i, n in enumerate(counts):
        if n >= 4:
            continue
        counts[i] += 1
        if shanten(counts, melds) < distance:
            improvements.append(tile_name(str(i % 9 + 1) + SUITS[i // 9]))
        counts[i] -= 1
    return {
        "向聴数": distance,
        "受入種類数": len(improvements),
        "形上の受入牌": improvements,
    }


def candidate_name(candidate):
    return (
        ("立直・" if candidate.get("riichi") else "打") + tile_name(candidate["tile"])
        if candidate.get("tile")
        else "カン"
        if candidate.get("kind") == "kan"
        else "その他の候補"
    )


def answer(g, r, d, q, history, provider="local"):
    board = d["board_before"]
    seat = d["seat"]
    m = d.get("maka") or {}
    cs = m.get("candidates") or []
    play = ("立直・" if d.get("riichi") else "打") + tile_name(d["discard"])
    facts = {
        "局": r["label"],
        "巡目": d["turn_index"],
        "席": "東南西北"[(seat - r["dealer_seat"]) % 4],
        "実戦": play,
        "実戦評価": m.get("actual_score"),
        "最高との差": m.get("score_delta_vs_best"),
        "ツモ": tile_name(d["draw"]) if d.get("draw") else None,
        "自分の手牌": [tile_name(t) for t in d["hand_before"]],
        "ドラ表示牌": [tile_name(t) for t in board["dora_indicators"]],
        "残り枚数": board["tiles_left"],
    }
    candidates = "、".join(f"{candidate_name(c)} {c['score']}" for c in cs)
    facts["MAKA候補"] = candidates or "評価記録なし"
    facts["各家"] = [
        {
            "席": "東南西北"[(s - r["dealer_seat"]) % 4],
            "点数": score,
            "立直": board["riichi_declared"][s],
            "河": [tile_name(t) for t in board["rivers"][s]],
            "副露": [
                [tile_name(t) for t in meld["tiles"]] for meld in board["melds"][s]
            ],
        }
        for s, score in enumerate(board["scores"])
    ]
    shapes = {
        tile_name(t): shape(d["hand_before"], t)
        for t in dict.fromkeys(
            [d["discard"]]
            + [c["tile"] for c in cs if c.get("tile") in d["hand_before"]]
        )
    }
    facts["打牌後の形（残り枚数未考慮）"] = shapes
    facts["最高評価の候補"] = [
        candidate_name(c) for c in cs if c["score"] == m.get("best_score")
    ]
    if provider != "local":
        if provider not in CLI_NAMES:
            raise ValueError("unknown provider")
        if not MODEL.acquire(blocking=False):
            raise RuntimeError("回答中です。少し待ってからもう一度お試しください。")
        try:
            return cli_answer(provider, facts, q, history)
        finally:
            MODEL.release()
    note = (
        "候補の評価は " + candidates + "。"
        if cs
        else "この打牌の MAKA 評価は記録されていません。"
    )
    delta = m.get("score_delta_vs_best")
    if delta is not None:
        note += f" 実戦の{play}は{m['actual_score']}で、" + (
            "最高評価と同点です。" if delta == 0 else f"最高評価との差は{delta}です。"
        )
    elif cs:
        note += f" 実戦の{play}は評価候補に含まれていません。"
    if q == "候補の評価差は？":
        return note
    if q.startswith("なぜ") and q.endswith("が推奨？") and cs:
        top = cs[0]
        if top.get("tile") and top["tile"] in d["hand_before"]:
            top_shape = shapes[tile_name(top["tile"])]
            actual = shapes[tile_name(d["discard"])]
            if top_shape and actual:

                def describe(v):
                    return (
                        "聴牌" if v["向聴数"] == 0 else f"{v['向聴数']}向聴"
                    ) + f"、形上の受入は{v['受入種類数']}種類"

                a = describe(top_shape)
                b = describe(actual)
                comparison = f"{candidate_name(top)}なら{a}です。"
                if top["tile"] != d["discard"]:
                    comparison += (
                        "実戦の打牌でもこの2つの指標は同じです。"
                        if a == b
                        else f"実戦の{play}なら{b}です。"
                    )
                return (
                    note
                    + "\n\n"
                    + comparison
                    + " 受入は見えている牌を差し引く前の種類数です。MAKA の判断理由そのものは牌譜に含まれません。"
                )
    prompt = (
        "直前の質問："
        + str([x["text"] for x in history if x["role"] == "質問"][-2:])
        + " 最後の質問："
        + q
    )
    if not (CACHE / "review-answer").is_file():
        raise RuntimeError(
            "自由質問には端末の言語モデルが必要です。評価差と推奨牌の比較を利用できます。"
        )
    if not MODEL.acquire(blocking=False):
        raise RuntimeError("回答中です。少し待ってからもう一度お試しください。")
    try:
        proc = subprocess.run(
            [CACHE / "review-answer"],
            input=prompt,
            text=True,
            capture_output=True,
            check=False,
            timeout=75,
        )
        if proc.returncode:
            raise RuntimeError(
                "端末の言語モデルが回答できませんでした。短い質問で再試行できます。"
            )
        token = re.search(
            r"\b(shape|acceptance|score|defense|board|other)\b", proc.stdout.lower()
        )
        intent = token[1] if token else "other"
        if q == "この手は何を狙う？":
            intent = "shape"
        if intent == "other":
            material = (
                json.dumps(facts, ensure_ascii=False)
                + "\n会話："
                + json.dumps(history, ensure_ascii=False)
                + "\n質問："
                + q
            )
            reply = subprocess.run(
                [CACHE / "review-answer", "--answer"],
                input=material,
                text=True,
                capture_output=True,
                check=False,
                timeout=75,
            )
            if reply.returncode or not reply.stdout.strip():
                raise RuntimeError(
                    "端末の言語モデルが回答できませんでした。別の表現で再試行できます。"
                )
            return "端末AIの見立て\n" + reply.stdout.strip()
    finally:
        MODEL.release()
    if intent == "score":
        return note
    if intent == "board":
        parts = [
            "ドラ表示牌は"
            + "・".join(facts["ドラ表示牌"])
            + "、残り"
            + str(facts["残り枚数"])
            + "枚です。"
        ]
        for player in facts["各家"]:
            parts.append(
                player["席"]
                + "家 "
                + str(player["点数"])
                + "点。河："
                + ("・".join(player["河"]) or "まだ打牌なし")
                + "。"
            )
        return "\n".join(parts)
    if intent == "defense":
        ready = [
            player
            for player in facts["各家"]
            if player["立直"] and player["席"] != facts["席"]
        ]
        if not ready:
            return "この打牌直前、他家の立直宣言はありません。副露やダマテンによる危険は残ります。MAKA の候補値だけから放銃率は求められません。"
        lines = []
        base = lambda t: ("5" + t[1]) if t[0] == "0" else t
        for player in ready:
            s = ("東南西北".index(player["席"]) + r["dealer_seat"]) % 4
            river = set(map(base, board["rivers"][s]))
            safe = [
                tile_name(t)
                for t in dict.fromkeys(d["hand_before"])
                if base(t) in river
            ]
            lines.append(
                player["席"]
                + "家が立直しています。その人の河に出ている自分の手牌（現物）は"
                + ("・".join(safe) if safe else "ありません")
                + "。"
            )
        return "\n".join(lines)
    if intent in ("shape", "acceptance"):
        requested = [
            t for t in dict.fromkeys(d["hand_before"]) if tile_name(t) in q or t in q
        ]
        compared = list(
            dict.fromkeys(
                requested
                + [c["tile"] for c in cs[:1] if c.get("tile")]
                + [d["discard"]]
            )
        )
        lines = []
        for tile in compared[:5]:
            v = shapes.get(tile_name(tile)) or shape(d["hand_before"], tile)
            if not v:
                continue
            form = "聴牌" if v["向聴数"] == 0 else str(v["向聴数"]) + "向聴"
            lines.append(
                "打"
                + tile_name(tile)
                + "は"
                + form
                + "で、受入は"
                + str(v["受入種類数"])
                + "種類。"
                + (
                    " " + "・".join(v["形上の受入牌"]) + "。"
                    if intent == "acceptance"
                    else ""
                )
            )
        if cs and cs[0].get("tile"):
            top = cs[0]["tile"]
            v = shapes.get(tile_name(top))
            other = shapes.get(tile_name(d["discard"]))
            if (
                v
                and other
                and v["向聴数"] == other["向聴数"]
                and v["受入種類数"] > other["受入種類数"]
            ):
                lines.insert(
                    0,
                    "手の進みやすさを見ると、"
                    + tile_name(top)
                    + "を切ると実戦と同じ向聴数のまま、次に手を進める牌が"
                    + str(v["受入種類数"] - other["受入種類数"])
                    + "種類増えます。",
                )
        return (
            "\n".join(lines)
            + "\n形上の受入を比較しています。河などに見えている枚数は差し引いていません。"
        )
    return "この質問について牌譜から確かめられる説明を用意できませんでした。この一打では候補の評価差、向聴数と受入、立直者への現物、河・点棒・ドラを調べられます。"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_payload(self, code, content, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def reply(self, code, obj):
        self.send_payload(
            code,
            json.dumps(obj, ensure_ascii=False).encode(),
            "application/json; charset=utf-8",
        )

    def do_GET(self):
        if self.headers.get("Host") != HOST or self.path != "/":
            return self.send_error(404)
        self.send_payload(200, PAGE, "text/html; charset=utf-8")

    def do_POST(self):
        if (
            self.path != "/ask"
            or self.headers.get("Host") != HOST
            or self.headers.get("Origin") != "http://" + HOST
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < size <= 16000
                or self.headers.get_content_type() != "application/json"
            ):
                raise ValueError
            req = json.loads(self.rfile.read(size))
            if not isinstance(req, dict) or not isinstance(req.get("question"), str):
                raise TypeError
            provider = req.get("provider", "local")
            if not isinstance(provider, str) or (
                provider != "local" and provider not in CLI_NAMES
            ):
                return self.reply(400, {"error": "回答先を確認してください。"})
            ids = req["position"]
            q = req["question"].strip()
            history = req.get("history", [])
            if (
                not 0 < len(q) <= 500
                or not isinstance(ids, list)
                or len(ids) != 3
                or not all(type(i) == int and i >= 0 for i in ids)
            ):
                raise ValueError
            if (
                not isinstance(history, list)
                or len(history) > 4
                or not all(
                    isinstance(x, dict)
                    and x.get("role") in ("質問", "回答")
                    and isinstance(x.get("text"), str)
                    and len(x["text"]) <= 800
                    for x in history
                )
            ):
                raise ValueError
            g = GAMES[ids[0]]
            r = g["rounds"][ids[1]]
            d = r["decisions"][ids[2]]
            response = answer(g, r, d, q, history, provider)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return self.reply(400, {"error": "質問または局面を読み取れませんでした。"})
        except subprocess.TimeoutExpired:
            return self.reply(
                504,
                {
                    "error": "回答がタイムアウトしました。質問を短くして再試行してください。"
                },
            )
        except (RuntimeError, OSError) as e:
            return self.reply(
                503,
                {
                    "error": str(e)
                    if isinstance(e, RuntimeError)
                    else "回答を取得できませんでした。再試行してください。"
                },
            )
        self.reply(200, {"answer": response, "provider": provider})


if __name__ == "__main__":
    if not HTML.is_file():
        sys.exit("Run npm run build in review/ before starting the server")
    PAGE = HTML.read_bytes()
    GAMES = json.loads(
        re.search(
            rb'<script id="records" type="application/json">(.*?)</script>', PAGE, re.S
        )[1]
    )
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        print(f"牌譜検討卓 http://{HOST}/", flush=True)
        server.serve_forever()

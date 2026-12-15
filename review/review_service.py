import json
import re
import subprocess
import sys
import threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from build import records_json, save_page
from providers import CLI_NAMES, InvalidSelection, cli_answer, token_usage
from records import CACHE
from replay_import import replay_request, take_link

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


ACCEPTANCE_NOTE = "受け入れは、河や副露に見えている枚数を引く前の種類数です。"


def describe_shape(play, values, show_tiles=True):
    distance = values["向聴数"]
    form = "聴牌" if distance == 0 else f"{distance}向聴"
    label = "待ち" if distance == 0 else "受け入れ"
    line = f"{play}なら{form}。{label}は{values['受入種類数']}種類"
    if show_tiles and values["形上の受入牌"]:
        line += "（" + "・".join(values["形上の受入牌"]) + "）"
    return line + "。"


def local_model(prompt, *, free=False):
    command = [CACHE / "review-answer", "--json"]
    if free:
        command.append("--answer")
    proc = subprocess.run(
        command, input=prompt, text=True, capture_output=True, check=False, timeout=75
    )
    if proc.returncode or not proc.stdout.strip():
        raise RuntimeError(
            "端末の言語モデルが回答できませんでした。短い質問で再試行できます。"
        )
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        # Earlier versions of the Swift helper return plain text.
        return proc.stdout.strip(), None
    if not isinstance(payload, dict) or not isinstance(payload.get("answer"), str):
        return proc.stdout.strip(), None
    return payload["answer"].strip(), token_usage(payload.get("usage"), "local")


def answer(g, r, d, q, history, provider="local", *, model="", effort="", style=""):
    if not isinstance(style, str) or len(style) > 800:
        raise ValueError("invalid answer style")
    if provider == "local" and (model != "" or effort != ""):
        raise InvalidSelection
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
            return cli_answer(
                provider, facts, q, history, model=model, effort=effort, style=style
            )
        finally:
            MODEL.release()
    delta = m.get("score_delta_vs_best")
    if delta is not None:
        note = f"{play}の評価は{m['actual_score']}。" + (
            "これが最高評価です。" if delta == 0 else f"最高評価との差は{delta}です。"
        )
    elif cs:
        note = f"{play}は評価候補に含まれていません。"
    else:
        note = "この打牌の MAKA 評価は記録されていません。"
    if cs:
        note += "\nMAKA　" + candidates
    no_model = token_usage({"input_tokens": 0, "output_tokens": 0}, "local")
    if q == "候補の評価差は？":
        return note, no_model
    if cs and cs[0].get("tile") in d["hand_before"]:
        top = cs[0]
        tile = tile_name(top["tile"])
        action = "を切って立直する" if top.get("riichi") else "を切る"
        if q in (f"{tile}{action}のはなぜ？", f"なぜ{candidate_name(top)}が推奨？"):
            top_shape = shapes[tile]
            actual = shapes[tile_name(d["discard"])]
            if top_shape and actual:
                lines = [describe_shape(candidate_name(top), top_shape)]
                if top["tile"] != d["discard"]:
                    lines.append(describe_shape(play, actual))
                caveat = (
                    ACCEPTANCE_NOTE
                    + "MAKA がこの打牌を選んだ理由は牌譜に残っていません。"
                )
                return "\n\n".join(["\n".join(lines), note, caveat]), no_model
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
        classification, usage = local_model(prompt)
        token = re.search(
            r"\b(shape|acceptance|score|defense|board|other)\b", classification.lower()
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
            if style:
                material += "\n希望する回答の書き方：" + style
            text, generation = local_model(material, free=True)
            if usage is None or generation is None:
                return text, None
            return text, {key: usage[key] + generation[key] for key in usage}
    finally:
        MODEL.release()
    if intent == "score":
        return note, usage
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
        return "\n".join(parts), usage
    if intent == "defense":
        ready = [
            player
            for player in facts["各家"]
            if player["立直"] and player["席"] != facts["席"]
        ]
        if not ready:
            return (
                "この時点で他家の立直はありません。鳴いている人やダマテンへの放銃はあり得ます。MAKA の評価だけでは放銃率は分かりません。",
                usage,
            )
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
            tiles = "・".join(safe) if safe else "ありません"
            lines.append(f"{player['席']}家の立直に対して、手牌の現物は{tiles}。")
        return "\n".join(lines), usage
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
            lines.append(
                describe_shape("打" + tile_name(tile), v, intent == "acceptance")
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
                    f"{play}と同じ向聴数で、打{tile_name(top)}のほうが"
                    f"受け入れは{v['受入種類数'] - other['受入種類数']}種類多くなります。",
                )
        return "\n".join(lines + [ACCEPTANCE_NOTE]), usage
    return (
        "この質問について牌譜から確かめられる説明を用意できませんでした。この一打では候補の評価差、向聴数と受入、立直者への現物、河・点棒・ドラを調べられます。",
        usage,
    )


RECORDS = re.compile(
    rb'(<script id="records" type="application/json">)(.*?)(</script>)', re.DOTALL
)


PAGE_LOCK = threading.Lock()
PREVIOUS = {}


def register_game(game, known, revisions=()):
    # Replace only a verified edition of the same game. Other tabs retain indices.
    global PAGE
    with PAGE_LOCK:
        if type(known) is not int or not 0 <= known <= len(GAMES):
            raise ValueError
        index = next(
            (i for i, g in enumerate(GAMES) if g["key"] == game["key"]), len(GAMES)
        )
        old = GAMES[index] if index < len(GAMES) else None
        if old and old["evaluated"] and not game["evaluated"]:
            game = old
        if old is None or old["revision"] != game["revision"]:
            games = GAMES.copy()
            games[index : index + 1] = [game]
            encoded = records_json(games).encode()
            page = RECORDS.sub(lambda m: m[1] + encoded + m[3], PAGE, count=1)
            save_page(page)
            if old is not None:
                PREVIOUS[old["key"]] = old
                if len(PREVIOUS) > 8:
                    PREVIOUS.pop(next(iter(PREVIOUS)))
            GAMES[index : index + 1] = [game]
            PAGE = page
        result = {"state": "ready", "index": index, "games": GAMES[known:]}
        if index < known and game["revision"] not in revisions:
            result["updated"] = game
        return result


def question_position(ids, ref):
    if ref is None:
        game = GAMES[ids[0]]
        hand = game["rounds"][ids[1]]
        return game, hand, hand["decisions"][ids[2]]
    with PAGE_LOCK:
        game = GAMES[ids[0]]
        if game["key"] != ref["key"]:
            raise ValueError
        if game["revision"] != ref["revision"]:
            game = PREVIOUS.get(ref["key"])
        if not game or game["revision"] != ref["revision"]:
            raise ValueError
    for hand in game["rounds"]:
        if hand["hand_index"] == ref["hand"]:
            for turn in hand["decisions"]:
                if turn["action_index"] == ref["action"]:
                    return game, hand, turn
    raise ValueError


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
        if self.headers.get("Host") != HOST:
            return self.send_error(404)
        if self.path == "/":
            return self.send_payload(200, PAGE, "text/html; charset=utf-8")
        link = take_link(self.path)
        if not link:
            return self.send_error(404)
        self.send_response(302)
        self.send_header("Location", link)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        if (
            self.path not in ("/ask", "/replay")
            or self.headers.get("Host") != HOST
            or self.headers.get("Origin") != "http://" + HOST
        ):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < size <= 20000
                or self.headers.get_content_type() != "application/json"
            ):
                raise ValueError
            req = json.loads(self.rfile.read(size))
            if not isinstance(req, dict):
                raise TypeError
            if self.path == "/replay":
                revisions = req.get("revisions", [])
                if not isinstance(revisions, list):
                    raise ValueError
                result = replay_request(
                    req, lambda game: register_game(game, req.get("known"), revisions)
                )
                return self.reply(200, result)
            if not isinstance(req.get("question"), str):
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
            g, r, d = question_position(ids, req.get("ref"))
            response, usage = answer(
                g,
                r,
                d,
                q,
                history,
                provider,
                model=req.get("model", ""),
                effort=req.get("effort", ""),
                style=req.get("style", ""),
            )
        except InvalidSelection:
            return self.reply(
                400, {"error": "モデルと Effort の組み合わせを確認してください。"}
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            if self.path == "/replay":
                return self.reply(
                    400, {"error": "牌譜URLを確認し、ページを再読み込みしてください。"}
                )
            return self.reply(400, {"error": "質問または局面を読み取れませんでした。"})
        except subprocess.TimeoutExpired:
            return self.reply(
                504,
                {
                    "error": "回答がタイムアウトしました。質問を短くして再試行してください。"
                },
            )
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            if self.path == "/replay":
                return self.reply(
                    503, {"error": "保存した牌譜を読み込めませんでした。"}
                )
            return self.reply(
                503,
                {
                    "error": str(e)
                    if isinstance(e, RuntimeError)
                    else "回答を取得できませんでした。再試行してください。"
                },
            )
        self.reply(
            200,
            {
                "answer": response,
                "provider": provider,
                "usage": usage,
                "revision": g.get("revision"),
            },
        )


if __name__ == "__main__":
    if not HTML.is_file():
        sys.exit("Run npm run build in review/ before starting the server")
    PAGE = HTML.read_bytes()
    GAMES = json.loads(RECORDS.search(PAGE)[2])
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        print(f"牌譜検討卓 http://{HOST}/", flush=True)
        server.serve_forever()

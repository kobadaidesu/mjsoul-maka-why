import unittest
from types import SimpleNamespace
from unittest.mock import patch

from review_service import answer, shape, tile_index


class ReviewTest(unittest.TestCase):
    def test_closed_hand_and_red_five(self):
        tiles = "1m 2m 3m 4m 0m 6m 1p 2p 3p 7s 8s 9s 1z 2z".split()
        self.assertEqual(tile_index("0m"), tile_index("5m"))
        self.assertEqual(
            shape(tiles, "2z"),
            {"向聴数": 0, "受入種類数": 1, "形上の受入牌": ["東"]},
        )

    def test_open_hand(self):
        tiles = "2s 3s 4s 5p 6p 7p 1z 1z 1z 7z 2m".split()
        self.assertEqual(shape(tiles, "2m")["形上の受入牌"], ["中"])

    def test_comparisons_without_model(self):
        turn = {
            "seat": 0,
            "turn_index": 1,
            "discard": "5s",
            "hand_before": "1m 2m 3m 4m 5m 6m 1p 2p 3p 7s 8s 9s 1z 5s".split(),
            "board_before": {
                "scores": [25000] * 4,
                "tiles_left": 69,
                "dora_indicators": ["7z"],
                "riichi_declared": [False] * 4,
                "rivers": [[], [], [], []],
                "melds": [[], [], [], []],
            },
        }

        def ask(q):
            text, usage = answer(
                {}, {"label": "東1局0本場", "dealer_seat": 0}, turn, q, []
            )
            self.assertEqual(usage["input_tokens"] + usage["output_tokens"], 0)
            return text

        self.assertIn("評価は記録されていません", ask("候補の評価差は？"))
        turn["maka"] = {"candidates": [{"tile": "1z", "score": 52}], "best_score": 52}
        self.assertIn("評価候補に含まれていません", ask("候補の評価差は？"))
        turn["maka"]["candidates"].append({"tile": "5s", "score": 4})
        turn["maka"].update(actual_score=4, score_delta_vs_best=48)
        self.assertIn("最高評価との差は48", ask("候補の評価差は？"))
        comparison = ask("東を切るのはなぜ？")
        self.assertEqual(ask("なぜ打東が推奨？"), comparison)
        for detail in (
            "打東なら聴牌。待ちは1種類（五索）",
            "打五索なら聴牌。待ちは1種類（東）",
            "打東 52、打五索 4",
            "最高評価との差は48",
            "見えている枚数を引く前",
            "理由は牌譜に残っていません",
        ):
            self.assertIn(detail, comparison)

        with (
            patch("pathlib.Path.is_file", return_value=True),
            patch("review_service.subprocess.run") as run,
        ):
            run.side_effect = [
                SimpleNamespace(
                    returncode=0,
                    stdout='{"answer":"other","usage":{"input_tokens":45,"output_tokens":2}}',
                ),
                SimpleNamespace(
                    returncode=0,
                    stdout='{"answer":"回答","usage":{"input_tokens":300,"output_tokens":80,"cached_input_tokens":30}}',
                ),
                SimpleNamespace(returncode=0, stdout="score"),
            ]
            args = ({}, {"label": "東1局", "dealer_seat": 0}, turn, "どう考える？", [])
            text, usage = answer(*args, style="200字以内")
            self.assertNotIn("200字以内", run.call_args_list[0].kwargs["input"])
            self.assertIn("200字以内", run.call_args_list[1].kwargs["input"])
            self.assertEqual(text, "回答")
            self.assertEqual(
                usage,
                {
                    "input_tokens": 345,
                    "output_tokens": 82,
                    "cached_input_tokens": 30,
                    "cache_creation_input_tokens": 0,
                },
            )
            text, usage = answer(*args)
            self.assertIn("最高評価との差は48", text)
            self.assertIsNone(usage)

        with patch(
            "review_service.cli_answer", return_value=("CLI回答", None)
        ) as reply:
            for provider in ("codex", "claude"):
                result = answer(
                    {"game_uuid": "private"},
                    {"label": "東1局", "dealer_seat": 0},
                    turn,
                    "候補の評価差は？",
                    [],
                    provider,
                    model="chosen",
                    style="牌効率を中心に",
                    effort="low",
                )
                self.assertEqual(result, ("CLI回答", None))
                self.assertEqual(
                    reply.call_args.kwargs,
                    {"model": "chosen", "effort": "low", "style": "牌効率を中心に"},
                )
                name, facts, _, _ = reply.call_args.args
                self.assertEqual(name, provider)
                self.assertEqual(facts["最高との差"], 48)
                self.assertEqual(facts["最高評価の候補"], ["打東"])
                self.assertNotIn("game_uuid", facts)
            with self.assertRaises(ValueError):
                answer(
                    {},
                    {"label": "東1局", "dealer_seat": 0},
                    turn,
                    "質問",
                    [],
                    "invalid",
                )
            for style in ([], "長" * 801):
                with self.assertRaises(ValueError):
                    answer(*args, "claude", style=style)
            self.assertEqual(reply.call_count, 2)

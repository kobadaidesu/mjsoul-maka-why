import unittest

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
            return answer({}, {"label": "東1局0本場", "dealer_seat": 0}, turn, q, [])

        self.assertIn("評価は記録されていません", ask("候補の評価差は？"))
        turn["maka"] = {"candidates": [{"tile": "1z", "score": 52}], "best_score": 52}
        self.assertIn("評価候補に含まれていません", ask("候補の評価差は？"))
        turn["maka"]["candidates"].append({"tile": "5s", "score": 4})
        turn["maka"].update(actual_score=4, score_delta_vs_best=48)
        self.assertIn("最高評価との差は48", ask("候補の評価差は？"))
        self.assertIn("聴牌", ask("なぜ打東が推奨？"))

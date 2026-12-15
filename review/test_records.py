import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from records import collect_games


class RecordsTest(unittest.TestCase):
    def test_repeat_dealer_and_missing_boards(self):
        calls = []

        def call(tool, args):
            if tool == "list_games":
                return {
                    "games": [
                        {
                            "game_uuid": "synthetic",
                            "seats": 4,
                            "rounds": 3,
                            "self_seat": 0,
                        },
                        {"game_uuid": "other", "seats": 3, "rounds": 1},
                    ]
                }
            self.assertEqual(tool, "get_round")
            index = args["hand_index"]
            calls.append(index)
            board = {"scores": [25000] * 4}
            return {
                "round": {
                    "dealer_seat": 0,
                    "label": f"東1局{index}本場",
                    "decisions": [{}] if index == 1 else [{"board_before": board}],
                }
            }

        with tempfile.TemporaryDirectory() as tmp, patch("records.ROOT", Path(tmp)):
            games = collect_games(call)
            self.assertEqual(games[0]["key"], collect_games(call)[0]["key"])
            self.assertEqual(
                (Path(tmp) / "data/privacy.key").stat().st_mode & 0o777, 0o600
            )
            self.assertEqual([r["hand_index"] for r in games[0]["rounds"]], [0, 2])
        self.assertEqual(calls, [0, 1, 2] * 2)
        self.assertEqual(len(games), 1)
        self.assertNotIn("game_uuid", games[0])
        self.assertEqual(games[0]["self"], 0)
        self.assertEqual(
            [r["label"] for r in games[0]["rounds"]], ["東1局0本場", "東1局2本場"]
        )

    def test_no_games(self):
        self.assertEqual(collect_games(lambda *_: {"games": None}), [])

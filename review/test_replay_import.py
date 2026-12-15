import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import replay_import as replay
import review_service as service
from records import collect_games

GAME = "260101-01234567-0000-1111-2222-333333333333"
OTHER = "260101-89abcdef-0000-1111-2222-444444444444"


class ImportTest(unittest.TestCase):
    def test_find_matching_game_only(self):
        def call(tool, args):
            if tool == "list_games":
                return {
                    "games": [
                        {"game_uuid": key, "seats": 4, "rounds": 1}
                        for key in (OTHER, GAME)
                    ]
                }
            self.assertEqual(args["game_uuid"], GAME)
            return {
                "round": {
                    "dealer_seat": 0,
                    "label": "東1局",
                    "decisions": [{"board_before": {"scores": [25000] * 4}}],
                }
            }

        games = collect_games(call, GAME)
        self.assertEqual(len(games), 1)
        self.assertNotIn(GAME, json.dumps(games))

    def test_lookup_and_input_validation(self):
        def request(key):
            return replay.replay_request({"id": key, "action": "lookup"}, lambda x: x)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(replay, "GAMES_DIR", Path(tmp)),
        ):
            for key in ("../" + GAME, GAME + "_a123", GAME + "\n", "", None):
                with self.assertRaises(ValueError):
                    request(key)
            self.assertEqual(request(GAME)["state"], "missing")
            (Path(tmp) / (GAME + ".json")).touch()
            with patch.object(replay, "load_games", return_value=[]) as load:
                self.assertEqual(request(GAME)["state"], "unsupported")
                load.assert_called_once_with(GAME)

    def test_passive_import(self):
        def capture(scan, staging):
            scan.progress("[..] スキャン中")
            scan.progress("[rx] 牌譜 1 件目を受信")
            self.assertFalse(scan.stop.is_set())
            scan.progress("[rx] MAKA 評価 1 件目を受信")
            self.assertTrue(scan.stop.is_set())
            (Path(staging) / (GAME + ".json")).write_text("synthetic")

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(replay, "GAMES_DIR", Path(tmp)),
            patch.object(replay.Scan, "capture", capture),
        ):
            scan = replay.Scan(OTHER)
            scan.run()
            self.assertEqual(scan.state, "mismatch")
            self.assertFalse(list(Path(tmp).iterdir()))
            scan = replay.Scan(GAME)
            scan.run()
            self.assertEqual(scan.state, "saved")
            self.assertEqual((Path(tmp) / (GAME + ".json")).read_text(), "synthetic")

    def test_refresh_preserves_existing_positions(self):
        page = b'<script id="records" type="application/json">[{}]</script>'
        with (
            patch.object(service, "PAGE", page, create=True),
            patch.object(service, "GAMES", [{}], create=True),
            patch.object(service, "save_page") as save,
        ):
            game = {"date": "</script>"}
            result = service.register_game(game, 1)
            self.assertEqual(result, {"index": 1, "state": "ready", "games": [game]})
            self.assertEqual(
                json.loads(service.RECORDS.search(service.PAGE)[2]), [{}, game]
            )
            self.assertEqual(service.register_game(game, 2)["games"], [])
            save.assert_called_once()
            self.assertEqual(service.register_game(game, 1)["games"], [game])

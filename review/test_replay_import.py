import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import replay_import as replay
import review_service as service
from records import collect_games

GAME = "260101-01234567-0000-1111-2222-333333333333"
OTHER = "260101-89abcdef-0000-1111-2222-444444444444"


class ImportTest(unittest.TestCase):
    def setUp(self):
        replay._checked.clear()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        secret = patch("records.ROOT", Path(temp.name))
        secret.start()
        self.addCleanup(secret.stop)

    def test_find_matching_game_only(self):
        def call(tool, args):
            if tool == "list_games":
                self.assertEqual(args, {"game_uuid": GAME})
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
            patch.object(replay, "ROOT", Path(tmp)),
        ):
            for key in ("../" + GAME, GAME + "_a123", GAME + "\n", "", None):
                with self.assertRaises(ValueError):
                    request(key)
            with patch.object(
                replay, "recover_game", wraps=replay.recover_game
            ) as recover:
                self.assertEqual(request(GAME)["state"], "missing")
                self.assertEqual(request(GAME)["state"], "missing")
                recover.assert_called_once()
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
            patch.object(service, "GAMES", [{"key": "old"}], create=True),
            patch.object(service, "save_page") as save,
        ):
            game = {
                "date": "</script>",
                "key": "new",
                "revision": "v1",
                "evaluated": False,
            }
            result = service.register_game(game, 1)
            self.assertEqual(result, {"index": 1, "state": "ready", "games": [game]})
            self.assertEqual(
                json.loads(service.RECORDS.search(service.PAGE)[2]),
                [{"key": "old"}, game],
            )
            self.assertEqual(service.register_game(game, 2)["games"], [])
            save.assert_called_once()
            self.assertEqual(service.register_game(game, 1)["games"], [game])

    def test_explicit_open_uses_one_short_lived_local_link(self):
        url = "https://game.mahjongsoul.com/?paipu=" + GAME + "_a123"
        request = {"id": GAME, "action": "start", "link": url}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(replay, "GAMES_DIR", Path(tmp)),
            patch.object(replay, "current", None),
            patch.object(replay.threading.Thread, "start") as start,
        ):
            for invalid in [
                url + "&other=1",
                url + "\r\nX: bad",
                url.replace(GAME, OTHER),
                url.replace(".com/", ".com.invalid/"),
                url.replace("https:", "http:"),
                [],
            ]:
                with self.assertRaises(ValueError):
                    replay.replay_request({**request, "link": invalid}, None)
            start.assert_not_called()
            self.assertEqual(replay.replay_request(request, None)["state"], "starting")
            start.assert_called_once()
            path = "/open/" + replay.current.ticket
            self.assertNotIn(GAME, path)
            self.assertIsNone(replay.take_link(path + "x"))
            self.assertEqual(replay.take_link(path), url)
            self.assertIsNone(replay.take_link(path))
            self.assertIsNone(replay.current.link)
            replay.replay_request(request, None)
            replay.current.expires = 0
            self.assertIsNone(replay.take_link("/open/" + replay.current.ticket))

    def test_lookup_recovers_from_journals_without_opening_chrome(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(replay, "ROOT", Path(tmp)),
            patch.object(replay, "GAMES_DIR", Path(tmp) / "games"),
            patch.object(replay, "load_games", return_value=[{"seats": 4}]),
            patch.object(replay.threading.Thread, "start") as start,
        ):
            root = Path(tmp)
            for name in ["liqi/test.meta.json", "protocol/test.json"]:
                path = root / ".cache/mjcap" / name
                path.parent.mkdir(parents=True)
                path.touch()
            journal = root / "data/captures/one.jsonl"
            journal.parent.mkdir(parents=True)
            journal.write_text(json.dumps({"payload_hex": GAME.encode().hex()}))

            def decode(command, **kwargs):
                self.assertEqual(command[1:4], ["decode", "--game-uuid", GAME])
                target = Path(command[command.index("--games-dir") + 1])
                target.mkdir()
                (target / (GAME + ".json")).write_text(
                    json.dumps({"game": {"game_uuid": GAME, "maka_uuid": GAME}})
                )
                return SimpleNamespace(returncode=0)

            with patch.object(replay.subprocess, "run", side_effect=decode) as run:
                for key in (OTHER, GAME, GAME):
                    result = replay.replay_request(
                        {"action": "lookup", "id": key}, lambda game: game
                    )
                    self.assertEqual(
                        result, {"state": "missing"} if key == OTHER else {"seats": 4}
                    )
                run.assert_called_once()
            start.assert_not_called()

    def test_only_upgrade_an_identical_board_and_keep_seat(self):
        turn = {
            "seat": 0,
            "action_index": 3,
            "discard": "5s",
            "board_before": {"scores": [25000] * 4},
        }
        stored = {
            "schema_version": 1,
            "game": {
                "game_uuid": GAME,
                "record_version": 1,
                "seats": 4,
                "self_seat": 2,
                "rounds": [{"hand_index": 1, "decisions": [turn]}],
            },
        }
        candidate = json.loads(json.dumps(stored))
        game = candidate["game"]
        game["self_seat"] = 0
        game["maka_uuid"] = GAME
        new_turn = game["rounds"][0]["decisions"][0]
        new_turn["maka"] = {"best_score": 45}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / (GAME + ".json")
            path.write_text(json.dumps(stored))
            new_turn["action_index"] = 4
            self.assertFalse(replay.add_evaluation(path, candidate))
            self.assertEqual(json.loads(path.read_bytes()), stored)
            new_turn["action_index"] = 3
            self.assertTrue(replay.add_evaluation(path, candidate))
            updated = json.loads(path.read_bytes())["game"]
            self.assertEqual(updated["self_seat"], 2)
            self.assertEqual(
                updated["rounds"][0]["decisions"][0]["maka"]["best_score"], 45
            )
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(replay.add_evaluation(path, candidate))

    def test_cached_scan_retries_only_after_journal_changes(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(replay, "ROOT", Path(tmp)),
            patch.object(replay, "GAMES_DIR", Path(tmp)),
            patch.object(replay, "recover_game", return_value="missing") as recover,
        ):
            (Path(tmp) / (GAME + ".json")).write_text(
                json.dumps({"game": {"game_uuid": GAME}})
            )
            req = {"key": replay.game_key(GAME), "action": "refresh", "revision": "v1"}
            for _ in range(2):
                self.assertEqual(
                    replay.replay_request(req, None), {"state": "unchanged"}
                )
            self.assertEqual(recover.call_count, 1)
            journal = Path(tmp) / "data/captures/new.jsonl"
            journal.parent.mkdir(parents=True)
            journal.touch()
            replay.replay_request(req, None)
            self.assertEqual(recover.call_count, 2)

    def test_new_edition_keeps_index_and_question_snapshot(self):
        game = {
            "key": "one",
            "evaluated": False,
            "revision": "v1",
            "rounds": [{"hand_index": 3, "decisions": [{"action_index": 9}]}],
        }
        update = json.loads(json.dumps(game))
        update.update(evaluated=True, revision="v2")
        update["rounds"][0]["decisions"][0]["maka"] = {"best_score": 56}
        ref = {"key": "one", "hand": 3, "action": 9, "revision": "v1"}
        with (
            patch.object(
                service,
                "PAGE",
                b'<script id="records" type="application/json">[]</script>',
                create=True,
            ),
            patch.object(service, "GAMES", [game], create=True),
            patch.object(service, "PREVIOUS", {}),
            patch.object(service, "save_page") as save,
        ):
            result = service.register_game(update, 1)
            self.assertEqual(result["updated"], update)
            self.assertEqual(result["index"], 0)
            self.assertEqual(len(service.GAMES), 1)
            self.assertNotIn("maka", service.question_position([0, 0, 0], ref)[2])
            ref["revision"] = "v2"
            self.assertIn("maka", service.question_position([0, 0, 0], ref)[2])
            ref["hand"] = 4
            with self.assertRaises(ValueError):
                service.question_position([0, 0, 0], ref)
            service.register_game(game, 1)
            self.assertEqual(service.GAMES[0]["revision"], "v2")
            save.assert_called_once()

    def test_stop_only_affects_the_visible_replay(self):
        scan = replay.Scan(GAME)
        scan.thread = SimpleNamespace(is_alive=lambda: True)
        with patch.object(replay, "current", scan):
            replay.replay_request(
                {"action": "stop", "key": replay.game_key(OTHER)}, None
            )
            self.assertFalse(scan.stop.is_set())
            replay.replay_request(
                {"action": "stop", "key": replay.game_key(GAME)}, None
            )
            self.assertTrue(scan.stop.is_set())

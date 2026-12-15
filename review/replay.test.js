import { test } from "node:test";
import assert from "node:assert/strict";
import {
  mergeEvaluation,
  positionRef,
  assessment,
  discardKind,
  nextDiscard,
  seatTiles,
} from "./replay.js";

test("arrow navigation follows the same seat across dealer repeats", () => {
  const game = {
    rounds: [
      [2, 3, 0, 1, 2],
      [2, 3],
    ].map((seats) => ({ decisions: seats.map((seat) => ({ seat })) })),
  };
  const first = { round: 0, step: 0 },
    last = { round: 0, step: 4 },
    repeat = { round: 1, step: 0 };
  assert.deepEqual(nextDiscard(game, 2, first, 1), last);
  assert.deepEqual(nextDiscard(game, 2, last, 1), repeat);
  assert.deepEqual(nextDiscard(game, 2, repeat, -1), last);
  assert.equal(nextDiscard(game, 2, repeat, 1), null);
  assert.equal(nextDiscard(game, null, first, 1), null);
});

test("a different seat taking a turn doesn't change the hand in front", () => {
  const hand = ["0m", "5m", "1m", "2m", "3m", "1p", "2p", "3p", "1s", "2s", "3s", "1z", "1z"];
  const round = {
    dealer_seat: 0,
    decisions: [
      { seat: 0 },
      {
        seat: 1,
        hand_before: [...hand, "7z"],
        draw: "7z",
        discard: "5m",
        board_before: { melds: [[], [], [], []] },
      },
      { seat: 2 },
    ],
  };
  assert.deepEqual(seatTiles(round, 1, 0), hand);
  assert.deepEqual(seatTiles(round, 1, 2), hand.filter((t) => t !== "5m").concat("7z"));
  assert.deepEqual(seatTiles(round, 1, 1), [...hand, "7z"]);
});

test("distinguish absent scores from an actual discard outside the candidate set", () => {
  for (const [maka, text, mistake] of [
    [undefined, "記録なし", false],
    [{ candidates: [] }, "記録なし", false],
    [{ score_delta_vs_best: 0 }, "最適！", false],
    [{ score_delta_vs_best: 12 }, "−12", true],
    [{ candidates: [{ tile: "3s", score: 0 }] }, "論外！", true],
  ]) {
    const result = assessment({ maka });
    assert.equal(result.text, text);
    assert.equal(result.mistake, mistake);
  }
});

test("river matches include every copy in the same suit, including red fives", () => {
  const rivers = [
    ["5p", "5m"],
    ["0p", "0s"],
    ["5z", "5p"],
    ["4p", "1z"],
  ];
  for (const [tile, expected] of [
    ["5p", ["5p", "0p", "5p"]],
    ["0p", ["5p", "0p", "5p"]],
    ["0m", ["5m"]],
    ["5s", ["0s"]],
    ["5z", ["5z"]],
    ["1z", ["1z"]],
    ["9s", []],
  ]) {
    const matches = rivers.flat().filter((code) => discardKind(code) === discardKind(tile));
    assert.deepEqual(matches, expected);
  }
});

test("a late report stays on its original game and hand across repeats", () => {
  const game = {
    key: "local-a",
    revision: "v1",
    evaluated: false,
    rounds: [1, 2].map((hand_index) => ({
      hand_index,
      decisions: [{ action_index: hand_index * 12, discard: "4p", seat: 1 }],
    })),
  };
  const next = structuredClone(game);
  next.evaluated = true;
  next.revision = "v2";
  next.rounds[1].decisions[0].maka = { actual_score: 34 };
  assert.equal(mergeEvaluation(game, { ...next, key: "different" }), false);
  assert.throws(() => mergeEvaluation(game, { ...next, rounds: next.rounds.toReversed() }));
  assert.equal(mergeEvaluation(game, next), true);
  assert.deepEqual(positionRef(game, 1, 0), {
    key: "local-a",
    hand: 2,
    action: 24,
    revision: "v2",
  });
  assert.equal(game.rounds[1].decisions[0].maka.actual_score, 34);
  assert.equal(mergeEvaluation(game, next), false);
});

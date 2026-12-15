// Each hand is anchored to its seat. Undo the first known draw or call to recover the opening hand.
function openingHand(round, seat) {
  const first = round.decisions.find((turn) => turn.seat === seat);
  if (!first) return null;
  const tiles = [...first.hand_before];
  if (first.draw) tiles.splice(tiles.indexOf(first.draw), 1);
  for (const meld of first.board_before.melds[seat]) {
    if (meld.kan || !meld.froms) return null;
    meld.tiles.forEach((t, i) => {
      if (meld.froms[i] === seat) tiles.push(t);
    });
  }
  return tiles.length === (round.dealer_seat === seat ? 14 : 13) ? tiles : null;
}
export function seatTiles(round, seat, step) {
  const d = round.decisions[step];
  if (seat === d.seat) return [...d.hand_before];
  const last = round.decisions.slice(0, step).findLast((turn) => turn.seat === seat);
  if (!last) return openingHand(round, seat);
  const tiles = [...last.hand_before];
  tiles.splice(tiles.indexOf(last.discard), 1);
  return tiles;
}

export function nextDiscard(game, seat, state, direction) {
  if (seat === null) return null;
  for (let round = state.round; game.rounds[round]; round += direction) {
    const turns = game.rounds[round].decisions;
    const start =
      round === state.round ? state.step + direction : direction > 0 ? 0 : turns.length - 1;
    for (let step = start; step >= 0 && step < turns.length; step += direction) {
      if (turns[step].seat === seat) return { round, step };
    }
  }
  return null;
}

export function assessment(turn) {
  const m = turn.maka;
  const gap = m?.score_delta_vs_best;
  if (gap === 0) return { text: "最適！", style: "optimal", mistake: false };
  if (gap != null) return { text: "−" + gap, style: "negative", mistake: true };
  if (m?.actual_score == null && m?.candidates?.some((c) => c.score != null)) {
    return { text: "論外！", style: "outside", mistake: true };
  }
  return { text: "記録なし", style: "unknown", mistake: false };
}

// Red fives count as ordinary fives only when looking for matching discards.
export function discardKind(code) {
  return code[0] === "0" ? "5" + code[1] : code;
}

// Keep local references stable across reordering and repeat dealer hands.
export function positionRef(game, round, step) {
  const hand = game.rounds[round];
  return {
    key: game.key,
    hand: hand.hand_index,
    action: hand.decisions[step].action_index,
    revision: game.revision,
  };
}

// A late result may enrich an existing replay, never move any of its turns.
export function mergeEvaluation(game, next) {
  if (
    !next ||
    game.key !== next.key ||
    game.revision === next.revision ||
    !next.evaluated ||
    game.evaluated
  )
    return false;
  const same =
    game.rounds.length === next.rounds.length &&
    game.rounds.every((hand, i) => {
      const fresh = next.rounds[i];
      return (
        hand.hand_index === fresh.hand_index &&
        hand.decisions.length === fresh.decisions.length &&
        hand.decisions.every((turn, j) => {
          const other = fresh.decisions[j];
          return (
            turn.action_index === other.action_index &&
            turn.discard === other.discard &&
            turn.seat === other.seat
          );
        })
      );
    });
  if (!same) throw new Error("牌譜と評価の局面が一致しません。");
  game.rounds = next.rounds;
  game.revision = next.revision;
  game.evaluated = true;
  return true;
}

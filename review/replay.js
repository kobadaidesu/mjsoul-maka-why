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

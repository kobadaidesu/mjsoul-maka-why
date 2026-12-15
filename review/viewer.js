import { evaluationWatcher, setupReplay } from "./replay-link.js";
import { choices, defaults, normalizeStyle, stylePrompt } from "./answer-style.js";
import {
  mergeEvaluation,
  positionRef,
  assessment,
  discardKind,
  nextDiscard,
  seatTiles,
} from "./replay.js";
import { weave, tableEdge, consoleBase } from "./furniture.js";
import * as THREE from "three";
import {
  studio,
  lightTable,
  loadTiles,
  icon,
  addTile,
  rackTile,
  positionTile,
  tileFaceBounds,
} from "./tiles.js";

const games = JSON.parse(document.getElementById("records").textContent);
const el = (id) => document.getElementById(id);
const winds = ["東", "南", "西", "北"];
const honors = [..."東南西北白發中"];
const numbers = [..."〇一二三四五六七八九"];
const name = (t) =>
  !t
    ? "―"
    : t[1] === "z"
      ? honors[Number(t[0]) - 1]
      : (t[0] === "0" ? "赤五" : numbers[Number(t[0])]) +
        ({ m: "萬", p: "筒", s: "索" }[t[1]] || "");
const state = { game: 0, round: 0, step: 0, reveal: true };
function option(select, text, index) {
  select.add(new Option(text, String(index)));
}
function texture(draw, w, h) {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  draw(canvas.getContext("2d"), w, h);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(16, 1, 0.5, 120);
camera.position.set(0, 44, 22);
camera.lookAt(0, 0, 0);
const main = document.querySelector("main");
const uiFont = getComputedStyle(main).fontFamily;
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setClearColor(0, 0);
renderer.setPixelRatio(Math.min(Math.max(devicePixelRatio, 1.5), 2));
renderer.domElement.className = "game-view";
main.prepend(renderer.domElement);
const handScene = new THREE.Scene();
const handCamera = new THREE.PerspectiveCamera();
const rackPieces = new THREE.Group();
handScene.add(rackPieces);
const riverTiles = [];
let selectedTile = null;

function highlightDiscards() {
  const layer = el("riverHighlights");
  layer.replaceChildren();
  if (!selectedTile) return;
  const kind = discardKind(selectedTile.dataset.tile);
  for (const { code, group } of riverTiles) {
    if (discardKind(code) !== kind) continue;
    const glow = document.createElement("span");
    Object.assign(glow.style, tileFaceBounds(group, camera));
    layer.append(glow);
  }
}

function selectTile(cell) {
  if (selectedTile === cell) return;
  selectedTile?.classList.remove("selected-tile");
  selectedTile = cell;
  cell?.classList.add("selected-tile");
  highlightDiscards();
}

document.addEventListener("pointerdown", (event) => {
  if (!event.target.closest("#rack [data-tile]")) selectTile(null);
});
window.addEventListener("blur", () => selectTile(null));

function mountTile(code, cell) {
  cell.dataset.tile = code;
  cell.onpointerenter = (event) => {
    if (event.pointerType === "mouse") selectTile(cell);
  };
  cell.onpointerleave = (event) => {
    if (event.pointerType === "mouse" && selectedTile === cell) selectTile(null);
  };
  cell.onpointerup = (event) => {
    if (event.pointerType !== "mouse") selectTile(selectedTile === cell ? null : cell);
  };
  const model = rackTile(code);
  model.userData.cell = cell;
  cell.setAttribute("aria-label", name(code));
  rackPieces.add(model);
}
let stage,
  labels = [],
  rails = [],
  frame;
function seatWind(round, seat) {
  return winds[(seat - round.dealer_seat + 4) % 4];
}
function scoreboard(round, d, frontSeat) {
  const tex = texture(
    (ctx, w, h) => {
      ctx.scale(2, 2);
      w /= 2;
      h /= 2;
      const panel = (x, y, size, cut, color, border) => {
        ctx.beginPath();
        const edges = [
          [cut, 0],
          [size - cut, 0],
          [size, cut],
          [size, size - cut],
          [size - cut, size],
          [cut, size],
          [0, size - cut],
          [0, cut],
        ];
        edges.forEach(([a, b], i) => (i ? ctx.lineTo(x + a, y + b) : ctx.moveTo(x + a, y + b)));
        ctx.closePath();
        ctx.fillStyle = color;
        ctx.fill();
        ctx.strokeStyle = border;
        ctx.lineWidth = 5;
        ctx.stroke();
      };
      const metal = ctx.createLinearGradient(35, 0, 446, 512);
      for (const [t, c] of [
        [0, "#ffe7b1"],
        [0.22, "#a17a4e"],
        [0.48, "#e2c491"],
        [0.7, "#705442"],
        [1, "#f8d898"],
      ])
        metal.addColorStop(t, c);
      const edge = ctx.createLinearGradient(0, 0, 0, 512);
      edge.addColorStop(0, "#4a6279");
      edge.addColorStop(0.52, "#203345");
      edge.addColorStop(1, "#0d1727");
      const well = ctx.createRadialGradient(220, 140, 30, 256, 256, 285);
      well.addColorStop(0, "#1d343b");
      well.addColorStop(1, "#090e19");
      panel(4, 4, 504, 46, "#101819", "#070e12");
      panel(11, 10, 490, 46, edge, metal);
      panel(27, 25, 458, 62, well, "#0a1322");
      panel(137, 137, 238, 38, edge, "#070f1a");
      panel(147, 147, 218, 32, "#071e23", "#536d6b");
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (let i = 0; i < 4; i++) {
        const seat = (frontSeat + i) % 4;
        ctx.save();
        ctx.translate(w / 2, h / 2);
        ctx.rotate((-i * Math.PI) / 2);
        ctx.shadowColor = "#000";
        ctx.shadowBlur = 5;
        ctx.shadowOffsetY = 3;
        ctx.fillStyle = "#ffdc9c";
        ctx.font = `600 47px ${uiFont}`;
        ctx.fillText(d.board_before.scores[seat], 0, 166);
        panel(-229, 159, 70, 12, seat === round.dealer_seat ? "#9e3e32" : "#23394e", "#9b8765");
        ctx.fillStyle = "#fff2d1";
        ctx.font = `600 46px ${uiFont}`;
        ctx.fillText(seatWind(round, seat), -194, 197);
        const active = seat === d.seat;
        ctx.shadowColor = "#ffbe50";
        ctx.shadowBlur = active ? 18 : 0;
        ctx.shadowOffsetY = 0;
        ctx.fillStyle = active ? "#ffda75" : "#293849";
        ctx.beginPath();
        ctx.roundRect(-71, 205, 142, 9, 4);
        ctx.fill();
        if (d.board_before.riichi_declared[seat]) {
          ctx.shadowBlur = 0;
          ctx.fillStyle = "#fff9e7";
          ctx.beginPath();
          ctx.roundRect(-87, 217, 174, 17, 7);
          ctx.fill();
          ctx.fillStyle = "#db392e";
          ctx.beginPath();
          ctx.arc(0, 225, 7, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
      ctx.fillStyle = "#405d72";
      ctx.fillRect(174, 257, 164, 2);
      ctx.shadowBlur = 12;
      ctx.shadowColor = "#4bdfb466";
      ctx.fillStyle = "#d1ffed";
      ctx.font = `600 54px ${uiFont}`;
      ctx.fillText(round.label.split("局")[0] + "局", 256, 216);
      ctx.font = `600 40px ${uiFont}`;
      ctx.fillStyle = "#80daca";
      ctx.fillText("余 " + d.board_before.tiles_left, 256, 303);
    },
    1024,
    1024,
  );
  const geo = new THREE.PlaneGeometry(4.53, 4.53);
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true });
  const face = new THREE.Mesh(geo, mat);
  face.position.y = 0.38;
  stage.add(face);
  labels.push([tex, geo, mat]);
}
function tileImage(code) {
  const image = new Image();
  image.src = icon(code);
  image.alt = code === "back" ? "伏せ牌" : name(code);
  return image;
}
function ratingBadges(d, tile) {
  const labels = document.createElement("div");
  labels.className = "tile-ratings";
  for (const candidate of (d.maka?.candidates || []).filter(
    (c) => c.tile === tile && c.score != null,
  )) {
    const badge = document.createElement("span");
    badge.className = "tile-score" + (candidate.score === d.maka.best_score ? " best" : "");
    const action = candidate.riichi ? "立直" : "打牌";
    const prefix = document.createElement("span");
    prefix.className = candidate.riichi ? "" : "discard-prefix";
    prefix.textContent = action;
    badge.append(prefix, document.createTextNode(String(candidate.score)));
    badge.title = name(tile) + "・" + action + " " + candidate.score;
    labels.append(badge);
  }
  return labels;
}
const floating = [];
function renderHand(round, d, frontSeat) {
  const rack = el("rack");
  selectTile(null);
  rack.replaceChildren();
  rackPieces.clear();
  const frontTurn = d.seat === frontSeat;
  const tiles = seatTiles(round, frontSeat, state.step);
  if (!tiles) return;
  const drawIndex = frontTurn && d.draw ? tiles.indexOf(d.draw) : -1;
  if (drawIndex >= 0) tiles.splice(drawIndex, 1);
  const order = (t) => "mpsz".indexOf(t[1]) * 20 + (Number(t[0]) || 5);
  tiles.sort((a, b) => order(a) - order(b));
  if (drawIndex >= 0) tiles.push(d.draw);
  const actual = d.tsumogiri && drawIndex >= 0 ? tiles.length - 1 : tiles.indexOf(d.discard);
  tiles.forEach((tile, index) => {
    const cell = document.createElement("div");
    const drawn = drawIndex >= 0 && index === tiles.length - 1;
    cell.className = "hand-tile" + (drawn ? " drawn" : "");
    mountTile(tile, cell);
    if (
      frontTurn &&
      index === (tile === d.discard && state.reveal ? actual : tiles.lastIndexOf(tile))
    ) {
      const labels = ratingBadges(d, tile);
      cell.append(labels);
    }
    if (frontTurn && state.reveal && index === actual) {
      cell.classList.add("played");
      cell.setAttribute("aria-label", name(tile) + (d.riichi ? "で立直" : "を打牌"));
      if (d.riichi) cell.append(item("span", "立直", "actual-marker"));
    }
    rack.append(cell);
  });
  const melds = d.board_before.melds[frontSeat];
  if (melds.length) {
    const called = document.createElement("div");
    called.className = "rack-melds";
    called.setAttribute("aria-label", "副露と槓");
    for (const meld of melds) {
      const group = document.createElement("div");
      for (const code of meld.tiles) {
        const cell = document.createElement("span");
        group.append(cell);
        mountTile(code, cell);
      }
      called.append(group);
    }
    rack.append(called);
  }
}
function draw(round, d, frontSeat) {
  if (stage) scene.remove(stage);
  for (const items of labels) for (const obj of items) obj.dispose();
  labels = [];
  stage = new THREE.Group();
  scene.add(stage);
  const b = d.board_before;
  scoreboard(round, d, frontSeat);
  rails = [];
  floating.length = 0;
  riverTiles.length = 0;
  el("tableScores").replaceChildren();
  for (let i = 0; i < b.scores.length; i++) {
    const seat = (frontSeat + i) % b.scores.length;
    const group = new THREE.Group();
    group.rotation.y = (i * Math.PI) / 2;
    stage.add(group);
    (b.rivers[seat] || []).forEach((tile, j) => {
      const row = Math.min(2, Math.floor(j / 6));
      const discard = addTile(group, tile, -1.89 + (j - row * 6) * 0.77, 2.96 + row * 1.01, 0.78);
      riverTiles.push({ code: tile, group: discard });
    });
    if (i === 0) continue;
    const outer = new THREE.Group();
    group.add(outer);
    rails.push({ i, outer });
    const tiles = seatTiles(round, seat, state.step);
    const melds = b.melds[seat] || [];
    if (tiles) {
      const start = melds.length ? -5.72 : -(tiles.length - 1) * 0.44;
      const draw = seat === d.seat && d.draw && tiles.includes(d.draw);
      if (draw) tiles.splice(tiles.indexOf(d.draw), 1);
      const order = (t) => "mpsz".indexOf(t[1]) * 20 + (Number(t[0]) || 5);
      tiles.sort((a, b) => order(a) - order(b));
      if (draw) tiles.push(d.draw);
      tiles.forEach((tile, j) => {
        const x = start + j * 0.88 + (draw && j === tiles.length - 1 ? 0.24 : 0);
        addTile(outer, tile, x, 0, 0.9);
        if (d.seat !== seat || tiles.lastIndexOf(tile) !== j) return;
        const labels = ratingBadges(d, tile);
        if (!labels.childElementCount) return;
        labels.classList.add("projected", "rail-" + i);
        el("tableScores").append(labels);
        floating.push({ outer, x, labels });
      });
    }
    let mx = 5.72;
    for (const meld of melds) {
      for (const code of [...meld.tiles].reverse()) {
        addTile(outer, code, mx, 0, 0.6);
        mx -= 0.6;
      }
      mx -= 0.18;
    }
  }
  resize();
}
function resize() {
  const box = el("table"),
    ratio = box.clientWidth / box.clientHeight;
  const h = Math.max(7.04, 10.35 / ratio);
  for (const { i, outer } of rails) {
    outer.position.z = i % 2 ? Math.max(7.24, h * ratio * 0.703) : 6.61;
    if (i % 2) {
      outer.rotation.y = i === 1 ? 0.115 : -0.115;
    }
  }
  camera.aspect = ratio;
  camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(h / camera.position.length()));
  camera.updateProjectionMatrix();
  const width = main.clientWidth,
    height = main.clientHeight;
  const size = renderer.getSize(new THREE.Vector2());
  if (width !== size.x || height !== size.y) renderer.setSize(width, height, false);
  renderer.clear();
  renderer.setViewport(
    box.offsetLeft,
    height - box.offsetTop - box.clientHeight,
    box.clientWidth,
    box.clientHeight,
  );
  renderer.render(scene, camera);
  highlightDiscards();
  // Keep the perspective centered on the hand independently of the table camera.
  const bounds = main.getBoundingClientRect(),
    rack = el("rack").getBoundingClientRect();
  const center = rack.top + rack.height / 2,
    distance = width * 3;
  handCamera.position.z = distance;
  handCamera.near = distance * 0.8;
  handCamera.far = distance * 1.3;
  handCamera.aspect = width / height;
  handCamera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(height / (2 * distance)));
  handCamera.setViewOffset(width, height, 0, bounds.top + height / 2 - center, width, height);
  handCamera.updateProjectionMatrix();
  for (const tile of rackPieces.children) {
    const rect = tile.userData.cell.getBoundingClientRect();
    positionTile(
      tile,
      rect.left + rect.width / 2 - bounds.left - width / 2,
      center - rect.top - rect.height / 2,
      rect.width,
    );
  }
  renderer.clearDepth();
  renderer.setViewport(0, 0, width, height);
  renderer.render(handScene, handCamera);
  renderer.clearDepth();
  frame(renderer, width, height);
  for (const { outer, x, labels } of floating) {
    const point = outer.localToWorld(new THREE.Vector3(x, 0.69, -0.68)).project(camera);
    labels.style.left = (point.x + 1) * 50 + "%";
    labels.style.top = (1 - point.y) * 50 + "%";
  }
}
const manualSeats = new Map();
function seatKey(game) {
  return "mjcap-seat/" + game.key;
}
function ownSeat(game) {
  if (Number.isInteger(game.self)) return game.self;
  return manualSeats.get(game) ?? null;
}
function ownDestination(direction) {
  const game = games[state.game];
  return nextDiscard(game, ownSeat(game), state, direction);
}
function roundRating(round, seat) {
  if (seat === null) return "席未選択";
  return round.maka_ratings.find((entry) => entry.seat === seat)?.rating ?? "記録なし";
}
function updateRoundOptions(game) {
  const menu = el("rounds"),
    seat = ownSeat(game);
  menu.replaceChildren();
  game.rounds.forEach((round, i) =>
    option(menu, round.label + " ｜ 評価 " + roundRating(round, seat), i),
  );
  menu.value = String(state.round);
  const quick = el("navRounds");
  quick.replaceChildren(...Array.from(menu.options, (o) => o.cloneNode(true)));
  quick.value = menu.value;
}
function item(tag, text, style = "") {
  const node = document.createElement(tag);
  node.className = style;
  node.textContent = text;
  return node;
}
function choice(node, label, action) {
  const tile = action?.tile;
  const image = tile ? tileImage(tile) : item("span", "");
  image.alt = "";
  const text = tile
    ? (action.riichi ? "立直・" : "") + name(tile)
    : action?.kind === "kan"
      ? "カン"
      : "記録なし";
  node.replaceChildren(
    item("span", label),
    image,
    item("b", text),
    item("strong", action?.score ?? "—"),
  );
}
function showComparison(d, mine, bestNode, actualNode, gapNode) {
  const m = d.maka;
  const best = m?.candidates?.find((c) => c.score != null && c.score === m.best_score);
  const verdict = assessment(d);
  gapNode.className = verdict.style;
  gapNode.textContent = (verdict.style === "negative" ? "評価差  " : "") + verdict.text;
  gapNode.hidden = !state.reveal;
  choice(bestNode, "MAKA推奨", best);
  if (state.reveal) {
    choice(actualNode, d.seat === mine ? "自分の打牌" : "実戦の打牌", {
      tile: d.discard,
      riichi: d.riichi,
      score: m?.actual_score,
    });
  } else actualNode.replaceChildren(item("span", "実戦の打牌を非表示中", "hidden-note"));
}
function compare(d, wind, mine) {
  const options = d.maka?.candidates ?? [];
  el("ratingTurn").textContent = wind + "家 · " + d.turn_index + "巡目";
  showComparison(d, mine, el("best"), el("actual"), el("gap"));
  const ratings = el("ratings");
  ratings.replaceChildren();
  const menu = ratings.parentElement;
  if (!options.length) menu.open = false;
  menu.classList.toggle("empty", !options.length);
  for (const [i, c] of options.entries()) {
    const line = item("div", "", "choice");
    choice(line, "候補 " + (i + 1), c);
    ratings.append(line);
  }
  const button = el("reveal");
  button.setAttribute("aria-pressed", String(state.reveal));
  button.title = state.reveal ? "実戦の打牌を隠す" : "実戦の打牌を見る";
  button.setAttribute("aria-label", button.title);
}
let mistakesOnly = false,
  listRound,
  listSeat,
  listReveal,
  listFilter;
function filter(enabled) {
  mistakesOnly = enabled;
  paintTrips(games[state.game], games[state.game].rounds[state.round]);
}
el("all").onclick = () => filter(false);
el("mistakes").onclick = () => filter(true);
el("navRounds").onchange = () => pickRound(+el("navRounds").value);
function paintTrips(game, round) {
  const seat = ownSeat(game),
    list = el("trips");
  if (!state.reveal) mistakesOnly = false;
  if (
    listRound !== round ||
    listSeat !== seat ||
    listReveal !== state.reveal ||
    listFilter !== mistakesOnly
  ) {
    listRound = round;
    listSeat = seat;
    listReveal = state.reveal;
    listFilter = mistakesOnly;
    el("manualLabel").hidden = Number.isInteger(game.self);
    const select = el("manualSeat");
    select.replaceChildren(new Option("選択…", ""));
    for (let i = 0; i < game.seats; i++)
      option(select, winds[i] + "家", (round.dealer_seat + i) % game.seats);
    select.value = seat === null ? "" : String(seat);
    el("roundRating").textContent = roundRating(round, seat);
    el("roundName").textContent = round.label.replace("局", "局 ");
    el("navRounds").value = String(state.round);
    el("roundJump").textContent = round.label.split("局")[0] + "局";
    el("all").setAttribute("aria-pressed", String(!mistakesOnly));
    el("mistakes").setAttribute("aria-pressed", String(mistakesOnly));
    el("mistakes").disabled = !state.reveal;
    list.replaceChildren();
    list.scrollTop = 0;
    round.decisions.forEach((turn, step) => {
      if (turn.seat !== seat) return;
      const verdict = assessment(turn);
      if (mistakesOnly && !verdict.mistake) return;
      const button = document.createElement("button");
      button.dataset.step = step;
      button.append(item("span", turn.turn_index + "巡目", "ordinal"));
      if (state.reveal) {
        const picture = tileImage(turn.discard);
        picture.alt = "";
        const discard = item("span", (turn.riichi ? "立直・" : "") + name(turn.discard));
        const result = item("strong", verdict.text, verdict.style);
        if (verdict.style === "outside") result.title = "実戦の打牌がMAKAの評価候補にありません";
        if (turn.maka?.score_delta_vs_best != null)
          result.title = "最高 " + turn.maka.best_score + " ／ 実戦 " + turn.maka.actual_score;
        button.append(picture, discard, result);
      }
      button.onclick = () => {
        stopPlay();
        go(step);
      };
      list.append(button);
    });
    if (!list.childElementCount)
      list.append(
        item(
          "p",
          seat === null
            ? "自分の席を選んでください"
            : mistakesOnly
              ? "この局に該当する打牌はありません"
              : "この局の打牌はありません",
        ),
      );
  }
  const previous = list.querySelector("[aria-current]"),
    current = list.querySelector('[data-step="' + state.step + '"]');
  if (previous !== current) {
    previous?.removeAttribute("aria-current");
    if (current) {
      current.setAttribute("aria-current", "step");
      revealTrip(current);
    }
  }
}
function revealTrip(current) {
  const list = el("trips");
  const row = current.getBoundingClientRect(),
    box = list.getBoundingClientRect();
  if (row.top < box.top) list.scrollTop += Math.floor(row.top - box.top);
  else if (row.bottom > box.bottom) list.scrollTop += Math.ceil(row.bottom - box.bottom);
}
function paint() {
  const g = games[state.game],
    r = g.rounds[state.round],
    d = r.decisions[state.step];
  const mine = ownSeat(g),
    frontSeat = mine ?? g.rounds[0].dealer_seat;
  const wind = seatWind(r, d.seat);
  el("rack").setAttribute(
    "aria-label",
    (mine === null ? "手前" : "自分") + "の手牌（" + seatWind(r, frontSeat) + "家）",
  );
  el("actor").textContent = wind + "家 " + d.turn_index + "巡目";
  const board = d.board_before,
    indicators = board.dora_indicators || [],
    dora = el("dora");
  dora.replaceChildren();
  for (let i = 0; i < Math.max(5, indicators.length); i++) {
    const slot = document.createElement("span");
    slot.append(tileImage(indicators[i] ?? "back"));
    dora.append(slot);
  }
  el("honba").textContent = r.label.split("局")[1];
  el("sticks").textContent = "供託 " + board.riichi_sticks;
  el("myWind").textContent = mine === null ? "" : seatWind(r, mine) + "家";
  el("prevRound").disabled = state.round === 0;
  el("nextRound").disabled = state.round === g.rounds.length - 1;
  el("step").max = r.decisions.length - 1;
  el("step").value = state.step;
  el("pos").textContent = state.step + 1 + " / " + r.decisions.length;
  el("prev").disabled = !ownDestination(-1);
  el("next").disabled = !ownDestination(1);
  paintTrips(g, r);
  compare(d, wind, mine);
  renderHand(r, d, frontSeat);
  draw(r, d, frontSeat);
}
function go(n) {
  state.step = n;
  paint();
}
function selectGame() {
  stopPlay();
  state.game = +el("games").value;
  state.round = 0;
  updateRoundOptions(games[state.game]);
  pickRound(0);
  watchEvaluation(games[state.game]);
}

let timer = null;
function stopPlay() {
  clearInterval(timer);
  timer = null;
  el("play").textContent = "再生";
  el("play").setAttribute("aria-label", "自動再生");
}
function pickRound(n) {
  stopPlay();
  state.round = n;
  el("rounds").value = String(n);
  const game = games[state.game];
  go(
    Math.max(
      0,
      game.rounds[n].decisions.findIndex((d) => d.seat === ownSeat(game)),
    ),
  );
}
el("games").onchange = selectGame;
el("rounds").onchange = () => pickRound(+el("rounds").value);
el("prevRound").onclick = () => pickRound(state.round - 1);
el("nextRound").onclick = () => pickRound(state.round + 1);
function moveDiscard(direction, allSeats = false) {
  stopPlay();
  if (allSeats) {
    const step = state.step + direction;
    if (games[state.game].rounds[state.round].decisions[step]) go(step);
    return;
  }
  const target = ownDestination(direction);
  if (target) {
    state.round = target.round;
    el("rounds").value = String(target.round);
    go(target.step);
  }
}
el("prev").onclick = () => moveDiscard(-1);
el("next").onclick = () => moveDiscard(1);
el("manualSeat").onchange = (e) => {
  const game = games[state.game],
    value = e.target.value;
  if (value === "") manualSeats.delete(game);
  else manualSeats.set(game, Number(value));
  try {
    if (value === "") localStorage.removeItem(seatKey(game));
    else localStorage.setItem(seatKey(game), value);
  } catch {}
  updateRoundOptions(game);
  pickRound(state.round);
};
function addGame(game, index) {
  option(el("games"), game.date + " " + game.rounds.length + "局", index);
  try {
    let value = localStorage.getItem(seatKey(game));
    if (value === null && games.includes(game)) {
      const oldKey = (g) => "mjcap-seat/" + g.date + "/" + g.rounds.length;
      if (games.filter((g) => oldKey(g) === oldKey(game)).length === 1) {
        value = localStorage.getItem(oldKey(game));
        if (value !== null) {
          localStorage.setItem(seatKey(game), value);
          localStorage.removeItem(oldKey(game));
        }
      }
    }
    if (value !== null && /^[0-3]$/.test(value) && Number(value) < game.seats)
      manualSeats.set(game, Number(value));
  } catch {}
}
games.forEach(addGame);
function updateEvaluation(game, next) {
  if (!mergeEvaluation(game, next)) return false;
  if (game !== games[state.game]) return true;
  const round = game.rounds[state.round],
    turn = round.decisions[state.step],
    seat = ownSeat(game);
  const top = el("trips").scrollTop;
  updateRoundOptions(game);
  paintTrips(game, round);
  el("trips").scrollTop = top;
  compare(turn, seatWind(round, turn.seat), seat);
  renderHand(round, turn, seat ?? game.rounds[0].dealer_seat);
  resize();
  if (activeThread && games[activeThread.ids[0]] === game) {
    showQuestionDetails(activeThread.ids);
    refreshThread();
  }
  return true;
}
const watchEvaluation = evaluationWatcher(el, games, updateEvaluation);
setupReplay(
  el,
  games,
  (extra, index, updated) => {
    for (const game of extra) {
      addGame(game, games.length);
      games.push(game);
    }
    if (updated) {
      if (updated.key !== games[index]?.key) throw new Error("牌譜を再読み込みしてください。");
      if (updateEvaluation(games[index], updated) && index === state.game) {
        watchEvaluation(games[index]);
        return;
      }
    }
    document.querySelector(".review-layout").classList.remove("empty");
    el("games").value = String(index);
    selectGame();
  },
  stopPlay,
);
document.addEventListener("keydown", (event) => {
  if (
    !games.length ||
    el("replayDialog").open ||
    el("styleDialog").open ||
    !["ArrowLeft", "ArrowRight", "Enter"].includes(event.key) ||
    el("loading")
  )
    return;
  if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.metaKey || event.altKey)
    return;
  if (
    event.target.isContentEditable ||
    event.target.closest?.('select,textarea,input:not([type="range"])')
  )
    return;
  if (event.key === "Enter") {
    if (
      activeThread ||
      event.shiftKey ||
      event.repeat ||
      event.keyCode === 229 ||
      event.target.closest?.("summary, a, button:not(#askTurn):not([aria-current])")
    )
      return;
    event.preventDefault();
    askLink.click();
    return;
  }
  event.preventDefault();
  // Leave the previously focused control so Enter acts on the new position.
  if (!activeThread) event.target.closest?.("button")?.blur();
  moveDiscard(event.key === "ArrowRight" ? 1 : -1, event.shiftKey);
});
el("step").oninput = (e) => {
  stopPlay();
  go(+e.target.value);
};
el("play").onclick = () => {
  if (timer !== null) {
    stopPlay();
    return;
  }
  const last = games[state.game].rounds[state.round].decisions.length - 1;
  if (last === 0) return;
  if (state.step === last) go(0);
  el("play").textContent = "停止";
  el("play").setAttribute("aria-label", "一時停止");
  timer = setInterval(() => {
    go(state.step + 1);
    if (state.step === last) stopPlay();
  }, 1200);
};
el("reveal").onclick = () => {
  state.reveal = !state.reveal;
  paint();
};
const reviewThreads = new Map();
const providerNames = { local: "Mac内AI", codex: "Codex CLI", claude: "Claude Code" };
const styles = {};
const temporaryStyles = new Set();
const styleDialog = el("styleDialog");
const styleForm = el("styleForm");
for (const provider of Object.keys(providerNames)) {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem("review.style." + provider));
  } catch {}
  styles[provider] = normalizeStyle(saved);
}
for (const [key, options] of Object.entries(choices)) {
  for (const value of Object.keys(options)) option(styleForm.elements.namedItem(key), value, value);
}
function styleSummary() {
  const style = styles[selectedProvider];
  el("styleSummary").textContent = [
    style.length,
    style.level,
    style.custom ? "指示あり" : "",
    temporaryStyles.has(selectedProvider) ? "一時適用" : "",
  ]
    .filter(Boolean)
    .join("・");
}
function formStyle() {
  return normalizeStyle(Object.fromEntries(new FormData(styleForm)));
}
function previewStyle() {
  el("stylePreview").textContent = stylePrompt({ ...formStyle(), custom: "" });
}
function showStyle(style) {
  for (const [key, value] of Object.entries(style)) styleForm.elements.namedItem(key).value = value;
  previewStyle();
}
styleForm.onchange = previewStyle;
el("editStyle").onclick = () => {
  el("styleProvider").textContent = providerNames[selectedProvider];
  el("styleHint").textContent =
    selectedProvider === "local"
      ? "Mac内AIの自由回答に適用します。評価差や受け入れなどの計算結果は定型表示です。"
      : "このブラウザに保存し、次の質問から" +
        providerNames[selectedProvider] +
        "に送ります。カスタム指示を優先します。";
  showStyle(styles[selectedProvider]);
  styleDialog.showModal();
};
el("cancelStyle").onclick = () => styleDialog.close();
el("resetStyle").onclick = () => showStyle(defaults);
styleForm.onsubmit = (event) => {
  event.preventDefault();
  const style = formStyle();
  styles[selectedProvider] = style;
  try {
    localStorage.setItem("review.style." + selectedProvider, JSON.stringify(style));
    temporaryStyles.delete(selectedProvider);
  } catch {
    temporaryStyles.add(selectedProvider);
  }
  styleSummary();
  styleDialog.close();
};

const providers = document.querySelector(".provider-tabs");
const cliOptions = JSON.parse(el("cliOptions").textContent);
const selections = {};
for (const [provider, models] of Object.entries(cliOptions)) {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem("review.cli." + provider));
  } catch {}
  const model = Object.hasOwn(models, saved?.model) ? saved.model : "";
  const effort = models[model].includes(saved?.effort) ? saved.effort : "";
  selections[provider] = { model, effort };
}
const modelMenu = el("cliModel");
const effortMenu = el("cliEffort");
function renderSettings(provider) {
  el("cliSettings").hidden = provider === "local";
  if (provider === "local") return;
  const { model, effort } = selections[provider];
  const models = cliOptions[provider];
  modelMenu.replaceChildren();
  for (const id of Object.keys(models)) {
    const label = provider === "claude" ? id.charAt(0).toUpperCase() + id.slice(1) : id;
    option(modelMenu, label || "CLI標準", id);
  }
  modelMenu.value = model;
  effortMenu.replaceChildren(new Option("CLI標準", ""));
  for (const level of models[model]) option(effortMenu, level, level);
  effortMenu.value = effort;
  effortMenu.disabled = !models[model].length;
}

el("cliSettings").onchange = () => {
  const model = modelMenu.value;
  const effort = cliOptions[selectedProvider][model].includes(effortMenu.value)
    ? effortMenu.value
    : "";
  selections[selectedProvider] = { model, effort };
  try {
    localStorage.setItem("review.cli." + selectedProvider, JSON.stringify({ model, effort }));
  } catch {}
  renderSettings(selectedProvider);
};
let selectedProvider = "local";
providers.querySelector('[value="local"]').checked = true;
providers.onchange = (event) => {
  selectedProvider = event.target.value;
  if (activeThread) selectThread(activeThread.ids);
};

function selectThread(ids) {
  const provider = selectedProvider;
  const ref = positionRef(games[ids[0]], ids[1], ids[2]);
  const key = [provider, ref.key, ref.hand, ref.action].join(",");
  if (!reviewThreads.has(key)) {
    reviewThreads.set(key, {
      ids: [...ids],
      provider,
      messages: [],
      pending: false,
      error: "",
      draft: "",
    });
  }
  activeThread = reviewThreads.get(key);
  renderSettings(provider);
  styleSummary();
  el("providerHint").textContent =
    provider === "local"
      ? "このMac内で処理します。外部の利用枠は消費しません。"
      : "質問すると、局面と会話を" +
        (provider === "codex" ? "OpenAI" : "Anthropic") +
        "に送り、CLIの利用枠を使います。";
  el("questionInput").value = activeThread.draft;
  refreshThread();
}

let activeThread = null;
const askLink = el("askTurn");
document.addEventListener("click", (event) => {
  const popup = document.querySelector(".candidates[open]");
  if (popup && !popup.contains(event.target)) popup.open = false;
  if (event.detail > 0) event.target.closest(".nav button")?.blur();
});
askLink.onclick = (event) =>
  openQuestion([state.game, state.round, state.step], event.detail === 0);
function positionLabel(ids) {
  const [g, r, s] = ids,
    round = games[g].rounds[r],
    turn = round.decisions[s];
  return round.label + "・" + seatWind(round, turn.seat) + "家 " + turn.turn_index + "巡目";
}
function jumpToPosition(ids) {
  stopPlay();
  const [game, round, step] = ids;
  if (state.game !== game) watchEvaluation(games[game]);
  state.game = game;
  state.round = round;
  el("games").value = String(game);
  updateRoundOptions(games[game]);
  go(step);
}
function openQuestion(ids, focusInput) {
  stopPlay();
  if (location.protocol === "file:") {
    const hash = new URLSearchParams({ ask: ids.join(","), reveal: state.reveal ? "1" : "0" });
    if (focusInput) hash.set("focus", "1");
    const seat = ownSeat(games[ids[0]]);
    if (seat !== null) hash.set("seat", String(seat));
    location.assign("http://127.0.0.1:18749/#" + hash);
    return;
  }
  document.querySelector(".review-layout").classList.add("asking");
  el("questionPane").hidden = false;
  showQuestionDetails(ids);
  selectThread(ids);
  el(focusInput ? "questionInput" : "questionTitle").focus({ preventScroll: true });
}
function showQuestionDetails(ids) {
  el("pinLabel").textContent = positionLabel(ids);
  const turn = games[ids[0]].rounds[ids[1]].decisions[ids[2]];
  showComparison(turn, ownSeat(games[ids[0]]), el("pinBest"), el("pinActual"), el("pinGap"));
  const top = turn.maka?.candidates?.[0];
  el("suggestions").replaceChildren();
  for (const question of [
    top?.tile
      ? name(top.tile) + (top.riichi ? "を切って立直するのはなぜ？" : "を切るのはなぜ？")
      : null,
    "候補の評価差は？",
    "この手は何を狙う？",
  ].filter(Boolean)) {
    const button = document.createElement("button");
    button.textContent = question;
    button.onclick = () => askQuestion(question);
    el("suggestions").append(button);
  }
}
const counts = new Intl.NumberFormat("ja-JP");
function usageLabel(provider, usage) {
  if (!usage) return "トークン数 不明";
  const total = usage.input_tokens + usage.output_tokens;
  if (provider === "local" && !total) return "0 トークン（モデル使用なし）";
  const label = [
    "入力 " + counts.format(usage.input_tokens),
    "出力 " + counts.format(usage.output_tokens),
    "合計 " + counts.format(total) + " トークン",
  ];
  const cache = [];
  if (usage.cached_input_tokens) cache.push("読込 " + counts.format(usage.cached_input_tokens));
  if (usage.cache_creation_input_tokens)
    cache.push("作成 " + counts.format(usage.cache_creation_input_tokens));
  return label.join("　") + (cache.length ? "\n入力のうちキャッシュ" + cache.join("　") : "");
}

function refreshTotal() {
  let total = 0,
    measured = 0,
    unknown = 0;
  for (const thread of reviewThreads.values()) {
    if (thread.provider !== selectedProvider) continue;
    for (const { role, usage } of thread.messages) {
      if (role !== "回答") continue;
      if (usage) {
        total += usage.input_tokens + usage.output_tokens;
        measured++;
      } else unknown++;
    }
  }
  const value = measured ? counts.format(total) + " トークン" : "不明";
  const partial = unknown && measured ? "（不明 " + unknown + " 件を除く）" : "";
  el("usageTotal").textContent =
    measured || unknown ? providerNames[selectedProvider] + " 累計　" + value + partial : "";
}

function refreshThread() {
  const thread = activeThread;
  if (!thread) return;
  const log = el("chatLog");
  log.replaceChildren();
  thread.messages.forEach((message) => {
    const item = document.createElement("p");
    item.className = message.role === "質問" ? "user-question" : "reply";
    item.textContent = message.text;
    if (message.role === "回答") {
      const author = document.createElement("strong");
      author.textContent = providerNames[thread.provider];
      if (message.model || message.effort) {
        author.textContent +=
          " · " + (message.model || "CLI標準") + " · " + (message.effort || "Effort標準");
        author.title = "質問時に指定したモデルと Effort";
      }
      if (message.revision && message.revision !== games[thread.ids[0]].revision)
        author.textContent += " · 評価更新前";
      item.prepend(author);
      const usage = document.createElement("small");
      usage.className = "token-usage";
      usage.textContent = usageLabel(thread.provider, message.usage);
      item.append(usage);
    }
    log.append(item);
  });
  refreshTotal();
  el("chatStatus").textContent = thread.pending
    ? providerNames[thread.provider] + " が回答中…"
    : thread.error;
  el("questionInput").readOnly = thread.pending;
  el("questionSubmit").disabled = thread.pending || !el("questionInput").value.trim();
  for (const b of el("suggestions").children) b.disabled = thread.pending;
  const lastQuestion = thread.pending
    ? log.lastElementChild
    : log.lastElementChild?.previousElementSibling;
  log.scrollTop = lastQuestion?.offsetTop ?? 0;
}
async function askQuestion(text) {
  const thread = activeThread,
    question = text.trim();
  if (!question || !thread || thread.pending) return;
  const settings = selections[thread.provider] ?? {};
  const ref = positionRef(games[thread.ids[0]], thread.ids[1], thread.ids[2]);
  const history = thread.messages
    .slice(-4)
    .map((m) => ({ role: m.role, text: m.text.slice(0, 800) }));
  thread.messages.push({ role: "質問", text: question });
  thread.pending = true;
  thread.error = "";
  thread.draft = "";
  el("questionInput").value = "";
  refreshThread();
  try {
    const res = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        position: thread.ids,
        ref,
        provider: thread.provider,
        question,
        history,
        style: stylePrompt(styles[thread.provider]),
        ...settings,
      }),
      signal: AbortSignal.timeout(165000),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "回答を取得できませんでした。");
    if (data.provider !== thread.provider) throw new Error("検討卓のサーバーを更新してください。");
    thread.messages.push({
      role: "回答",
      text: data.answer,
      usage: data.usage,
      revision: ref.revision,
      ...settings,
    });
    if (activeThread !== thread && thread.provider === selectedProvider) refreshTotal();
  } catch (e) {
    thread.messages.pop();
    thread.error =
      e.name === "TimeoutError"
        ? "時間切れです。もう一度お試しください。"
        : e instanceof TypeError
          ? "検討卓への接続を確認してください。"
          : e.message;
    thread.draft = question;
    if (activeThread === thread) el("questionInput").value = question;
  } finally {
    thread.pending = false;
    if (activeThread === thread) refreshThread();
  }
}
el("questionForm").onsubmit = (e) => {
  e.preventDefault();
  askQuestion(el("questionInput").value);
};
el("questionInput").oninput = (e) => {
  if (activeThread) {
    activeThread.draft = e.target.value;
    el("questionSubmit").disabled = activeThread.pending || !e.target.value.trim();
  }
};
el("pinJump").onclick = () => {
  if (activeThread) jumpToPosition(activeThread.ids);
};
function closeQuestion() {
  if (!activeThread) return;
  jumpToPosition(activeThread.ids);
  activeThread = null;
  document.querySelector(".review-layout").classList.remove("asking");
  el("questionPane").hidden = true;
  askLink.focus({ preventScroll: true });
}
el("closeQuestion").onclick = closeQuestion;
document.addEventListener("keydown", (event) => {
  if (styleDialog.open || el("replayDialog").open) return;
  const popup = document.querySelector(".candidates[open]");
  if (event.key === "Escape" && popup) {
    popup.open = false;
    return;
  }
  if (
    event.key !== "Escape" ||
    !activeThread ||
    event.defaultPrevented ||
    event.isComposing ||
    event.keyCode === 229
  )
    return;
  event.preventDefault();
  closeQuestion();
});
function restoreQuestion() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (!/^\d+,\d+,\d+$/.test(params.get("ask") || "")) return;
  const ids = params.get("ask").split(",").map(Number),
    game = games[ids[0]];
  if (!game?.rounds[ids[1]]?.decisions[ids[2]]) return;
  if (game.self == null && /^[0-3]$/.test(params.get("seat") || ""))
    manualSeats.set(game, Number(params.get("seat")));
  state.reveal = params.get("reveal") !== "0";
  window.history.replaceState(null, "", location.pathname);
  jumpToPosition(ids);
  openQuestion(ids, params.get("focus") === "1");
}

async function start() {
  try {
    const environment = studio(renderer);
    weave(el("felt"));
    frame = tableEdge(environment);
    consoleBase(scene);
    lightTable(scene, environment);
    lightTable(handScene, environment, true);
    await loadTiles(renderer, environment);
    renderer.autoClear = false;
    new ResizeObserver(resize).observe(el("table"));
    new ResizeObserver(() => {
      const row = el("trips").querySelector("[aria-current]");
      if (row) revealTrip(row);
    }).observe(el("trips"));
    if (games.length) selectGame();
    else document.querySelector(".review-layout").classList.add("empty");
    document.querySelector(".review-layout").inert = false;
    if (location.protocol !== "file:") restoreQuestion();
    el("loading").remove();
    if (!games.length && location.protocol !== "file:") el("openReplay").click();
  } catch (error) {
    console.error(error);
    el("loading").textContent = "牌を読み込めませんでした。ページを再読み込みしてください。";
  }
}
start();

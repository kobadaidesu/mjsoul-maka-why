// Only the explicit open action needs the full link. Lookups use the game ID.
export function replayLink(value) {
  const text = value.trim().replace(/^雀魂牌譜\s*[:：]\s*/, "");
  const match =
    /^https:\/\/game\.mahjongsoul\.com\/(?:index\.html)?\?paipu=(\d{6}-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})(?:_a\d+)?$/i.exec(
      text,
    );
  return match ? { id: match[1].toLowerCase(), url: text } : null;
}

const messages = {
  missing:
    "このMacにまだ記録がありません。この画面を開いている間に牌譜が追加されると、自動で表示します。専用Chromeで取り込む場合は「雀魂で開く」を押してください。",
  evidence: "受信記録の復元に必要な設定を特定できません。検討卓の設定を確認してください。",
  unsupported: "この牌譜に表示できる四人麻雀の局面がありません。",
  starting: "専用Chromeを準備しています…",
  listening: "雀魂でMAKAを表示してください。牌譜の受信を最大5分待ちます。",
  decoding: "牌譜を復元しています…",
  empty: "牌譜を受信できませんでした。専用Chromeで対象のタブを閉じ、もう一度開いてください。",
  mismatch: "別の対局が表示されました。指定の牌譜をもう一度開いてください。",
  busy: "別の牌譜を取り込み中です。終了後にもう一度お試しください。",
  failed: "取り込めませんでした。同じ牌譜のタブが残っていたら閉じて、もう一度お試しください。",
};

export function setupReplay(el, games, openGame, stopPlay) {
  const dialog = el("replayDialog"),
    input = el("replayInput"),
    status = el("replayStatus");
  let version = 0,
    timer,
    scanning = false;

  function reset() {
    version++;
    clearTimeout(timer);
    el("scanReplay").hidden = el("finishReplay").hidden = true;
    input.readOnly = scanning = false;
    el("findReplay").hidden = false;
    status.textContent = "保存済みの対局は貼り付けるとすぐに開きます。";
  }
  function show() {
    if (location.protocol === "file:") {
      location.assign("http://127.0.0.1:18749/");
      return;
    }
    stopPlay();
    reset();
    dialog.showModal();
    input.focus();
  }
  function lookup(action = "lookup", background = false) {
    const link = replayLink(input.value);
    if (!link) {
      status.textContent = "雀魂の「牌譜を共有」でコピーしたURLを貼り付けてください。";
      return;
    }
    const ticket = ++version;
    clearTimeout(timer);
    if (action === "lookup" && !background) {
      input.value = link.url;
      input.setSelectionRange(0, 0);
      input.scrollLeft = 0;
      status.textContent = "このMacの牌譜と受信記録を検索しています…";
    }
    if (action === "start") status.textContent = messages.starting;
    if (action === "finish") status.textContent = messages.decoding;
    input.readOnly = scanning = action !== "lookup";
    if (action !== "status" && !background)
      el("scanReplay").hidden = el("finishReplay").hidden = el("findReplay").hidden = true;

    fetch("/replay", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        id: link.id,
        known: games.length,
        revisions: games.map((game) => game.revision),
        link: action === "start" ? link.url : undefined,
      }),
      signal: AbortSignal.timeout(30000),
    })
      .then(async (res) => {
        const data = await res.json();
        if (ticket !== version || !dialog.open) return;
        if (!res.ok) throw new Error(data.error);
        const state = data.state;
        if (state === "ready") {
          scanning = false;
          close();
          openGame(data.games, data.index, data.updated);
          return;
        }
        const waiting = ["starting", "listening", "decoding", "saved"].includes(state);
        scanning = input.readOnly = waiting;
        status.textContent =
          state === "listening" && data.record
            ? "牌譜を受信しました。雀魂でMAKAを表示すると、評価を取り込んで自動で開きます。"
            : messages[state] || "保存しています…";
        el("scanReplay").hidden = !["missing", "empty", "mismatch", "failed"].includes(state);
        el("finishReplay").hidden = state !== "listening";
        el("finishReplay").textContent = data.record ? "評価なしで開く" : "取り込みを終了";
        el("findReplay").hidden = waiting || !el("scanReplay").hidden;
        if (waiting) timer = setTimeout(() => lookup("status"), 900);
        else if (state === "missing") timer = setTimeout(() => lookup("lookup", true), 8000);
      })
      .catch(() => {
        if (ticket !== version) return;
        reset();
        status.textContent =
          "検討卓に接続できません。サーバーを確認し、ページを再読み込みしてください。";
      });
  }

  el("openReplay").onclick = show;
  function close() {
    if (scanning) lookup("finish");
    reset();
    input.value = "";
    dialog.close();
    el("openReplay").blur();
  }
  el("closeReplay").onclick = close;
  dialog.oncancel = (event) => {
    event.preventDefault();
    close();
  };
  el("replayForm").onsubmit = (event) => {
    event.preventDefault();
    if (!scanning) lookup(el("scanReplay").hidden ? "lookup" : "start");
  };
  input.oninput = () => {
    reset();
    if (replayLink(input.value)) timer = setTimeout(() => lookup(), 180);
  };
  document.addEventListener("paste", (event) => {
    if (
      dialog.open ||
      el("styleDialog").open ||
      !el("questionPane").hidden ||
      el("loading") ||
      event.target.closest?.("textarea,input,[contenteditable]") ||
      location.protocol === "file:"
    )
      return;
    const text = event.clipboardData?.getData("text/plain");
    if (!text || !replayLink(text)) return;
    event.preventDefault();
    show();
    input.value = text.trim();
    lookup();
  });
  el("scanReplay").onclick = () => lookup("start");
  el("finishReplay").onclick = () => lookup("finish");
}

// Poll only while the selected replay lacks a report. The server checks file
// stamps before decoding. Never launch a browser or start an analysis here.
export function evaluationWatcher(el, games, apply) {
  const notice = el("evaluationNotice"),
    text = el("evaluationText");
  let target,
    timer,
    version = 0;
  async function check() {
    const game = target,
      ticket = ++version;
    clearTimeout(timer);
    if (!game || game.evaluated || location.protocol === "file:") {
      notice.hidden = true;
      return;
    }
    notice.hidden = false;
    el("checkEvaluation").disabled = true;
    if (!text.textContent) text.textContent = "MAKA評価を確認中…";
    try {
      const response = await fetch("/replay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "refresh",
          key: game.key,
          revision: game.revision,
          known: games.length,
        }),
        signal: AbortSignal.timeout(30000),
      });
      const data = await response.json();
      if (ticket !== version) return;
      if (!response.ok) throw new Error();
      if (data.state === "ready" && apply(game, data.updated)) {
        notice.hidden = true;
        return;
      }
      el("stopReceiving").hidden = !data.receiving;
      el("checkEvaluation").hidden = !!data.receiving;
      text.textContent = data.receiving
        ? "専用ChromeでMAKA受信待ち"
        : data.state === "evidence"
          ? "MAKA復元設定を確認してください"
          : "MAKA評価なし・自動確認中";
    } catch {
      if (ticket === version) text.textContent = "MAKA評価を確認できません";
    } finally {
      if (ticket === version) {
        el("checkEvaluation").disabled = false;
        if (!game.evaluated && !document.hidden) timer = setTimeout(check, 8000);
      }
    }
  }
  el("checkEvaluation").onclick = check;
  el("stopReceiving").onclick = async () => {
    const game = target;
    try {
      await fetch("/replay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "stop", key: game.key }),
        signal: AbortSignal.timeout(5000),
      });
    } catch {
      if (target === game) text.textContent = "受信終了を確認できません";
      return;
    }
    if (target === game) check();
  };
  document.addEventListener("visibilitychange", () => {
    clearTimeout(timer);
    if (!document.hidden && target && !target.evaluated) check();
  });
  return (game) => {
    target = game;
    el("stopReceiving").hidden = true;
    el("checkEvaluation").hidden = false;
    text.textContent = "";
    check();
  };
}

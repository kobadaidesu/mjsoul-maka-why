// Keep the optional account suffix in the browser. Only the game ID goes to localhost.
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
    "未保存の牌譜です。取り込みを始めたら、専用Chromeの雀魂タブで ⌘L → ⌘V → Enter を押し、MAKAを表示してください。受信すると自動で開きます。",
  unsupported: "この牌譜に表示できる四人麻雀の局面がありません。",
  starting: "専用Chromeを準備しています…",
  listening:
    "受信待ちです（最大5分）。専用Chromeの雀魂タブで ⌘L → ⌘V → Enter を押して、MAKAを表示してください。",
  decoding: "牌譜を復元しています…",
  empty: "牌譜を受信できませんでした。受信待ちになってから、同じタブで開いてください。",
  mismatch: "指定した対局を受信できませんでした。貼り付けた牌譜を開いてください。",
  busy: "別の牌譜を取り込み中です。終了後にもう一度お試しください。",
  failed: "取り込めませんでした。専用Chromeで雀魂のタブを1つだけ開き、もう一度お試しください。",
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
    el("scanReplay").hidden = el("finishReplay").hidden = el("copyReplay").hidden = true;
    input.readOnly = scanning = false;
    el("findReplay").hidden = false;
    el("copyReplay").textContent = "URLをコピー";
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
  function lookup(action = "lookup") {
    const link = replayLink(input.value);
    if (!link) {
      status.textContent = "雀魂の「牌譜を共有」でコピーしたURLを貼り付けてください。";
      return;
    }
    const ticket = ++version;
    clearTimeout(timer);
    if (action === "lookup") {
      input.value = link.url;
      input.setSelectionRange(0, 0);
      input.scrollLeft = 0;
      status.textContent = "保存済みの牌譜を確認しています…";
    }
    if (action === "start") status.textContent = messages.starting;
    if (action === "finish") status.textContent = messages.decoding;
    input.readOnly = scanning = action !== "lookup";
    el("scanReplay").hidden = el("finishReplay").hidden = el("findReplay").hidden = true;

    fetch("/replay", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, id: link.id, known: games.length }),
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
          openGame(data.games, data.index);
          return;
        }
        const waiting = ["starting", "listening", "decoding", "saved"].includes(state);
        scanning = input.readOnly = waiting;
        status.textContent =
          state === "listening" && data.record
            ? "牌譜を受信しました。雀魂でMAKAを表示すると、評価を取り込んで自動で開きます。"
            : messages[state] || "保存しています…";
        el("scanReplay").hidden = !["missing", "empty", "mismatch", "failed"].includes(state);
        el("copyReplay").hidden = state !== "listening";
        el("finishReplay").hidden = state !== "listening";
        el("finishReplay").textContent = data.record ? "評価なしで開く" : "取り込みを終了";
        el("findReplay").hidden = waiting || !el("scanReplay").hidden;
        if (waiting) timer = setTimeout(() => lookup("status"), 900);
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
    if (!scanning) lookup();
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
  async function copy() {
    try {
      await navigator.clipboard.writeText(replayLink(input.value).url);
      el("copyReplay").textContent = "コピー済み";
    } catch {
      input.select();
      status.textContent = "URLを選択しました。⌘Cでコピーしてから専用Chromeに貼り付けてください。";
    }
  }
  el("scanReplay").onclick = async () => {
    const ticket = version;
    await copy();
    if (ticket === version) lookup("start");
  };
  el("copyReplay").onclick = copy;
  el("finishReplay").onclick = () => lookup("finish");
}

<!doctype html>
<html lang="ja">
  <meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>牌譜検討卓</title>
  <style>
    VIEWER_CSS
  </style>
  <div class="review-layout" inert>
    <main>
      <div id="loading" role="status">麻雀牌を読み込んでいます…</div>
      <div class="mat">
        <canvas id="felt"></canvas>
        <div class="inlay"></div>
      </div>
      <div class="table" id="table">
        <div id="riverHighlights" aria-hidden="true"></div>
        <div id="tableScores"></div>
      </div>
      <section class="dora-box" aria-label="ドラ表示牌">
        <h2>ドラ表示牌</h2>
        <div id="dora" class="indicators"></div>
        <footer><span id="honba"></span><span id="sticks"></span></footer>
      </section>
      <div id="myWind"></div>
      <div id="rack" class="rack" role="group" aria-label="手前の手牌"></div>
      <nav class="nav" aria-label="牌譜の再生">
        <button id="prevRound" aria-label="前の局" title="前の局">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path transform="translate(24 0) scale(-1 1)" d="M3 3h3v18H3zM9 3l13 9L9 21z" />
          </svg></button
        ><label class="round-menu"
          ><span id="roundJump"></span
          ><select id="navRounds" aria-label="再生する局を選択"></select></label
        ><button id="nextRound" aria-label="次の局" title="次の局">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 3h3v18H3zM9 3l13 9L9 21z" />
          </svg></button
        ><button
          id="prev"
          aria-label="自分の前の打牌"
          title="自分の前の打牌（←）"
          aria-keyshortcuts="ArrowLeft"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path transform="translate(24 0) scale(-1 1)" d="M6 3l14 9L6 21z" />
          </svg></button
        ><span class="turn" id="actor" title="← 前の巡目 ／ → 次の巡目（自分の打牌）"></span
        ><button
          id="next"
          aria-label="自分の次の打牌"
          title="自分の次の打牌（→）"
          aria-keyshortcuts="ArrowRight"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3l14 9L6 21z" /></svg></button
        ><button id="play" aria-label="自動再生">再生</button
        ><input type="range" id="step" aria-label="打牌を選択" min="0" step="1" /><output
          id="pos"
        ></output>
      </nav>
    </main>
    <aside class="trip-list" aria-label="局の検討">
      <div class="game-line">
        <label class="game-choice">
          <select id="games" aria-label="牌譜を選択"></select>
        </label>
        <button id="openReplay" aria-haspopup="dialog" title="雀魂の牌譜URLを貼り付ける">＋ 牌譜URL</button>
        <button id="reveal" aria-pressed="true" aria-label="実戦の打牌を表示">
          <svg viewBox="0 0 24 24">
            <path d="M2 12Q12 -3 22 12Q12 27 2 12Z" />
            <circle cx="12" cy="12" r="3" />
            <path class="slash" d="M3 3L21 21" />
          </svg>
        </button>
      </div>
      <div id="evaluationNotice" hidden>
        <span id="evaluationText" role="status"></span>
        <button type="button" id="stopReceiving" hidden>受信終了</button>
        <button type="button" id="checkEvaluation">再確認</button>
      </div>
      <label id="manualLabel" hidden
        >自分の席
        <select id="manualSeat"></select
      ></label>
      <div class="round-line">
        <label class="choose"
          ><span id="roundName"></span
          ><select id="rounds" aria-label="局を選択"></select
        ></label>
        <span class="grade">一局評価 <b id="roundRating"></b></span>
      </div>
      <section class="comparison" aria-label="この一打の評価">
        <div class="turn-line">
          <h2 id="ratingTurn"></h2>
          <span id="gap"></span>
        </div>
        <div id="best" class="choice"></div>
        <div id="actual" class="choice"></div>
        <details class="candidates">
          <summary>候補をすべて見る</summary>
          <div id="ratings"></div>
        </details>
        <button id="askTurn" aria-controls="questionPane" aria-keyshortcuts="Enter">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 20h16M5 16l1-4L16 2l3 3L9 15zM13 5l3 3" />
          </svg>
          この一打について質問 <kbd>Enter</kbd>
        </button>
      </section>
      <header class="list-head">
        <h2>自分の打牌</h2>
        <div role="group" aria-label="打牌の絞り込み">
          <button id="all" aria-pressed="true">すべて</button
          ><button id="mistakes" aria-pressed="false">ミスのみ</button>
        </div>
      </header>
      <div id="trips"></div>
    </aside>
    <section id="questionPane" aria-labelledby="questionTitle" hidden>
      <header class="question-head">
        <button id="closeQuestion" class="text-button" aria-keyshortcuts="Escape" title="打牌一覧に戻る（Esc）">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 5l-7 7 7 7M3 12h18" /></svg>
          打牌一覧に戻る <kbd>Esc</kbd>
        </button>
        <button id="pinJump" class="text-button">この局面に戻る</button>
      </header>
      <div class="pin">
        <h2 id="questionTitle" tabindex="-1"><span id="pinLabel"></span><span id="pinGap"></span></h2>
        <div id="pinBest" class="choice"></div>
        <div id="pinActual" class="choice"></div>
      </div>
      <fieldset class="providers" aria-describedby="providerHint">
        <legend>回答先</legend>
        <div class="provider-tabs">
          <label><input type="radio" name="provider" value="local" checked />Mac内AI</label>
          <label><input type="radio" name="provider" value="codex" />Codex CLI</label>
          <label><input type="radio" name="provider" value="claude" />Claude Code</label>
        </div>
        <div id="cliSettings" hidden>
          <label>モデル<select id="cliModel"></select></label>
          <label>Effort（推論の強さ）<select id="cliEffort"></select></label>
        </div>
        <p id="providerHint"></p>
        <p id="usageTotal" title="ページを開いてから、この回答先で計測できた全局面の合計です。再読み込みでリセットされます。"></p>
      </fieldset>
      <div id="chatLog" role="log" aria-label="質問と回答"></div>
      <div id="chatStatus" role="status"></div>
      <div id="suggestions" aria-label="質問候補"></div>
      <form id="questionForm">
        <div class="question-tools">
          <label for="questionInput">質問</label>
          <button type="button" id="editStyle" aria-haspopup="dialog">
            <span id="styleSummary"></span>回答の設定
          </button>
        </div>
        <textarea
          id="questionInput"
          maxlength="500"
          rows="2"
          placeholder="どの牌を残すと手が広がる？"
        ></textarea
        ><button id="questionSubmit" disabled>送信</button>
      </form>
      <dialog id="styleDialog" aria-labelledby="styleTitle">
        <form id="styleForm">
          <header><h2 id="styleTitle">回答の設定</h2><span id="styleProvider"></span></header>
          <div class="style-grid">
            <label>回答の長さ<select name="length"></select></label>
            <label>解説レベル<select name="level"></select></label>
            <label>口調<select name="tone"></select></label>
            <label>解説の重点<select name="focus"></select></label>
          </div>
          <p id="stylePreview"></p>
          <label for="styleCustom">カスタム指示</label>
          <textarea name="custom" id="styleCustom" maxlength="500" rows="4" placeholder="例　最初に推奨牌を示して、次に自分が切った牌のメリットも教えて。"></textarea>
          <p id="styleHint"></p>
          <footer>
            <button type="button" id="resetStyle">初期設定に戻す</button>
            <button type="button" id="cancelStyle">キャンセル</button>
            <button type="submit" id="saveStyle">保存</button>
          </footer>
        </form>
      </dialog>
    </section>
  </div>
  <dialog id="replayDialog" aria-labelledby="replayTitle">
    <form id="replayForm">
      <header><h2 id="replayTitle">牌譜を開く</h2>
        <button type="button" id="closeReplay" aria-label="閉じる">閉じる <kbd>Esc</kbd></button>
      </header>
      <label for="replayInput">雀魂の牌譜URL</label>
      <input id="replayInput" type="text" maxlength="300" spellcheck="false" autocomplete="off"
        placeholder="雀魂牌譜:https://game.mahjongsoul.com/?paipu=…" autofocus />
      <p id="replayStatus" role="status"></p>
      <footer>
        <button type="button" id="scanReplay" hidden>雀魂で開く <kbd>Enter</kbd></button>
        <button type="button" id="finishReplay" hidden>取り込みを終了</button>
        <button type="submit" id="findReplay">開く</button>
      </footer>
    </form>
  </dialog>
  <script type="application/json" id="cliOptions">CLI_OPTIONS</script>
  <script type="application/octet-stream" id="tile-models">TILE_LIBRARY</script><script id="records" type="application/json">RECORD_DATA</script><script>BUNDLED_CODE</script>
</html>

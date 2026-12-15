# Roadmap / 作業引き継ぎ

このファイルは進行中の改善作業の引き継ぎ資料です（Claude Code / codex どちらが続きを担当しても読めるように維持する）。
プロジェクトの憲法は [AGENTS.md](../AGENTS.md)、実測の根拠は [protocol-findings.md](protocol-findings.md)、設計判断は [decisions.md](decisions.md)。**実測なき推測実装の禁止**は改善作業にもそのまま適用される。

## 現在の全体像（2026-09-06 時点、Phase 0–4 完了）

```text
capture (CDP観測, internal/capture)
  → decode (envelope/Wrapper/dynamicpb, internal/decode)
  → extract (局・決断・手牌再生 + MAKA結合, internal/extract)
  → store (data/games/{uuid}.json, internal/store)
  → mcp (list_games / get_round / find_mistakes, internal/mcp)
```

- envelope・牌譜形式・MAKA(Seer) の実測は protocol-findings.md の
  `#phase1-live-capture` `#phase1-reload-capture` `#phase2-record-decode` `#phase3-maka-join` を参照。
- 実測用の private データ: `data/captures/`（capture 2 本 + 観戦 1 本）、`data/games/`（1 半荘、MAKA 結合済み）。
- envelope profile: `.cache/mjcap/protocol/lobby-envelope-20260905.json`、liqi binding: `.cache/mjcap/liqi/*.meta.json`。

## 改善キュー（ユーザー承認済み、各機能 1 ブランチ）

### ① ingest ワンコマンド取り込み — branch `feature/ingest`

状態: **main へ取り込み済み**（`bb50e81` = PR #4 merge。2026-09-10 に `git merge-base --is-ancestor` で main の祖先であることを確認）

- 検証実績（実装時）: 実機での attach→capture→decode 連結を確認。
- 未検収: 実牌譜の保存（「受信表示 → Ctrl-C → 保存結果」の一連照合。下記「未検収項目と手動検収手順」で実施）。2026-09-10 の取り込み確認はコミットの祖先確認のみ。

- 目的: 「Chrome 起動 → capture → decode --games-dir」の 3 手順を `mjcap ingest` 1 コマンドにする。
- 設計: capture と同じ attach → `ingest ready` 表示 → ユーザーが牌譜 + MAKA を手動で開く → Ctrl-C → その capture を即 decode して store へ。既存の capture/decode 実装を配線するだけで新しいプロトコル知識は持たない。
- `--liqi-meta` / `--protocol` は省略時に自動探索: `.cache/mjcap/liqi/*.meta.json` と `.cache/mjcap/protocol/*.json` がそれぞれ**ちょうど 1 個**ならそれを使い、複数あれば明示指定を要求（推測選択はしない）。
- 受け入れ: 実 Chrome で牌譜を開いて 1 コマンドで data/games/ に保存されること。既存テストが緑のまま。

### ② 自席（self_seat）の自動判定 — branch `feature/self-seat`

状態: **main へ取り込み済み**（`4a3ecae`。2026-09-10 に main の祖先であることを git で確認）

- 検証実績（実装時）: 実 capture で self_seat=2 を検出し、UI 検証済みの席と一致。ログイン通信の無い capture では従来どおり seat 必須。2026-09-10 の取り込み確認はコミットの祖先確認のみで、再検証は行っていない。
- TODO(verify): `ResLogin.account_id` の照合実測は decisions.md（2026-09-06）に記載があるが、protocol-findings.md に日時・方法つきの記録が無い。findings へ根拠を補完するまで、この件に関する CONFIRMED の追加はしない。

- 目的: `find_mistakes` の seat 指定を省略可能にする。
- 設計: capture 内のログイン応答（`.lq.Lobby.oauth2Login` の応答 `.lq.ResLogin`。field は decode 時に descriptor から解決）から自分の account_id を**メモリ上でのみ**取得し、`RecordGame.head.accounts[].{account_id, seat}` と照合して **seat 番号だけ**を `Game.SelfSeat` に保存する。account_id・nickname は保存もログもしない（憲法 §25/§45）。
- capture にログイン通信が無い場合（attach がログイン後）は判定不可 → SelfSeat 省略、従来どおり seat 必須。
- `find_mistakes`: seat 省略時、stored SelfSeat があればそれを使用（憲法 §29 の仕様どおり）。無ければ従来の明示エラー。
- 注意: ResLogin の account_id field 名は実測（capture 2 のリロードログイン応答）で確認してから使うこと。

### ③ 盤面の完全復元 — branch `feature/board-state`

状態: **main へ取り込み済み**（`d4f8c12`。2026-09-10 に main の祖先であることを git で確認）

- 検証実績（実装時）: LiQiSuccess の意味を実測で確定し、実牌譜 10 局で old_scores 照合 10/10・供託/残り牌数の整合を確認（findings #board-state 参照）。2026-09-10 は取り込み確認のみ。

- 目的: 各決断に「河・副露・各家のリーチ状態・残り牌数・供託」を付け、LLM 解説を具体化する。
- 設計: extract の再生ループは既に全イベントを舐めているので、状態を広げるだけ。
  - 河: DiscardTile を seat 別に蓄積（ChiPengGang で最後の 1 枚が取られる点に注意 — froms の他家分が「取られた牌」）。
  - 副露: ChiPengGang / AnGangAddGang から tiles+froms を保存。
  - リーチ: is_liqi/is_wliqi の成立（LiQiSuccess が DealTile.liqi に来る点は要実測確認）と供託・点数変動。
  - 残り牌数: RecordDealTile.left_tile_count（実測済み field）をそのまま使う。
- 検証: 実 capture で「河の合計 + 手牌 + 副露 + 王牌」が矛盾しないこと、リーチ棒と点数連続性の整合。
- schema: 追加 field のみ（破壊的変更なしなので schema_version は 1 のまま。§28）。

### ④ 鳴き行動値の実測 — branch `feature/call-actions`

状態: **main へ取り込み済み**（`4c43f1c`。2026-09-10 に main の祖先であることを git で確認）

- 検証実績（実装時）: 2=チー下/3=チー中/4=チー上/5=ポン/6=カン を実行18/18・フィージビリティ86/86で確定（findings #call-actions 参照。SeerCandidate.kind として出力）。2026-09-10 は取り込み確認のみ。

- 目的: SeerPrediction.action の 2/3/4/5 を確定し、鳴き機会の分析を可能にする。
- 仮説（未確定・要実測）: 1=見送り(確定済), 5=ポン(1例確認), 6=カン(1例確認), 7=和了(確定済) から類推して 2/3/4=チーの 3 変化（喰い位置）ではないか。
- 実測方法: capture 1 の 18 件の実際の副露（RecordChiPengGang: type0=順子形/type1=刻子形）と、直前の call_opportunity イベントの候補 action を突合。チーの喰い位置（取った牌が順子の下/中/上）と action 値の対応を全件で検証する。
- 全件矛盾なしなら CONFIRMED として findings に記録し、`tileFromSeerAction` 同様の変換で SeerCandidate に kind ラベルを付与。矛盾が残る値は raw のまま。

### ⑤ プロンプト整備 — branch `feature/prompting`

状態: **main へ取り込み済み**（`df580e2` で追加、`89d26b6` で analyze_game prompt をユーザー判断により削除し server instructions のみ残す。2026-09-10 に両コミットが main の祖先であることを git で確認）

- MCP server `instructions` のみ（接続時に全クライアントへ渡る解釈ガイド: 牌表記、score の読み方と未検証の注意、delta 不明≠0、河は鳴かれ牌も保持、kind 一覧、推奨フロー）。
- prompt テンプレート（analyze_game）は一度実装したが、素の依頼で同等の分析が出るためユーザー判断で削除。再追加するなら価値を再確認してから。
- 記載内容は実測済み事実と「未検証」の明示のみで構成し、findings と矛盾させないこと。

### ⑥ ingest の親しみやすい進行表示 — branch `feature/ingest-friendly-ui`

状態: **main へ取り込み済み**（実 Chrome で接続〜失敗案内までの表示は確認済み）

- 未検収: 実牌譜での `[rx] 牌譜/MAKA 受信` 行の実表示（下記「未検収項目と手動検収手順」で①と同時に実施）。

- 目的: `maka`（= `mjcap ingest`）実行時に、工程（接続 / スキャン中 / 牌譜・MAKA 受信 / 解析 / 保存）が `[ok]` / `[..]` / `[rx]` / `[!!]` / `[err]` のステータスタグで分かる進行表示を出す。
- 設計: `internal/cli/progress.go` の `friendly`（slog.Handler）が既存ログを変換するだけ。capture/decode は logger 注入（`runCaptureWith` / `runDecodeWith`）以外変更なし。キャッチ検出は `--log-names` の message 名（fetchGameRecord / fetchSeerReport / oauth2Login の received）を利用し、payload・URL・個人情報は表示しない。`body_budget_limit` 等の body 状態警告は表示から抑制（private capture には従来どおり全記録）。
- 既定 ON。従来の構造化ログは `mjcap ingest --plain`。

### ⑦ 過去 capture のログイン再利用による自席判定 — branch `feature/login-reuse`

状態: **完了（main へマージ済み）**（実データで確認: login なし capture の decode が別 capture のログイン応答を再利用し self_seat=3 を判定・保存）

- 目的: スキャン中にログイン通信が無くても self_seat を判定する。②の制約（attach がログイン後だと判定不可）の解消。
- 設計: decode 時に現 capture にログイン応答が無ければ、`--login-from-captures DIR`（ingest は既定で `data/captures` を渡す、`--reuse-login=false` で無効化）の capture を新しい順に走査し、最初に見つかったログイン応答の account_id を**メモリ上のみ**で席テーブルと照合する。HMAC 等の識別子保存はしない — raw capture が既に private (0600, Git 対象外) に ID を保持しているため、新たな保存先を作らない方が露出面が増えない。
- 複数アカウント対策（共有ディレクトリ）: 席テーブルに一致した既知 ID がちょうど 1 件のときだけ採用。0 件・複数件は従来どおり不明。
- ログには再利用元 capture のファイル名のみ出す。account_id は保存・ログ出力とも一切しない（憲法 §25/§45 維持）。

### ⑧ ingest の HTTP body 追加取得を既定で無効化 — branch `feature/ingest-http-bodies`

状態: **実装・コード/自動検証の検収完了（実機検収待ち）**（2026-09-10 設計担当が 47f4fa5 の差分・テスト生出力を検収）。取り込み先: [PR #15](https://github.com/kobadaidesu/mjsoul-maka-why/pull/15)

- 実装: `--http-bodies` を capture（既定 true）と ingest（既定 false）に追加。無効時は getResponseBody を一切発行せず、http_metadata は `body_status: "disabled"` で保存（URLPattern/selected より優先）。WebSocket・metadata・loadingFinished/Failed・遅着 CDP reply は従来どおり raw 完全保持。設定は capture_context の `http_bodies`（false でも省略しない）に記録。`ingest --http-bodies` で従来動作へ再有効化。
- 自動検証（合成テスト、2026-09-10）: 無効時 body 要求 0・pending/responses 追加 0、raw params/result の bytes 単位一致、WS イベントの有効/無効間一致、http_bodies 設定の異なる合成 capture を実 offline decoder に通した非空応答の完全一致、同一イベント列で無効側の合成 JSONL 3615→3198 bytes・body 要求 1→0（この実行での値であり実データの削減率ではない）、実 flag parse と runIngest→capture 受け渡し境界、旧 capture_context の後方互換、disabled の警告抑制、既存 budget/oversize 系の維持。
- 実機未確認: 削減後の実 capture サイズは未実測。根拠の実測値（2026-09-10 集計、MB は 10^6 バイト。尺度に注意: 以下は JSONL 行サイズ基準で、payload 実バイトとは別尺度）: 71 秒の capture の JSONL 全体 32.2MB、うち http_response 行の合計 28.9MB・websocket 行の合計 0.5MB。websocket の payload 実バイト合計は 0.15MB。budget は予約込み判定のため「128MiB 取得済み」の意味ではない。body 追加取得分の削減を見込むが、絶対サイズは保証しない。
- 検収手順（次回の手動 ingest 時、下記の①⑥手順と同時に実施可）: `./scripts/maka` → 牌譜+MAKA を開く → Ctrl-C 後、(a) capture 冒頭の capture_context に `"http_bodies":false` があること、(b) http_metadata が `"body_status":"disabled"` で、getResponseBody 由来の body 保存（`body_base64` 付き `http_response`）が無いこと — 遅着 `cdp_reply` の `CDPResult` 保持は正常であり不合格条件にしない、(c) `[rx]` 受信・MAKA 結合・保存が従来どおりであること、(d) capture ファイルサイズを従来（30MB 級）と比較して記録すること。

### ⑨ CLI 内部整理 — branch `feature/cli-refactor`

状態: **コード・自動検証の検収完了**（2026-09-10 設計担当が `dcab2e8` の差分・テスト生出力を検収。外部挙動・保存 JSON・終了コード・既存ログ文言は不変。例外: plain ログの対応行に `cli_event` 属性が追加される）。取り込み先: [PR #16](https://github.com/kobadaidesu/mjsoul-maka-why/pull/16)

- 検収済みの自動検証: 合成 capture の到着順（report→game→login でも正規化 JSON が完全一致）、保存 JSON と `--out` の内容一致、保存時刻が当該 game response イベントと完全一致、store/`--out` の 0600、通常ログ・正規化 JSON への識別子非露出、`--out` 拒否時の既存 bytes 保持、後続 game 失敗時の先行保存維持、並列 runner の独立、固定 `cli_event` による表示分類（文言変更耐性・旧文言非分類・実経路）。

- 内容（3 件、詳細は decisions.md 2026-09-10）:
  1. ingest の capture 実行依存を関数引数で注入（可変グローバル `runCaptureFn` を廃止）。並列に独立実行しても共有状態がないことをテストで確認。
  2. decode を引数処理 / capture 収集 / 結合と順次保存 / JSON 出力に分割。逐次 join→store と後続失敗時の先行保存維持、open/close のエラー境界は従来どおり。合成 capture（wire フレーム + 実 evidence ファイル）で CLI 実経路の end-to-end 試験を追加。
  3. 進行表示を英語ログ文言への完全一致から `cli_event` 属性（固定 CLI 識別子）に置き換え。発行側 → handler の実経路試験で識別子の付与漏れを検知。
- 未確認: capture の成功系 emitter（opened/ready/stopped/interrupted）の発行 → handler の実経路試験は今回未実施（実施済みなのは表示処理の合成試験・発行箇所の差分確認・失敗系 discover の実経路まで）。次回の実機 ingest（①⑥⑧の検収手順）で進行表示が従来どおり出ることを確認する。

### ⑩ ローカル牌譜検討卓 — branch `feature/review-table`

状態: **実装・ローカル検証済み**。起動手順は [README](../README.md#保存した四麻を-牌譜検討卓-で振り返る) を参照。

- 自席固定の3D表示、打牌移動、局別の MAKA 評価、候補との比較、ミスの絞り込み、質問欄の局面固定と復帰を実装した。
- 合成データで手牌、連荘をまたぐ移動、評価の欠損、向聴数と受入を検証した。ローカル画面で副露、立直と通常打牌の併記、オレンジの打牌枠と Esc 復帰を確認した。
- 対象は盤面つきの四麻。三麻と MAKA の内部判断は対象外。牌の GLB、実牌譜を含む HTML、画面キャプチャ、端末のモデル実行ファイルは同梱しない。

### ⑪ 検討卓の回答先切り替え — branch `feature/review-providers`

状態: **実装・ローカル検証済み**。質問欄の Mac 内 AI、Codex CLI、Claude Code は回答先ごとに会話を分離する。合成局面で3つの回答先の評価差を確認し、画面での切り替えと Esc 復帰も検証した。ゲーム通信、外部公開、API キーの利用は追加しない。

## 未検収項目と手動検収手順（次回の実取り込み時に実施）

対象: ①の実牌譜保存、⑥の実機 `[rx]` 受信行、⑧の実機削減効果。ユーザーの手動操作が必要（ゲーム通信の自動操作は憲法により禁止）。

手順:

1. `./scripts/maka`（または `maka`）を実行し、進行表示が `[..] スキャン中` になることを確認する。
2. Chrome の雀魂で牌譜を開き、MAKA を表示する（複数件可）。開くたびにターミナルへ `[rx] 牌譜 N 件目を受信` / `[rx] MAKA 評価 N 件目を受信` が出ることを確認する（⑥）。
3. ターミナルで Ctrl-C。`[ok] 保存: data/games/<uuid>.json` の行が、開いた牌譜の件数ぶん出て、該当ファイルが実在することを確認する（①）。
4. 終了コードが 0 であることを確認する（`echo $?`）。

記録項目（実施後、①⑥の状態欄へ日時つきで追記する）:

- 実施日時 / mjcap の git HEAD
- game_version・liqi resource_version（capture 冒頭の `capture_context`、または fetch-proto ログ）
- 開いた牌譜の件数・`[rx]` 表示の有無と件数・保存された件数・終了コード

## 完了済み機能の落ち穂（優先度低・未着手）

- NOTIFY(0x01) の実測 → envelope profile の notify 補完（ロビー通知が来るキャプチャ待ち）。
- `SeerScore.rating` → グレード表示（D+ 等）の変換規則確定（MAKA 画面のスクショ数枚で可能）。
- UI「全体評価」の取得元特定。三麻（RecordBaBei）。`seer_index` の意味。
- 雀魂アップデートで liqi が変わった際の追従導線（unknown field 検出時の案内強化）。

## 作業規約（引き継ぎ時の注意）

- ブランチ名は上記のとおり。**こまめに commit**、完了時に main 向け PR。コミット・PR に AI attribution は付けない。
- 実測が必要な項目は必ず capture から確認し、protocol-findings.md へ日時・方法つきで記録してから実装する。
- private データ（data/、.cache/）はコミットしない。プレイヤー名・account_id を保存・ログ出力しない。
- 完了したらこのファイルの該当セクションの「状態」を更新すること。

### ⑫ 質問中の打牌比較 — branch `feature/review-notes`

検討欄の上部に局・巡目・MAKA 推奨・打った牌・評価差を固定。別の巡目を見ても比較対象は変わらず、打牌を隠すと質問欄でも牌と評価差を伏せる。Mac 内の比較では候補ごとの評価、向聴数、受け入れの種類と牌名を確認できる。

### ⑬ Enter で質問欄を開く — branch `feature/review-enter`

実装・ローカル検証済み。打牌の移動後に Enter を押すと、その一打の質問欄にカーソルが移る。入力中の Enter は改行、Esc は打牌一覧に戻る。局の選択と日本語の変換確定は従来どおり。

### ⑭ 検討卓の書体 — branch `feature/review-system-font`

実装・ローカル検証済み。打牌一覧、質問欄、卓中央の点数表示に端末の標準 UI フォントを使用。幅 390、1280、1512 px で見出しや操作ボタンに文字のはみ出しがないことを確認した。

### ⑮ 手牌の評価値の位置

実装・ローカル検証済み。手牌の上端から牌の高さの17%まで評価値のラベルを重ねた。打牌と立直の評価が並ぶ場合も、牌の絵柄と再生ボタンにかからないことを確認した。

### ⑯ 手牌と同じ捨て牌の強調

実装・ローカル検証済み。手牌にカーソルを合わせるかタップすると、4人の河から同じ牌を探して光らせる。赤五と通常の五、3人の河に同じ牌がある局面、巡目を変えたときの解除を確認した。

### ⑰ 質問ごとのトークン表示

回答ごとの入力・出力・合計とキャッシュの内訳、回答先ごとのページ内累計を表示。Mac 内モデルの実測、モデルを呼ばない場合のゼロ表示、外部 CLI の模擬応答での集計と回答先切り替えを確認した。

### ⑱ 回答先ごとのモデルと Effort

質問欄で Codex CLI と Claude Code のモデルと Effort を指定できる。CLI への引数、未対応の組み合わせの拒否、設定の復元、送信時の設定表示をローカルで検証した。外部 CLI の回答にはテストデータを使用した。

### ⑲ 回答の設定

長さ・解説レベル・口調・重点とカスタム指示を回答先ごとに保存。PC 幅とスマホ幅で表示を確認し、Esc での下書き保持、再読み込み後の復元、初期設定へのリセット、質問候補への適用を検証した。Mac 内の自由回答は指定した書き出しと文字数を実測し、評価差は従来どおりトークン消費ゼロを確認した。外部 CLI の送信内容と応答処理は模擬テストで確認した。

### ⑳ 検討卓で牌譜URLから対局を開く

保存済みの四人麻雀を対局 ID で照合し、未保存なら専用 Chrome での受信を GUI から開始できる。新しい対局は既存の順番を変えずに追加する。保存済み5件の照合、模擬受信での自動終了・不一致除外、空の一覧への追加をローカルで検証した。実際の新規対局での受信から MAKA 表示までの通し確認は未実施。

### ㉑ 受信記録からの牌譜復元

URL の貼り付けで保存済みの対局と過去の受信記録を検索する。Chrome を起動せず、5対局すべての盤面・自席・MAKA 評価を一時ディレクトリに復元できた。未受信の対局では明示的に「雀魂で開く」を押すと、専用 Chrome でそのリンクを開いて受信を待つ。タブの照合と使い切りリンクは模擬データで検証した。未受信の牌譜を雀魂側の操作なしで取得する機能はない。

### ㉒ 牌譜 URL からの自動取得に向けた設計レビュー

[設計案と検証条件](replay-automation.md) を作成。ローカルでの実装結果は㉓に記載。未受信の牌譜と作成済み MAKA 評価について、利用が認められた取得元の有無はそれぞれ未確認。

### ㉓ 盤面を先に表示し、同じ対局へ MAKA 評価を追加

端末内で実装・検証済み。受信記録が別でも対局と行動列を検証して結合する。評価を外した5対局のコピーで2,402打牌の評価を復元した。新しい記録の自動検出、重複防止、質問の版管理を検証。外部取得の条件は [設計書](replay-automation.md) を参照。

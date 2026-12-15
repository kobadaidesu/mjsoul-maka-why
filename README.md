# mjcap — 雀魂 MAKA 牌譜観測

## 課題

雀魂の公式 AI「MAKA」は各打牌に評価値を付けてくれますが、**なぜその選択が悪いのかという理由は教えてくれません**。評価画面のスクリーンショットを LLM に読ませて解説させる手もありますが、牌姿・河・点数を画像から読み取る処理は複雑なわりに精度が出ず、実用になりませんでした。

## 解決

画像ではなく**データとして**渡せばいい、というのがこのツールです。ユーザー自身がブラウザで開いた牌譜と MAKA 表示の通信を**読み取り専用**で観測し、牌譜（盤面・全決断）を再構築して MAKA の評価値と結合し、MCP サーバとして LLM に提供します。LLM は正確な盤面と評価値をそのまま受け取れるので、「この打牌はなぜ悪いか」「MAKA の推奨とどれだけ差があるか」を高速かつ高い精度で解説できます。

```
牌譜 + MAKA 表示 ──(読み取り専用で観測)──> 再構築・結合 ──(MCP)──> LLM が理由を解説
```

Phase 0〜4 は完了しています（各 Phase はユーザー承認を経て進行。実測の根拠は [docs/protocol-findings.md](docs/protocol-findings.md)、設計判断は [docs/decisions.md](docs/decisions.md)、進行中の改善は [docs/roadmap.md](docs/roadmap.md)）。

- ゲームサーバへ独自の通信は一切送りません（観測のみ。詳細は [AGENTS.md](AGENTS.md)）
- プレイヤー名・account id は保存もログ出力もしません（保存されるのは seat 番号・牌・点数・game uuid のみ）
- プロトコルの推測実装はせず、実測で確認できた形式だけを扱います

## クイックスタート

### 初回セットアップ

```sh
# 1. ビルドと schema 取得
make build
./bin/mjcap fetch-proto --cache-dir .cache/mjcap/liqi

# 2. envelope profile の実測（.cache/mjcap/protocol/ に 1 個作る）
#    手順: docs/phase1-capture.md（プロトコル形式は同梱しない方針のため、各自 1 回実測が必要）

# 3. MCP サーバとして LLM クライアントに登録
claude mcp add --scope user mjcap -- "$PWD/bin/mjcap" mcp --games-dir "$PWD/data/games"
```

### ふだんの取り込み — `maka`

```sh
./scripts/maka
```

これだけで専用 Chrome（普段のプロファイルとは別）が起動して雀魂が開きます。ログインして牌譜を開き MAKA を表示（複数件続けて可）→ ターミナルで Ctrl-C すると自動で decode・保存されます。どこからでも打てるようにするには alias を張ってください:

```sh
alias maka="$HOME/path/to/mjsoul-maka-why/scripts/maka"
```

あとは LLM に「この半荘のミス打牌を MAKA の数値付きで解説して」と聞くだけです。

### 保存した四麻を [牌譜検討卓](review/) で振り返る

盤面つきの四人麻雀の対局を表示します。牌譜が0件でも起動できます。Node.js 22.12 以降、Python 3.10 以降、WebGL 2 に対応したブラウザと、手元の `mahjong_34_glb_v4` 一式が必要です。牌素材は同梱していません。

リポジトリ直下から実行します。素材のディレクトリには `tile_index.csv` と `exports/` が必要です。

```sh
make build
cd review
npm ci --ignore-scripts
python3 pack_tiles.py "$HOME/Downloads/mahjong_34_glb_v4"
npm run build
npm start
```

[ローカルの検討卓](http://127.0.0.1:18749/) を開きます。終了は Ctrl-C。ビルド後の Mac では `review/検討卓を起動.command` からも開けます。

- ← / → で自分の打牌、Shift + ← / → で全員の打牌を移動します。自席が未記録の場合は右側で自分の席を選びます。
- 手牌にカーソルを合わせると、4人の河にある同じ牌が水色に光ります。赤五は同じ種類の五として扱います。タッチ操作ではタップで選択し、同じ牌をもう一度タップするか、牌の外をタップすると解除できます。
- 金色は MAKA の最高評価、オレンジの枠は実際に切った牌です。右側の「ミスのみ」は評価差のある打牌と候補外の打牌を抽出します。「論外！」は記録された候補に含まれないという表示です。評価の記録自体がない局面は省きます。
- Enter で「この一打について質問」を開き、現在の局面を固定して入力を始められます。入力中の Enter は改行です。質問中も、MAKA 推奨と打った牌の評価を並べて確認できます。Esc で元の打牌に戻ります。評価差と推奨打牌の形の比較は端末モデルなしでも使えます。受入は見えている牌の枚数を差し引く前の種類数です。
- 回答先の初期値は「Mac内AI」です。Mac での自由質問は Foundation Models を使います。対応する macOS と Swift 環境で、`review/` から `swiftc -parse-as-library -O answer.swift -o ../.cache/review-qa/review-answer` を実行してください。回答は端末で生成した見立てです。MAKA の内部判断は記録に含まれません。

#### 牌譜URLから開く

検討卓で ⌘V、または「＋ 牌譜URL」から日本版の共有リンクを貼り付けます。「雀魂牌譜:」も含めてコピーできます。貼り付けた時点では対局 ID だけをローカルで照合します。

1. 保存済みなら自分の最初の打牌に移動します。
2. 保存前の牌譜は `data/captures/` の受信記録から復元します。まだ見つからない場合、貼り付け画面を開いている間は8秒ごとにMac内を再確認します。別の取り込みでその対局が追加されると自動で開きます。
3. 盤面があれば先に表示します。評価がない場合は、開いている対局について受信記録の変更を確認します。元の打牌列を復元できれば、別の記録に残った同じ対局の MAKA 評価も追加できます。局・巡目・自席・質問の下書きを維持し、更新前の回答は「評価更新前」と表示します。設定と会話の紐付けには `data/privacy.key` から生成した端末固有の対局キーを使います。
4. 未受信の牌譜を雀魂から直接ダウンロードする機能はありません。手動で取り込むには「雀魂で開く」を選択し、必要ならログインして MAKA を表示してください。盤面の表示後も評価を待つ間は「受信終了」で受信を止められます。

「雀魂で開く」を選んだときだけ、ローカルサーバーが完全な共有リンクを一時的に受け取り、20秒間有効な使い切りのローカル URL から専用 Chrome に渡します。共有リンクは AI や CLI 引数には渡しません。専用 Chrome の閲覧履歴には残る場合があります。同じ対局を複数のタブで開いている場合は余分なタブを閉じてください。受信待ちは最大5分です。

ツールはゲーム API に問い合わせません。取り込み中の通信記録は通常の `maka` と同様に非公開の `data/captures/` に残り、指定した対局と一致するデータだけが `data/games/` に追加されます。貼り付け画面を開いている間は Esc で終了します。次回からは再ビルド不要です。別途 CLI で追加した対局も URL から読み込めます。

#### 回答の設定

質問欄の右上の「回答の設定」で、長さ・解説レベル・口調・解説の重点を選べます。カスタム指示は500文字まで入力でき、選択内容より優先するようモデルに伝えます。「保存」でこのブラウザに回答先ごとに記憶し、次の質問から適用します。Esc で変更を破棄して質問欄に戻れます。

初期値は「簡潔・中級者・丁寧・総合」です。結論から200字以内で、麻雀用語を使って自分の打牌と推奨牌の違いを説明するよう依頼します。文字数は目安です。Codex CLI と Claude Code は質問時にこの指示も各サービスへ送ります。Mac内AI では自由回答に適用し、評価差や受け入れなどの定型表示は変わりません。

#### トークン数の見方

各回答の下に入力・出力・合計、回答先の下にその回答先の全局面の累計を表示します。累計はこのタブで計測できた回答分です。再読み込みでリセットされます。記録を取得できない回答は「不明」と表示し、合計から除外します。キャッシュの読み込み・作成は入力の内訳です。サービスの残り利用枠や請求金額は表示しません。

Mac 内で牌譜を計算するだけの回答は 0 トークンです。モデルを使ったときは、質問の分類と文章生成の使用分を合算します。端末内の使用量を取得するには macOS 27 以降と対応する SDK で上記の Swift プログラムを再ビルドしてください。外部の利用枠には影響しません。

#### Codex CLI と Claude Code に聞く

質問欄で「Codex CLI」か「Claude Code」を選び、質問候補を押すか質問を送信します。先に端末で `codex login`（ChatGPT）または `claude auth login`（Claude.ai）でログインしてください。動作確認したバージョンは Codex CLI 0.177.4、Claude Code 2.1.346 です。

- 「モデル」と「Effort（推論の強さ）」はそれぞれ選択できます。「CLI標準」を選んだ項目は CLI に指定を渡しません。設定は回答先ごとにこのブラウザに保存し、次の質問から使います。モデルを替えても同じ回答先・局面の会話は引き継ぎます。回答には質問時に指定した設定を表示します。
- Codex の候補はビルド時に端末のモデル一覧から取得します。モデルを変更して選択中の Effort が使えなくなると「CLI標準」に戻ります。Claude Code では Sonnet、Opus、Haiku、Fable の別名を使います。実際に使えるモデルや推論の強さは契約や管理者の設定により異なります。
- 送信時に選んだサービスの利用枠を使います。質問、固定した局面の手牌・河・副露・点数・ドラ・MAKA 評価・受入計算と、その局面・回答先での直近4メッセージまでを渡します。選択を切り替えただけでは送信しません。
- 会話と下書きは局面・回答先ごとにこの画面で保持し、再読み込みで消えます。回答中に別の回答先に切り替えても、元の回答は元の会話に届きます。
- API キー認証での利用や別の回答先への自動切り替えは行いません。MCP の外部公開は不要です。端末外に局面を送りたくないときは「Mac内AI」を選んでください。

**生成した `.cache/mjcap-review-table.html` は実牌譜を含む私用ファイルです。** 共有・公開しないでください。サーバーはループバック専用で、同じ端末の他のプロセスからはアクセスできます。

## コマンド

### maka — Chrome 起動 + ingest のラッパ（ふだん使うのはこれ）

`scripts/maka` は「デバッグ用 Chrome（ポート 9222）で雀魂が開いていなければ起動して 2 秒待つ → `mjcap ingest` を実行」するだけの POSIX sh スクリプトです。追加引数はそのまま ingest に渡ります（例: `scripts/maka --plain`）。Chrome の場所とプロファイルは `MJCAP_CHROME` / `MJCAP_CHROME_PROFILE` で変更できます。手動で同じことをする場合の Chrome 起動コマンド:

```sh
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9222 \
  --user-data-dir="$HOME/.local/share/mjcap/chrome-profile"
```

### fetch-proto — 公開 schema の取得

実測した日本版公開配布元に対して、静的リソースのみ HTTP GET します:
`version.json` → resource manifest → `res/proto/liqi.json`。game version と liqi resource version は別々に保持し、固定 liqi は同梱しません。

```sh
./bin/mjcap fetch-proto --cache-dir .cache/mjcap/liqi
./bin/mjcap fetch-proto --sha256 <確認済みの64文字SHA-256>
```

`--sha256` は取得データと cache の両方を制約します。redirect 追従・任意 URL 入力・自動 retry はなく、サイズ上限（version 64 KiB / manifest 32 MiB / liqi 8 MiB）と timeout を持ちます。
cache（既定 `os.UserCacheDir()/mjcap/liqi/`、`--cache-dir` で変更可）は exact bytes と version binding metadata を 0700/0600 + atomic 書き込みで保持し、SHA 不一致・404 等を cache で隠しません。

### ingest — ワンコマンド取り込み

capture → decode → 保存を 1 コマンドにしたものです（上のクイックスタート参照）。
`--liqi-meta` / `--protocol` は `.cache/mjcap/liqi/` と `.cache/mjcap/protocol/` にファイルがちょうど 1 つずつあれば自動選択し、複数あるときは明示指定を要求します（推測で選ばない）。

既定では工程が分かる進行表示（`[ok] 接続` → `[..] スキャン中` → `[rx] 牌譜/MAKA 受信` → `[ok] 復元/保存`）を出します。表示するのは既存ログと同じ message 名・件数・保存パスのみで、payload や個人情報は含みません。従来の構造化ログが必要なら `--plain` を付けてください（進行表示に対応するログ行にのみ、分類用の `cli_event` 属性が付きます。固定の CLI 内部識別子で、payload・URL・個人情報は含みません）。

ingest は既定で HTTP レスポンス body の追加取得をしません（`--http-bodies` で capture と同じ従来動作に戻せます）。牌譜と MAKA は WebSocket 経由で、decode は HTTP body を読まないためです。WebSocket・HTTP メタデータ・受信済みイベントは従来どおりすべて記録され、影響は今後の capture のみです（既存 capture は変更しません）。

自席（self_seat）はスキャン中のログイン応答から判定しますが、無い場合は同じ `data/captures/` 内の過去 capture のログイン応答を自動で再利用します（`--reuse-login=false` で無効化、decode 単体では `--login-from-captures DIR` で明示）。account_id はどの経路でもメモリ上でしか扱わず、保存もログ出力もしません。参照先は各クローンの private な captures ディレクトリだけなので、リポジトリを共有しても他人の環境から自分の ID が参照されることはありません。複数人のログインが混ざった環境では、席テーブルにちょうど 1 人一致したときだけ採用します。

### capture / inspect — 観測と offline 解析

取り込みを段階ごとに実行したい場合や、raw の調査に使います。

```sh
./bin/mjcap capture --log-names --liqi-meta <binding>.meta.json --protocol <envelope>.json
./bin/mjcap inspect  --log-names --liqi-meta <binding>.meta.json --protocol <envelope>.json CAPTURE.jsonl
```

- CDP への送信は `Network.enable` / `Network.getResponseBody` に限定。Navigate / Click / Evaluate 等の自動操作は実装していません
- capture は private JSONL（schema_version=1、seq 単調増加、各行 fsync、既存ファイル上書きなし）へ raw を保存します
- HTTP body 予算は単体 32 MiB / 全体 128 MiB。`--body-url-regexp` で対象 URL を追加できます（独自 GET はしません）。`--http-bodies=false` で body の追加取得自体を止められます（capture の既定は true、ingest の既定は false。設定は capture_context に記録）。data_url 経由の牌譜配信は未実測・未対応のままで、この設定で decode の対応範囲は変わりません
- name ログには実測済み envelope profile が必須です。profile が無い間は `protocol_unverified` として raw のみ保存します（[Phase 1 実測手順](docs/phase1-capture.md)）
- 接続確立を capture に含めたい場合は、capture 起動後にゲームページを再読み込みしてください

### decode — 牌譜 + MAKA の再構築

```sh
./bin/mjcap decode --liqi-meta <binding>.meta.json --protocol <envelope>.json \
  [--game-uuid UUID [--report-capture REPORT.jsonl]] [--games-dir data/games] [--out FILE] CAPTURE.jsonl
```

出力（`--games-dir` 指定時は `data/games/{uuid}.json` に schema_version 付きで atomic 保存）:

- 局ごとの `hand_index` / `kyoku_index` / 局ラベル・親・開始/終了点数・ドラ表示
- 全打牌決断: 打牌前手牌、ツモ、ツモ切り、立直、**`board_before`**（点数〔リーチ供託控除込み〕・河・副露・各家リーチ状態・残り牌数・供託本数）
- MAKA 結合（同じ受信記録または `--report-capture` に対象の評価がある場合）: 候補（牌・`kind`・score）と `score_delta_vs_best`（0=最善、実選択が候補外なら省略）、局別 rating、鳴き機会・カン・和了判断の side evaluations
- capture にログイン通信があれば **`self_seat`**（ユーザーの席番号のみ）を自動判定して保存
- 実測済みの inline `actions` layout のみ decode し、`data_url` 配送・`records` layout は未実測として明示的に失敗。説明できない状態は局の `issues` に記録
- 検証実績: 2026-09-05 の実牌譜で 10 局・407 決断を issues 0 で再構築（全打牌の手牌整合・全和了手牌一致・点数連続性・供託照合・UI 目視一致）

### mcp — LLM への提供（read-only）

```sh
./bin/mjcap mcp --games-dir data/games                          # stdio（既定）
./bin/mjcap mcp --games-dir data/games --listen 127.0.0.1:8930  # HTTP モード
```

3 つの read-only tool を提供します。server はゲーム・Chrome・ネットワークへ一切接続しません。

- `list_games` — `game_uuid` を指定するとその1件を読み込みます。省略時は保存済みゲームの一覧（uuid、対局日時 start_time/end_time、captured_at、局数、raw mode、最終点数、self_seat、MAKA 結合有無）。並び順は対局日時の新しい順（取り込み順ではない）
- `get_round` — 1 局の全決断（盤面・MAKA 候補・rating 込み）
- `find_mistakes` — `score_delta_vs_best >= threshold`（既定 10）の打牌を delta 降順で返す。`seat` は保存済み `self_seat` があれば省略可、無ければ明示エラー（seat 0 への fallback はしない）。実選択が候補外の決断は delta 不明として件数のみ報告

接続クライアントには解釈ガイド（牌表記、score の読み方と未検証の注意、kind 一覧、推奨フロー）が MCP instructions として渡ります。

HTTP モードは既定で loopback にのみバインドし（非 loopback は `--allow-nonlocal-listen` 必須）、初回起動時に生成される秘密トークン（`data/mcp-token`、0600）を URL 先頭セグメントに要求します（不一致は定数時間比較で 404）:

```text
http://127.0.0.1:8930/<token>/mcp
```

web 版 LLM から使う場合は、この loopback URL の前に自分でトンネル（cloudflared 等）を張ります。**公開はユーザーの明示的な操作でのみ起き、トークン URL を知る相手はあなたの牌譜データを読めます。**不要になったらトンネルを止め、`data/mcp-token` を削除すればトークンは再生成されます。

## アーキテクチャ

```text
capture (CDP観測)  → decode (envelope/Wrapper/dynamicpb)
                   → extract (局・決断・盤面再生 + MAKA結合)
                   → store (data/games/{uuid}.json)
                   → mcp (list_games / get_round / find_mistakes)
```

`cmd/mjcap` は配線のみ。`internal/liqi` が静的取得・cache・schema 変換、`internal/capture` が CDP と private JSONL、`internal/decode` が実測済み形式の decode、`internal/extract` が牌譜再構築と MAKA 結合、`internal/store` / `internal/mcp` が保存と提供を担います。`internal/{model,privacy}` は将来用の足場です。
capture JSONL を入力すれば、Chrome やゲームサーバに接続せず decode → extract → store を完全再現できます。

## Private data とプライバシー

- `data/captures/`（**認証情報を含む** raw capture）、`data/games/`、`.cache/`、`data/mcp-token` は Git 対象外で、0700/0600 で保存されます
- 保存・出力にプレイヤー名・account id は含まれません。self_seat 判定も照合はメモリ上のみで、席番号だけを残します
- 実 capture を `testdata/` へコピーしません。fixtures はすべて synthetic です（[testdata/README.md](testdata/README.md)）
- 将来、識別子の正規化保存が必要になった場合は local secret による匿名化をデフォルト ON で `internal/privacy` に実装します

## 開発

Go **1.26.5** と Make を使用します。

```sh
go mod download
make build && make test && make tools && make lint   # lint = gofmt / go vet / staticcheck
(cd review && npm test)   # 合成データで実行。牌素材や端末モデルは不要
go test -tags live ./internal/liqi -run TestLiveStaticSchema -v   # 公開静的取得のみの任意 live test
```

通常テストは Chrome・ゲーム・インターネットへ接続しません。作業規約は [AGENTS.md](AGENTS.md)、改善キューと引き継ぎは [docs/roadmap.md](docs/roadmap.md) を参照してください。

## 未確認事項

実測済みの主要事項（envelope、牌譜形式、MAKA の結合キー・牌/リーチ/鳴き action・score 方向、リーチ供託の点数変動、匿名化対象の列挙）は [docs/protocol-findings.md](docs/protocol-findings.md) に日時・方法つきで記録済みです。未確認のまま残っているのは:

- [ ] 静的取得した liqi と実クライアントがロードする schema の同一性（unknown field なしの decode 成功で機能的整合は確認済み — [記録](docs/protocol-findings.md#phase1-live-capture)）
- [ ] NOTIFY frame（0x01）と notify wrapper offset（3 capture 通算で未観測のため envelope profile の notify は宣言付き null）
- [ ] 半荘評価（UI「全体評価」）の取得元、局評価 rating のグレード表示規則（raw 値の結合は完了 — [記録](docs/protocol-findings.md#phase3-maka-join)）
- [ ] MAKA 結果の再取得動作と有効期限の実挙動（`expire_time=604800` を観測、意味は未確認）
- [ ] `data_url` 配送・`records` layout・`GameAction.type` 値の意味・三麻（`RecordBaBei`）・`seer_index` の意味・score の厳密な単位

実測のない項目の実装・互換性仮定は行いません。

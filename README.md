# CS国際会議 締切収集ダッシュボード

Python 3.12 の仮想環境で実行する。

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m scripts.main --no-llm --dry-run
```

保存する場合は `--dry-run` を外す。`--only issre,tacas` で対象を限定できる。

## LLM による補完

[GitHub Models は2026年7月30日に終了](https://docs.github.com/en/github-models)したため、既定は Gemini。モデル名や認証情報がない場合はルール抽出だけで動作する。

- Gemini は `GEMINI_MODEL` と `GEMINI_API_KEY` を環境変数に設定する。モデルは利用可能な構造化出力対応モデルを指定する。無料枠では入力や出力が Google の製品改善に使われる場合がある。送信対象は公開ページの抜粋と会議名、対象年、実行日、トラック・サイクルの指定。
- 任意の予備接続先を使う場合は `LLM_PROVIDERS=gemini,compatible` とし、`COMPATIBLE_URL`（信頼する HTTPS の Chat Completions エンドポイント全体）、`COMPATIBLE_MODEL`、専用の `COMPATIBLE_API_KEY` を設定する。接続先の料金・データ利用条件は各サービスによる。キーはリポジトリに保存しない。
- `LLM_PROVIDERS` はカンマ区切りで優先順を指定する。空文字または `--no-llm` で無効化する。`LLM_MAX_CALLS` は再試行を含む合計回数（既定20）、`LLM_MAX_INPUT_CHARS` は抜粋の文字数（既定12000）。
- 実行後に `data/status.json` の `llm` で接続先ごとの呼び出し回数、429 を返した接続先、上限で保留したページ数を確認できる。

## GitHub Actions と GitHub Pages

1. [Pages 設定](https://github.com/t-yokoga/cfp/settings/pages) の Build and deployment → Source で **GitHub Actions** を選ぶ。
2. [Actions 設定](https://github.com/t-yokoga/cfp/settings/actions) で GitHub 公式 Actions の実行を許可する。収集ジョブは `GITHUB_TOKEN` の `contents: write` で生成物を main に保存する。ブランチ保護や組織のポリシーで bot の直接 push が許可されているか確認する。
3. [Variables](https://github.com/t-yokoga/cfp/settings/variables/actions) に `GEMINI_MODEL`、[Secrets](https://github.com/t-yokoga/cfp/settings/secrets/actions) に `GEMINI_API_KEY` を登録する。予備接続先を使う場合は上記の URL、モデル名、プロバイダ順を Variables に、専用キーを Secrets に登録する。Actions では `LLM_PROVIDERS` が未設定または空なら Gemini を使用する。停止するときは `none` を指定する。
4. 初回 push 後に [Update conferences](https://github.com/t-yokoga/cfp/actions/workflows/update.yml) で build と deploy の結果を確認する。手動で実行するときは Run workflow で main を選ぶ。

毎日 03:17 JST（前日 18:17 UTC）と、main 上の収集コード・依存定義・ワークフロー・画面・開催回の上書きの変更時に実行する。シリーズの登録・編集は保存のみ行い、定期収集か手動実行で反映する。処理中に入力が変わった場合、古い結果の公開を止め、次の実行で再収集する。テストに失敗した場合はコミットと公開を行わない。

### 公開先

- [カレンダー購読用 ICS](https://t-yokoga.github.io/cfp/data/calendar.ics) のリンク先をカレンダーアプリの URL 購読欄に貼り付ける。更新の反映時間はアプリによって異なる。
- [会議データ](https://t-yokoga.github.io/cfp/data/conferences.json) と [収集状況](https://t-yokoga.github.io/cfp/data/status.json) は初回デプロイ後に確認できる。
- [閲覧画面](https://t-yokoga.github.io/cfp/) では締切の根拠を確認し、分野・会議名で絞り込める。

Pages には `web/` の内容と `data/` 全体を配置する。監視リストと上書きのメモも公開される。リポジトリが公開設定の場合、Git に保存した日程の抜粋やキャッシュも閲覧できる。

## 管理画面

[会議管理](https://t-yokoga.github.io/cfp/admin/) で要確認項目、シリーズ、開催回を閲覧できる。編集する場合は次の手順で接続する。

1. [Fine-grained personal access token を作成](https://github.com/settings/personal-access-tokens/new)し、所有者を t-yokoga、有効期限を例えば90日にする。
2. Repository access で Only select repositories を選び、cfp だけを指定する。Repository permissions の Contents に Read and write を付与する。
3. 管理画面の「設定」で所有者とリポジトリを確認し、トークンを入力してログインする。既定はタブ単位の sessionStorage。「この端末に記憶する」を選ぶと localStorage に保存される。同じ所有者の github.io 配下では保存領域を共有するため、専用トークンを使い、利用後は設定からログアウトする。

開催回では入力した項目をまとめて「保存」する。「空にする」は自動取得値を非表示にし、「上書きを解除」は自動取得値に戻す。保存は main への1コミットになり、再収集とデプロイに数分かかる。確認済みの記録は画面に表示中の公開値に対して行うため、修正後は公開データの更新を確認してから実行する。

「シリーズ → ＋ シリーズを追加」では略称とURLで登録できる。登録時は略称を正式名として使い、分野は `OTHER` に設定する。URLから開催年を読み取れない場合は今年のURLとして登録する。任意のタイミングで反映するには、シリーズ一覧の「収集を手動実行（GitHub Actions）」を開き、ブランチを main にして「Run workflow」を押す。初回収集から公式ページの見出しやメタデータを参照し、正式名・分野・タグを補完する。シリーズ編集で入力した値を優先し、補完は「公式ページから正式名・分野・タグを補完する」で切り替えられる。

公式サイトが未定のシリーズは、登録時にURL欄を空欄にするとCCFDDLで略称と開催年を追跡する。ConfFinderの会議詳細URLが分かっている場合は、そのURLを入力する。既存のシリーズは編集画面の「公式サイトが未定の会議」から設定できる。収集時は、公式サイトを確認するまで会期・開催地を参考情報として表示する。掲載された公式URLが対象年のページだと確認できたら、そのURLを保存し、以降の収集に使う。CCFDDLで同じ略称・同じ年に複数候補がある場合は、ConfFinderの対象ページを指定する。

シリーズの「基本情報」では、カンマ区切りでタグを追加できる。公開後は閲覧画面に表示され、会議名や開催地と同じ検索欄から検索できる。開催回では会場・開催都市・開催国を個別に上書きできる。

- 管理画面の**未確認**は、開催回の公開値を確認して「この開催回を確認済みにする」を押すと、次のデータ更新で消える。締切・採否通知・会期が変わると再び表示される。
- **要確認**は、警告の原因が解消したデータが公開されると消える。バッジを押すと警告の内容を確認できる。タイムゾーンの記載がない締切は AoE として扱う。閲覧画面では「要確認」または「AI」のポップアップから、その開催回のタグを削除できる。タグは画面の再読み込みで戻る。取得元の食い違いや取得失敗では、シリーズの取得先やトラック設定も確認する。

## 国内研究会・シンポジウム

国内版は同じサイトの `/domestic/`、管理画面は `/domestic/admin/`。監視リスト・上書き・公開データは `data/domestic/`、収集キャッシュは `cache/domestic/` に保存する。カレンダー購読先も国内版専用。GitHub Actions の手動実行では `dataset` に `domestic`、`international`、`both` を選べる。どの対象を収集してもサイトには両方の画面を組み立てる。

国内版の一覧は発表申込と原稿提出を基準に「次の締切」を選び、「参加登録を表示」で参加登録を追加できる。締切はJSTで扱い、日付だけの締切は時刻未記載と表示し、カレンダーでは終日予定にする。管理画面で開催年と開催回番号を指定すると、同じシリーズ・年に複数開催回を登録できる。開催回の公式サイトまたは開催案内URLを設定すると、その回の案内から独立して収集する。

ローカルでは次のコマンドで国内版を収集してサイトを組み立てられる。

```sh
.venv/bin/python -m scripts.main --dataset domestic
.venv/bin/python -m scripts.site _site
.venv/bin/python -m http.server 8766 --bind 127.0.0.1 --directory _site
```

ブラウザで `http://127.0.0.1:8766/domestic/` を開く。ローカルの国内向け管理画面は閲覧専用。

国内シリーズの「収集元」では次の方法を選べる。

- **URLパターン・年別URL**で、シリーズの公式案内を収集する。パターンには `{year}` または `{yy}` を使用できる。
- **IEICE研究会プログラム**には、研究会を選んだ一覧ページのURL（`tgid=IEICE-…`）を指定する。掲載された開催回ごとに発表申込・会期・開催地を取り込み、案内へのリンクがあれば詳細も確認する。
- **IPSJカレンダー**では、研究会コード（例 `SE`）または行事名の一部で開催回を選ぶ。空欄ならシリーズの略称で照合する。カレンダーの「論文等応募締切」は、既定では研究会・研究発表会を発表申込、それ以外を原稿提出として扱い、シリーズごとに変更できる。参加締切に具体的な日付がある場合だけ締切として扱う。「当日可」や早期割引の日付を参加締切にはしない。個別案内に原稿締切などがあれば追加する。

一覧で見つかった開催回は自動で追加する。取得に失敗した場合は前回の開催回を保持し、管理画面の「実行エラー」で確認できる。シリーズ登録では収集を起動せず、設定は次回の手動・定期収集で反映する。

IEICEの一覧が収集処理からHTTP 403を返してもブラウザで開ける場合は、ブラウザで公式一覧をHTMLとして保存し、ローカル収集に渡せる。最初の引数にはシリーズに設定した一覧URLそのものを指定する。この方法では保存時点の一覧から会期・会場・発表申込締切を読み取り、個別プログラムへのリンクは保持する。最新情報を取り込むにはHTMLを保存し直す。

```sh
.venv/bin/python -m scripts.main --dataset domestic --only ieice-ss \
  --ieice-snapshot 'https://ken.ieice.org/ken/program/index.php?tgid=IEICE-SS&lang=jpn' /path/to/ieice-ss.html
.venv/bin/python -m scripts.site _site
```

macOSでは `--ieice-browser` を使うと、IEICEの一覧と公開済みの個別プログラムをローカルのWebKitで取得して、そのまま収集できる。Swiftが必要。HTMLを保存する操作は不要で、実行するたびに公式ページを取得する。IEICE側から取得できなかった場合は既存データを保持し、実行エラーに記録する。

```sh
.venv/bin/python -m scripts.main --dataset domestic --only ieice-ss --ieice-browser
.venv/bin/python -m scripts.site _site
```

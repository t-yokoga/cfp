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

毎日 03:17 JST（前日 18:17 UTC）と、main 上の収集コード・依存定義・ワークフロー・画面・監視リスト・上書きの変更時に実行する。処理中に入力が変わった場合、古い結果の公開を止め、次の実行で再収集する。テストに失敗した場合はコミットと公開を行わない。

### 公開先

- [カレンダー購読用 ICS](https://t-yokoga.github.io/cfp/data/calendar.ics) のリンク先をカレンダーアプリの URL 購読欄に貼り付ける。更新の反映時間はアプリによって異なる。
- [会議データ](https://t-yokoga.github.io/cfp/data/conferences.json) と [収集状況](https://t-yokoga.github.io/cfp/data/status.json) は初回デプロイ後に確認できる。
- [閲覧画面](https://t-yokoga.github.io/cfp/) では締切の根拠を確認し、分野・会議名で絞り込める。[管理画面](https://t-yokoga.github.io/cfp/admin/) は Phase 6 で追加する。

Pages には `web/` の内容と `data/` 全体を配置する。監視リストと上書きのメモも公開される。リポジトリが公開設定の場合、Git に保存した日程の抜粋やキャッシュも閲覧できる。

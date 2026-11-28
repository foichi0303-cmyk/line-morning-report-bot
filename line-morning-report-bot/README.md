# 毎朝LINE「株価・コンビニ業界・AIニュース」画像レポート自動配信Bot

平日（月〜金）の朝7:00 JSTに、GitHub Actions上で株価・ニュースを取得し、Gemini APIで選定・要約したダッシュボード画像（PNG）と元記事URLリストをLINE Messaging API（Push Message）で同時配信するBotです。

## フォルダ構成

```text
line-morning-report-bot/
├── .github/
│   └── workflows/
│       └── morning_report.yml   # GitHub Actions 定期実行ワークフロー
├── docs/
│   └── latest.png               # 生成された最新レポート画像（自動コミット）
├── src/
│   ├── __init__.py
│   ├── main.py                  # エントリーポイント（generate / send / all）
│   ├── stock_fetcher.py         # yfinanceによる株価取得（3382.T, ^N225）
│   ├── news_fetcher.py          # Googleニュース / Ledge.ai RSS取得
│   ├── ai_summarizer.py         # Gemini APIによる記事選定・要約
│   ├── renderer.py              # Jinja2 + Playwrightによる画像生成
│   └── line_sender.py           # LINE Messaging API Push送信
├── templates/
│   └── report.html              # スマホ縦長（幅800px）ダッシュボードHTML
├── requirements.txt
├── .env.example
└── README.md
```

## 重要な前提条件

- **リポジトリは Public に設定してください**
  LINE Messaging APIのImageメッセージは、LINEサーバーがHTTPS経由で認証なしに画像URLへアクセスできる必要があります。GitHubのRaw URL（または無料プランのGitHub Pages）を使う場合、Publicリポジトリである必要があります。
  ※機密情報（APIキー・トークン・LINE ID）はすべて GitHub Secrets に保存するため、ソースコード上には一切露出しません。

## GitHub Secrets の設定手順

1. GitHubで新しい **Publicリポジトリ** を作成し、本プロジェクト一式をプッシュします。
2. リポジトリ画面で **Settings** → 左メニュー **Secrets and variables** → **Actions** を開きます。
3. **Secrets** タブの **New repository secret** から、以下3つを登録します。

| Secret名 | 設定する値 | 取得元 |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini APIキー | [Google AI Studio](https://aistudio.google.com/apikey) |
| `LINE_CHANNEL_ACCESS_TOKEN` | チャネルアクセストークン（長期） | [LINE Developers Console](https://developers.line.biz/console/) → Messaging API設定 |
| `LINE_TARGET_ID` | 送信先の User ID (`U...`) または Group ID (`C...`) | 自分宛は Messaging API設定の「あなたのユーザーID」、グループ宛はWebhookログ等から取得 |

> **任意設定（Variables タブ）**
> - `GEMINI_MODEL`: デフォルトは `gemini-2.5-flash`。変更したい場合のみ設定してください。
> - `IMAGE_BASE_URL`: GitHub Pages（`docs/` を公開元にした場合など）を使いたい場合のみ `https://<ユーザー名>.github.io/<リポジトリ名>` を設定します。未設定の場合は自動的にコミットSHA付きGitHub Raw URLを使用します（キャッシュ回避対応済み）。

## 初回テスト実行の手順

1. リポジトリの **Actions** タブを開きます。
2. 左サイドバーから **Morning LINE Report** を選択します。
3. 右上の **Run workflow** ボタン → 緑色の **Run workflow** をクリックします。
4. 1〜2分ほどで完了し、以下を確認してください：
   - リポジトリの `docs/latest.png` が更新されていること
   - LINEに「①まとめ画像」と「②元記事URLリスト」の2つが同時に届いていること

## ローカルで画像生成だけテストする場合

```bash
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium

cp .env.example .env
# .env に GEMINI_API_KEY を設定

python -m src.main generate
# docs/latest.png が生成されます
```

"""毎朝LINEレポート配信Bot メインエントリーポイント

Usage:
  python -m src.main generate   # 情報取得・AI要約・画像(docs/latest.png)とメタデータ生成
  python -m src.main send       # 生成済みメタデータを使ってLINEへPush送信
  python -m src.main all        # generate → send を連続実行（ローカルテスト向け）
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

from src.ai_summarizer import (
    summarize_ai_news,
    summarize_convenience_news,
    summarize_nikkei_top_news,
)
from src.line_sender import build_url_list_text, send_line_report
from src.news_fetcher import (
    fetch_ai_news,
    fetch_convenience_news,
    fetch_nikkei_top_news,
)
from src.renderer import render_report_image
from src.stock_fetcher import fetch_all_stocks

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT_DIR / "templates"
DOCS_DIR = ROOT_DIR / "docs"
IMAGE_OUTPUT_PATH = DOCS_DIR / "latest.png"
META_OUTPUT_PATH = DOCS_DIR / "latest_meta.json"
WEEKDAYS_JA = ["月", "火", "水", "木", "金", "土", "日"]


def resolve_image_url() -> str:
    """LINE Messaging APIに渡す公開画像URLを組み立てる。"""
    base_url = (os.getenv("IMAGE_BASE_URL") or "").strip().rstrip("/")
    timestamp = int(time.time())

    if base_url:
        # GitHub Pages等のカスタムベースURLを使う場合（キャッシュ回避クエリ付与）
        return f"{base_url}/latest.png?t={timestamp}"

    repo = (os.getenv("GITHUB_REPOSITORY") or "").strip()
    if not repo:
        raise RuntimeError(
            "IMAGE_BASE_URL または GITHUB_REPOSITORY が設定されていません。"
            "GitHub Actions外で送信する場合は IMAGE_BASE_URL を指定してください。"
        )

    # コミットSHAがあればCDNキャッシュを完全に回避できるRaw URLを使用
    commit_sha = (os.getenv("IMAGE_COMMIT_SHA") or os.getenv("GITHUB_SHA") or "main").strip()
    return f"https://raw.githubusercontent.com/{repo}/{commit_sha}/docs/latest.png?t={timestamp}"


def run_generate() -> None:
    """ステップ1: 株価・ニュース取得 → AI要約 → 画像＆メタデータ保存"""
    now_jst = datetime.now(JST)
    weekday_ja = WEEKDAYS_JA[now_jst.weekday()]
    date_label = now_jst.strftime(f"%m/%d（{weekday_ja}）")

    logger.info("=== 1. 株価取得 ===")
    stocks = fetch_all_stocks()
    for s in stocks:
        logger.info("株価: %s (%s) [%s 終値] %s %s (%s)", s.name, s.symbol, s.as_of, s.price_formatted, s.change_formatted, s.change_pct_formatted)

    logger.info("=== 2. ニュースRSS取得 ===")
    nikkei_raw = fetch_nikkei_top_news()
    conv_raw = fetch_convenience_news()
    ai_raw = fetch_ai_news()
    logger.info(
        "取得件数: 日経=%d件, コンビニ・小売=%d件, 岡山=%d件",
        len(nikkei_raw),
        len(conv_raw),
        len(ai_raw),
    )

    logger.info("=== 3. Gemini API 選定・要約 ===")
    nikkei_summary = summarize_nikkei_top_news(nikkei_raw)
    conv_summary = summarize_convenience_news(conv_raw)
    ai_summary = summarize_ai_news(ai_raw)
    logger.info(
        "選定件数: 日経=%d件, コンビニ・小売=%d件, 岡山=%d件",
        len(nikkei_summary),
        len(conv_summary),
        len(ai_summary),
    )

    logger.info("=== 4. レポート画像生成 ===")
    render_report_image(
        stocks=stocks,
        nikkei_news=nikkei_summary,
        convenience_news=conv_summary,
        ai_news=ai_summary,
        report_dt=now_jst,
        template_dir=TEMPLATE_DIR,
        output_path=IMAGE_OUTPUT_PATH,
    )
    logger.info("画像を保存しました: %s", IMAGE_OUTPUT_PATH)

    meta = {
        "generated_at": now_jst.isoformat(),
        "date_label": date_label,
        "nikkei_news": [asdict(item) for item in nikkei_summary],
        "convenience_news": [asdict(item) for item in conv_summary],
        "ai_news": [asdict(item) for item in ai_summary],
    }
    META_OUTPUT_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("メタデータを保存しました: %s", META_OUTPUT_PATH)


def run_send() -> None:
    """ステップ2: コミット済み画像URLと元記事URLリストをLINEへ送信"""
    if not META_OUTPUT_PATH.exists():
        raise FileNotFoundError(
            f"{META_OUTPUT_PATH} が見つかりません。先に 'python -m src.main generate' を実行してください。"
        )

    meta = json.loads(META_OUTPUT_PATH.read_text(encoding="utf-8"))
    image_url = resolve_image_url()
    url_list_text = build_url_list_text(
        date_label=meta["date_label"],
        convenience_news=meta.get("convenience_news", []),
        ai_news=meta.get("ai_news", []),
        nikkei_news=meta.get("nikkei_news", []),
    )

    logger.info("=== 5. LINE Messaging API 送信 ===")
    send_line_report(image_url=image_url, url_list_text=url_list_text)


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="毎朝LINEニュース＆株価レポートBot")
    parser.add_argument(
        "step",
        nargs="?",
        choices=["generate", "send", "all"],
        default="all",
        help="実行ステップ（generate / send / all）",
    )
    args = parser.parse_args()

    if args.step in ("generate", "all"):
        run_generate()
    if args.step in ("send", "all"):
        run_send()


if __name__ == "__main__":
    main()

"""HTML生成およびPlaywrightによるPNG画像化モジュール"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

from src.ai_summarizer import SummarizedNews
from src.stock_fetcher import StockQuote

WEEKDAYS_JA = ["月", "火", "水", "木", "金", "土", "日"]


def render_report_image(
    stocks: List[StockQuote],
    convenience_news: List[SummarizedNews],
    ai_news: List[SummarizedNews],
    report_dt: datetime,
    template_dir: Path,
    output_path: Path,
    nikkei_news: List[SummarizedNews] | None = None,
) -> Path:
    """Jinja2でHTMLを生成し、Playwright(Chromium)でPNGスクリーンショットを保存する。"""
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("report.html")

    weekday_ja = WEEKDAYS_JA[report_dt.weekday()]
    html_content = template.render(
        date_str=report_dt.strftime(f"%Y年%m月%d日（{weekday_ja}）"),
        time_str=report_dt.strftime("%H:%M JST"),
        stocks=stocks,
        nikkei_news=nikkei_news or [],
        convenience_news=convenience_news,
        ai_news=ai_news,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={"width": 800, "height": 1200},
                device_scale_factor=2,
            )
            page.set_content(html_content, wait_until="networkidle")
            # フォントの読み込み完了を待機
            page.evaluate("() => document.fonts.ready")

            container = page.locator("#report-container")
            container.screenshot(path=str(output_path), type="png")
        finally:
            browser.close()

    return output_path

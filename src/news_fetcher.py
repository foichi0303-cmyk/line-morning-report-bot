"""ニュースRSS取得モジュール（Googleニュース：日経トップ / 小売業界 / 岡山県）"""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List
from urllib.parse import quote_plus

import feedparser
import requests

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

NIKKEI_TOP_QUERY = (
    "site:nikkei.com "
    "-逮捕 -強盗 -事件 -事故 -スポーツ -プロ野球 -サッカー -エンタメ -芸能"
)
CONVENIENCE_QUERY = (
    "(コンビニ OR セブンイレブン OR セブン OR ローソン OR ファミリーマート OR ファミマ "
    "OR スーパー OR ドラッグストア OR 小売業) "
    "(経営 OR 業績 OR 出店 OR 店舗 OR 値上げ OR 人手不足 OR DX OR 物流 OR 決算) "
    "-逮捕 -強盗 -事件 -事故"
)
OKAYAMA_QUERY = (
    "(岡山県 OR 岡山市 OR 倉敷市) "
    "(経済 OR 商業 OR 開業 OR 企業 OR 開発 OR 自治体) "
    "-逮捕 -強盗 -事件 -事故"
)


@dataclass
class NewsArticle:
    title: str
    url: str
    source: str
    published_at: datetime | None
    summary_snippet: str = ""

    @property
    def published_jst_str(self) -> str:
        if not self.published_at:
            return ""
        return self.published_at.astimezone(JST).strftime("%m/%d %H:%M")


def _build_google_news_rss_url(query: str) -> str:
    encoded = quote_plus(query)
    return f"https://news.google.com/rss/search?q={encoded}&hl=ja&gl=JP&ceid=JP:ja"


def _parse_published(entry: dict) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    timestamp = calendar.timegm(parsed)
    return datetime.fromtimestamp(timestamp, tz=timezone.utc)


def _extract_source(entry: dict, fallback_source: str) -> tuple[str, str]:
    """Googleニュースの 'タイトル - 媒体名' 形式からタイトルと媒体名を分離する。"""
    raw_title = (entry.get("title") or "").strip()
    source_obj = entry.get("source")
    source_name = ""
    if isinstance(source_obj, dict):
        source_name = (source_obj.get("title") or "").strip()

    if source_name and raw_title.endswith(f" - {source_name}"):
        clean_title = raw_title[: -(len(source_name) + 3)].strip()
        return clean_title, source_name

    if " - " in raw_title and not source_name:
        parts = raw_title.rsplit(" - ", 1)
        return parts[0].strip(), parts[1].strip()

    return raw_title, source_name or fallback_source


def _fetch_rss(url: str, fallback_source: str, timeout: int = 15) -> List[NewsArticle]:
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
    except Exception as exc:
        logger.warning("RSS取得失敗 (%s): %s", url, exc)
        return []

    articles: List[NewsArticle] = []
    for entry in feed.entries:
        link = (entry.get("link") or "").strip()
        if not link:
            continue
        title, source = _extract_source(entry, fallback_source)
        if not title:
            continue
        published_at = _parse_published(entry)
        snippet = (entry.get("summary") or "").strip()
        articles.append(
            NewsArticle(
                title=title,
                url=link,
                source=source,
                published_at=published_at,
                summary_snippet=snippet[:300],
            )
        )
    return articles


def _filter_recent_and_dedupe(
    articles: List[NewsArticle],
    hours: int = 48,
    min_count: int = 5,
    max_count: int = 25,
) -> List[NewsArticle]:
    """直近N時間以内の記事を優先し、タイトル重複を除いて最新順で返す。"""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)

    seen_titles: set[str] = set()
    unique: List[NewsArticle] = []
    for art in articles:
        key = art.title.lower()
        if key in seen_titles:
            continue
        seen_titles.add(key)
        unique.append(art)

    # 公開日時降順ソート（日時不明は後ろ）
    unique.sort(
        key=lambda a: a.published_at or datetime(1970, 1, 1, tzinfo=timezone.utc),
        reverse=True,
    )

    recent = [a for a in unique if a.published_at and a.published_at >= cutoff]
    if len(recent) >= min_count:
        return recent[:max_count]

    # 直近48時間以内の記事が少ない場合はフォールバックとして新しい順で補完
    logger.info(
        "直近%d時間以内の記事が%d件のため、期間外も含めて補完します。",
        hours,
        len(recent),
    )
    return unique[:max_count]


def fetch_nikkei_top_news() -> List[NewsArticle]:
    """日本経済新聞の主要ニュース候補を取得する。"""
    url = _build_google_news_rss_url(f"{NIKKEI_TOP_QUERY} when:2d")
    articles = _fetch_rss(url, fallback_source="日本経済新聞")
    if len(articles) < 5:
        # when:2d で少なければ期間指定なしで再取得
        fallback_url = _build_google_news_rss_url(NIKKEI_TOP_QUERY)
        articles.extend(_fetch_rss(fallback_url, fallback_source="日本経済新聞"))
    return _filter_recent_and_dedupe(articles, hours=48, min_count=3, max_count=20)


def fetch_convenience_news() -> List[NewsArticle]:
    """コンビニ・小売業界ニュース候補を取得する。"""
    url = _build_google_news_rss_url(f"{CONVENIENCE_QUERY} when:2d")
    articles = _fetch_rss(url, fallback_source="Googleニュース")
    if len(articles) < 5:
        # when:2d で少なければ期間指定なしで再取得
        fallback_url = _build_google_news_rss_url(CONVENIENCE_QUERY)
        articles.extend(_fetch_rss(fallback_url, fallback_source="Googleニュース"))
    return _filter_recent_and_dedupe(articles, hours=48, min_count=3, max_count=25)


def fetch_ai_news() -> List[NewsArticle]:
    """岡山県の経済・商業・自治体ニュース候補を取得する（互換性のため関数名維持）。"""
    google_url = _build_google_news_rss_url(f"{OKAYAMA_QUERY} when:2d")
    articles = _fetch_rss(google_url, fallback_source="Googleニュース")
    if len(articles) < 5:
        # when:2d で少なければ期間指定なしで再取得
        fallback_url = _build_google_news_rss_url(OKAYAMA_QUERY)
        articles.extend(_fetch_rss(fallback_url, fallback_source="Googleニュース"))
    return _filter_recent_and_dedupe(articles, hours=48, min_count=3, max_count=20)

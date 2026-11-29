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
OKAYAMA_LOCAL_MEDIA_QUERY = (
    "(岡山県 OR 岡山市 OR 倉敷市 OR 津山市 OR 玉野市 OR 総社市 OR 瀬戸内) "
    "(RSK OR 山陽放送 OR OHK OR 岡山放送 OR KSB OR 瀬戸内海放送 OR NHK岡山 OR 山陽新聞) "
    "-逮捕 -強盗 -事件 -事故 -スポーツ -プロ野球 -サッカー -五輪 -W杯 -Ｗ杯 -芸能 -エンタメ"
)
OKAYAMA_TITLE_QUERY = (
    "(intitle:岡山 OR intitle:岡山市 OR intitle:倉敷 OR intitle:倉敷市 OR intitle:津山 OR intitle:玉野 OR intitle:総社 OR intitle:瀬戸内) "
    "(商業 OR 開業 OR オープン OR イベント OR 交通 OR 天気 OR 自治体 OR 企業 OR 経済 OR 開発 OR 観光) "
    "-逮捕 -強盗 -事件 -事故 -スポーツ -プロ野球 -サッカー -五輪 -W杯 -Ｗ杯 -芸能 -エンタメ"
)
OKAYAMA_TITLE_KEYWORDS = (
    "岡山",
    "倉敷",
    "津山",
    "玉野",
    "笠岡",
    "井原",
    "総社",
    "高梁",
    "新見",
    "備前",
    "瀬戸内",
    "赤磐",
    "真庭",
    "美作",
    "浅口",
    "児島",
    "水島",
    "玉島",
    "瀬戸大橋",
    "後楽園",
    "晴れの国",
    "吉備",
)
OKAYAMA_LOCAL_SOURCES = (
    "rsk",
    "山陽放送",
    "ohk",
    "岡山放送",
    "ksb",
    "瀬戸内海放送",
    "nhk",
    "山陽新聞",
    "岡山経済新聞",
    "テレビせとうち",
    "tsc",
)
OKAYAMA_EXCLUDE_KEYWORDS = (
    "逮捕",
    "強盗",
    "殺人",
    "容疑者",
    "ひき逃げ",
    "W杯",
    "Ｗ杯",
    "ワールドカップ",
    "プロ野球",
    "大リーグ",
    "MLB",
    "Jリーグ",
    "Ｊリーグ",
    "大相撲",
    "五輪",
    "オリンピック",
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


def _is_okayama_local_source(source: str) -> bool:
    src_lower = source.lower()
    return any(keyword in src_lower for keyword in OKAYAMA_LOCAL_SOURCES)


def _has_okayama_title_keyword(title: str) -> bool:
    return any(keyword in title for keyword in OKAYAMA_TITLE_KEYWORDS)


def _has_okayama_excluded_keyword(title: str) -> bool:
    return any(keyword in title for keyword in OKAYAMA_EXCLUDE_KEYWORDS)


def fetch_ai_news() -> List[NewsArticle]:
    """岡山県の地元密着ニュース候補を取得する（RSK/OHK/KSB/NHK岡山等優先、互換性のため関数名維持）。"""
    articles: List[NewsArticle] = []

    # 1. 岡山ローカル媒体（RSK・OHK・KSB・NHK岡山・山陽新聞等）を優先取得
    local_media_url = _build_google_news_rss_url(f"{OKAYAMA_LOCAL_MEDIA_QUERY} when:2d")
    local_media_articles = _fetch_rss(local_media_url, fallback_source="Googleニュース")
    if len(local_media_articles) < 5:
        fallback_media_url = _build_google_news_rss_url(OKAYAMA_LOCAL_MEDIA_QUERY)
        local_media_articles.extend(_fetch_rss(fallback_media_url, fallback_source="Googleニュース"))
    articles.extend(local_media_articles)

    # 2. タイトルに岡山・倉敷等の地名を含む地域密着記事を取得
    title_url = _build_google_news_rss_url(f"{OKAYAMA_TITLE_QUERY} when:2d")
    title_articles = _fetch_rss(title_url, fallback_source="Googleニュース")
    if len(title_articles) < 5:
        fallback_title_url = _build_google_news_rss_url(OKAYAMA_TITLE_QUERY)
        title_articles.extend(_fetch_rss(fallback_title_url, fallback_source="Googleニュース"))
    articles.extend(title_articles)

    # 事件・スポーツ等のノイズ記事を除外
    filtered = [a for a in articles if not _has_okayama_excluded_keyword(a.title)]
    deduped = _filter_recent_and_dedupe(filtered, hours=48, min_count=3, max_count=30)

    # 地方紙・ローカル局の全国ニュース転載を弾くため、タイトルに岡山関連語を含む記事を最優先
    strict_local = [
        a for a in deduped if _has_okayama_title_keyword(a.title) and _is_okayama_local_source(a.source)
    ]
    title_local = [
        a for a in deduped if _has_okayama_title_keyword(a.title) and not _is_okayama_local_source(a.source)
    ]
    prioritized = strict_local + title_local
    if prioritized:
        return prioritized[:20]

    return deduped[:20]

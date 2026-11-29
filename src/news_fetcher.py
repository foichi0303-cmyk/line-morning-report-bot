"""ニュースRSS取得モジュール（Googleニュース：日経トップ / 小売業界 / 岡山県）"""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, List
from urllib.parse import quote_plus

import feedparser
import requests

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
FALLBACK_LOOKBACK_HOURS = 72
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


def _get_target_lookback_hours(now_jst: datetime | None = None) -> int:
    """実行曜日（JST）に応じて対象期間（時間）を切り替える。

    - 月曜日（weekday == 0）: 週末（金〜日）分を含めるため過去72時間以内
    - 火曜〜金曜（およびその他）: 過去24時間以内
    """
    current = now_jst or datetime.now(JST)
    if current.weekday() == 0:
        return 72
    return 24


def _hours_to_google_when(hours: int) -> str:
    days = max(1, (hours + 23) // 24)
    return f"when:{days}d"


def _dedupe_and_sort(articles: List[NewsArticle]) -> List[NewsArticle]:
    """タイトル重複を除き、公開日時降順で返す。"""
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
    return unique


def _filter_within_hours(articles: List[NewsArticle], hours: int) -> List[NewsArticle]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    return [a for a in articles if a.published_at and a.published_at >= cutoff]


def _fetch_queries_for_period(
    queries: List[str],
    fallback_source: str,
    when_clause: str | None,
) -> List[NewsArticle]:
    collected: List[NewsArticle] = []
    for query in queries:
        full_query = f"{query} {when_clause}" if when_clause else query
        url = _build_google_news_rss_url(full_query)
        collected.extend(_fetch_rss(url, fallback_source=fallback_source))
    return collected


def _fetch_with_weekday_window(
    queries: List[str],
    fallback_source: str,
    max_count: int,
    label: str,
    post_filter: Callable[[List[NewsArticle]], List[NewsArticle]] | None = None,
) -> List[NewsArticle]:
    """曜日別期間（月曜72h / 火〜金24h）で取得し、0件時は自動で72hに広げて再検索する。"""
    target_hours = _get_target_lookback_hours()
    logger.info("%s: 対象期間を過去%d時間以内に設定して取得します。", label, target_hours)

    def _apply(raw_articles: List[NewsArticle], hours: int | None) -> List[NewsArticle]:
        deduped = _dedupe_and_sort(raw_articles)
        scoped = _filter_within_hours(deduped, hours) if hours is not None else deduped
        return post_filter(scoped) if post_filter else scoped

    # 1. 曜日ごとの標準期間（月曜72h / 火〜金24h）で取得
    initial_raw = _fetch_queries_for_period(
        queries=queries,
        fallback_source=fallback_source,
        when_clause=_hours_to_google_when(target_hours),
    )
    results = _apply(initial_raw, hours=target_hours)
    if results:
        return results[:max_count]

    # 2. 安全策（フォールバック）: 0件だった場合は過去72時間以内に広げて再検索
    if target_hours < FALLBACK_LOOKBACK_HOURS:
        logger.info(
            "%s: 過去%d時間以内の該当記事が0件のため、過去%d時間以内に広げて再検索します。",
            label,
            target_hours,
            FALLBACK_LOOKBACK_HOURS,
        )
        widened_raw = _fetch_queries_for_period(
            queries=queries,
            fallback_source=fallback_source,
            when_clause=_hours_to_google_when(FALLBACK_LOOKBACK_HOURS),
        )
        results = _apply(widened_raw, hours=FALLBACK_LOOKBACK_HOURS)
        if results:
            return results[:max_count]

    # 3. 最終フォールバック: 72時間以内でも0件の場合は期間指定なしで再検索
    logger.info(
        "%s: 過去%d時間以内でも該当記事が0件のため、期間指定なしで補完検索します。",
        label,
        FALLBACK_LOOKBACK_HOURS,
    )
    unbounded_raw = _fetch_queries_for_period(
        queries=queries,
        fallback_source=fallback_source,
        when_clause=None,
    )
    within_72h = _apply(unbounded_raw, hours=FALLBACK_LOOKBACK_HOURS)
    if within_72h:
        return within_72h[:max_count]

    return _apply(unbounded_raw, hours=None)[:max_count]


def fetch_nikkei_top_news() -> List[NewsArticle]:
    """日本経済新聞の主要ニュース候補を取得する。"""
    return _fetch_with_weekday_window(
        queries=[NIKKEI_TOP_QUERY],
        fallback_source="日本経済新聞",
        max_count=20,
        label="日経トップ",
    )


def fetch_convenience_news() -> List[NewsArticle]:
    """コンビニ・小売業界ニュース候補を取得する。"""
    return _fetch_with_weekday_window(
        queries=[CONVENIENCE_QUERY],
        fallback_source="Googleニュース",
        max_count=25,
        label="コンビニ・小売",
    )


def _is_okayama_local_source(source: str) -> bool:
    src_lower = source.lower()
    return any(keyword in src_lower for keyword in OKAYAMA_LOCAL_SOURCES)


def _has_okayama_title_keyword(title: str) -> bool:
    return any(keyword in title for keyword in OKAYAMA_TITLE_KEYWORDS)


def _has_okayama_excluded_keyword(title: str) -> bool:
    return any(keyword in title for keyword in OKAYAMA_EXCLUDE_KEYWORDS)


def _filter_okayama_articles(articles: List[NewsArticle]) -> List[NewsArticle]:
    """事件・スポーツ等を除外し、タイトルに岡山関連語を含むローカル記事を優先する。"""
    cleaned = [a for a in articles if not _has_okayama_excluded_keyword(a.title)]
    strict_local = [
        a for a in cleaned if _has_okayama_title_keyword(a.title) and _is_okayama_local_source(a.source)
    ]
    title_local = [
        a for a in cleaned if _has_okayama_title_keyword(a.title) and not _is_okayama_local_source(a.source)
    ]
    return strict_local + title_local


def fetch_ai_news() -> List[NewsArticle]:
    """岡山県の地元密着ニュース候補を取得する（RSK/OHK/KSB/NHK岡山等優先、互換性のため関数名維持）。"""
    return _fetch_with_weekday_window(
        queries=[OKAYAMA_LOCAL_MEDIA_QUERY, OKAYAMA_TITLE_QUERY],
        fallback_source="Googleニュース",
        max_count=20,
        label="岡山ローカル",
        post_filter=_filter_okayama_articles,
    )

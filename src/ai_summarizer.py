"""Gemini APIによるニュース選定・要約モジュール（google-genai使用）"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import List

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.news_fetcher import NewsArticle

logger = logging.getLogger(__name__)


class SelectedItem(BaseModel):
    index: int = Field(description="候補リストの番号（0始まりの整数）")
    headline: str = Field(description="25文字以内の簡潔な日本語見出し")
    summary: str = Field(description="50文字以内の要点を押さえた日本語要約")


class SelectionResponse(BaseModel):
    items: List[SelectedItem]


@dataclass
class SummarizedNews:
    headline: str
    summary: str
    url: str
    source: str
    published_str: str


def _truncate(text: str, limit: int) -> str:
    text = text.strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _fallback_selection(articles: List[NewsArticle], count: int) -> List[SummarizedNews]:
    """APIエラー時などのフォールバック（最新順で先頭count件を採用）"""
    results: List[SummarizedNews] = []
    for art in articles[:count]:
        results.append(
            SummarizedNews(
                headline=_truncate(art.title, 25),
                summary=_truncate(art.title, 50),
                url=art.url,
                source=art.source,
                published_str=art.published_jst_str,
            )
        )
    return results


def select_and_summarize(
    articles: List[NewsArticle],
    count: int,
    category_instruction: str,
    extra_constraints: str = "",
) -> List[SummarizedNews]:
    """候補記事からGemini APIで重要記事を選定し、見出しと要約を作成する。"""
    if not articles:
        return []

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("環境変数 GEMINI_API_KEY が設定されていません。")

    model_name = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    client = genai.Client(api_key=api_key)

    candidates_text = "\n".join(
        f"[{i}] タイトル: {art.title} | 媒体: {art.source} | 日時: {art.published_jst_str}"
        for i, art in enumerate(articles)
    )

    extra_block = f"\n{extra_constraints}" if extra_constraints else ""

    prompt = f"""あなたはビジネスパーソン向けの朝刊ニュース編集長です。
以下の候補記事リストから、{category_instruction}
必ず **{count}件** 選定してください（候補が{count}件未満の場合は全件）。

【制約条件】
- 単発の新商品・スイーツPR、キャンペーン告知、事件・事故報道は原則除外すること。
- 重複するトピック（同じ出来事を報じた別媒体の記事）は1件に絞り、多様なトピックを選ぶこと。{extra_block}
- 各記事について以下を作成すること：
  - `index`: 候補リストの番号（整数）
  - `headline`: **25文字以内**の簡潔で分かりやすい日本語見出し
  - `summary`: **50文字以内**のビジネス的ポイントを端的に伝える日本語要約（体言止めまたはです・ます調で統一）

【候補記事リスト】
{candidates_text}
"""

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=SelectionResponse,
                temperature=0.2,
            ),
        )
        parsed = SelectionResponse.model_validate_json(response.text)

        selected: List[SummarizedNews] = []
        used_indices: set[int] = set()
        for item in parsed.items:
            if item.index in used_indices:
                continue
            if not (0 <= item.index < len(articles)):
                continue
            used_indices.add(item.index)
            art = articles[item.index]
            selected.append(
                SummarizedNews(
                    headline=_truncate(item.headline, 25),
                    summary=_truncate(item.summary, 50),
                    url=art.url,
                    source=art.source,
                    published_str=art.published_jst_str,
                )
            )
            if len(selected) >= count:
                break

        if not selected:
            logger.warning("Geminiの選定結果が空だったためフォールバックを使用します。")
            return _fallback_selection(articles, count)

        return selected
    except Exception as exc:
        logger.exception("Gemini APIでの要約に失敗しました（フォールバック実行）: %s", exc)
        return _fallback_selection(articles, count)


def summarize_nikkei_top_news(articles: List[NewsArticle]) -> List[SummarizedNews]:
    return select_and_summarize(
        articles=articles,
        count=1,
        category_instruction=(
            "コンビニ業界に限定せず、日本経済・企業・政策・国際情勢などの幅広い分野から、"
            "「今日の一面級・最も重要度が高いトップトピック」となる記事を"
        ),
    )


def summarize_convenience_news(articles: List[NewsArticle]) -> List[SummarizedNews]:
    return select_and_summarize(
        articles=articles,
        count=3,
        category_instruction=(
            "コンビニ・スーパー・ドラッグストアなど小売業界の実務や経営に影響が大きい記事"
            "（業績・決算、出店・店舗施策、値上げ・価格戦略、人手不足対策、DX、物流、親会社動向など）を"
        ),
    )


def summarize_ai_news(articles: List[NewsArticle]) -> List[SummarizedNews]:
    return select_and_summarize(
        articles=articles,
        count=1,
        category_instruction=(
            "岡山県内（岡山市・倉敷市など）の具体的な地域ニュース"
            "（商業施設、イベント、交通、天気、自治体、地元企業など）において、"
            "地元住民やビジネスパーソンにとって注目度や実用性が高いローカル記事を"
        ),
        extra_constraints=(
            "- 【厳守】岡山県内の具体的な地域ニュース（商業施設、イベント、交通、天気、自治体、地元企業など）のみを採用し、"
            "東京のニュースや全国ニュースの転載は完全に除外すること。"
        ),
    )

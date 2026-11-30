"""Gemini APIによるニュース選定・要約モジュール（google-genai使用）"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from src.news_fetcher import NewsArticle

logger = logging.getLogger(__name__)
JST = timezone(timedelta(hours=9))


class SelectedItem(BaseModel):
    index: int = Field(description="候補リストの番号（0始まりの整数）。補完トピックの場合は -1")
    headline: str = Field(description="25文字以内の簡潔な日本語見出し")
    summary: str = Field(description="要点を押さえた簡潔な日本語要約")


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


def _fallback_selection(
    articles: List[NewsArticle],
    count: int,
    summary_limit: int = 50,
    allow_supplement: bool = False,
) -> List[SummarizedNews]:
    """APIエラー時などのフォールバック（最新順で先頭count件を採用）"""
    results: List[SummarizedNews] = []
    for art in articles[:count]:
        results.append(
            SummarizedNews(
                headline=_truncate(art.title, 25),
                summary=_truncate(art.title, summary_limit),
                url=art.url,
                source=art.source,
                published_str=art.published_jst_str,
            )
        )

    if allow_supplement and len(results) < count:
        month = datetime.now(JST).month
        default_trends = [
            (
                "店舗オペレーション省力化とDX動向",
                "セルフレジや発注自動化、電子棚札の導入など店舗作業の省力化に向けたDX投資が各社で継続しています。",
            ),
            (
                "人手不足と最低賃金改定への対応",
                "人件費上昇や採用難を背景に、シフト最適化や深夜営業体制の見直しなど労務面の効率化が進んでいます。",
            ),
            (
                f"{month}月の季節商戦と商品戦略の動向",
                f"{month}月の季節需要や客単価維持に向けて、PB商品の強化や高付加価値カテゴリーの展開が重視されています。",
            ),
        ]
        for headline, summary in default_trends:
            if len(results) >= count:
                break
            results.append(
                SummarizedNews(
                    headline=_truncate(headline, 25),
                    summary=_truncate(summary, summary_limit),
                    url="",
                    source="業界動向・トレンド",
                    published_str="",
                )
            )

    return results


def select_and_summarize(
    articles: List[NewsArticle],
    count: int,
    category_instruction: str,
    extra_constraints: str = "",
    summary_limit: int = 50,
    summary_style_instruction: str | None = None,
    allow_supplement: bool = False,
) -> List[SummarizedNews]:
    """候補記事からGemini APIで重要記事を選定し、見出しと要約を作成する。"""
    if not articles and not allow_supplement:
        return []

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("環境変数 GEMINI_API_KEY が設定されていません。")

    model_name = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    client = genai.Client(api_key=api_key)

    if articles:
        candidates_text = "\n".join(
            f"[{i}] タイトル: {art.title} | 媒体: {art.source} | 日時: {art.published_jst_str}"
            for i, art in enumerate(articles)
        )
    else:
        candidates_text = "（候補記事なし）"

    extra_block = f"\n{extra_constraints}" if extra_constraints else ""
    summary_rule = (
        summary_style_instruction
        or f"**{summary_limit}文字以内**のビジネス的ポイントを端的に伝える日本語要約（体言止めまたはです・ます調で統一）"
    )
    count_rule = (
        f"必ず **{count}件** 出力してください（候補が{count}件未満でも補完して必ず{count}件にする）。"
        if allow_supplement
        else f"必ず **{count}件** 選定してください（候補が{count}件未満の場合は全件）。"
    )

    prompt = f"""あなたはビジネスパーソン向けの朝刊ニュース編集長です。
以下の候補記事リストから、{category_instruction}
{count_rule}

【制約条件】
- 単発のスイーツPR、キャンペーン告知、事件・事故報道は原則除外すること。
- 重複するトピック（同じ出来事を報じた別媒体の記事）は1件に絞り、多様なトピックを選ぶこと。{extra_block}
- 各記事について以下を作成すること：
  - `index`: 候補リストの番号（整数。候補外から補完したトピックの場合は -1）
  - `headline`: **25文字以内**の簡潔で分かりやすい日本語見出し
  - `summary`: {summary_rule}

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
            if 0 <= item.index < len(articles):
                if item.index in used_indices:
                    continue
                used_indices.add(item.index)
                art = articles[item.index]
                selected.append(
                    SummarizedNews(
                        headline=_truncate(item.headline, 25),
                        summary=_truncate(item.summary, summary_limit),
                        url=art.url,
                        source=art.source,
                        published_str=art.published_jst_str,
                    )
                )
            elif allow_supplement and item.index == -1:
                selected.append(
                    SummarizedNews(
                        headline=_truncate(item.headline, 25),
                        summary=_truncate(item.summary, summary_limit),
                        url="",
                        source="業界動向・トレンド",
                        published_str="",
                    )
                )
            else:
                continue

            if len(selected) >= count:
                break

        if not selected:
            logger.warning("Geminiの選定結果が空だったためフォールバックを使用します。")
            return _fallback_selection(
                articles,
                count,
                summary_limit=summary_limit,
                allow_supplement=allow_supplement,
            )

        if allow_supplement and len(selected) < count:
            fallback_items = _fallback_selection(
                [a for i, a in enumerate(articles) if i not in used_indices],
                count - len(selected),
                summary_limit=summary_limit,
                allow_supplement=True,
            )
            selected.extend(fallback_items[: count - len(selected)])

        return selected
    except Exception as exc:
        logger.exception("Gemini APIでの要約に失敗しました（フォールバック実行）: %s", exc)
        return _fallback_selection(
            articles,
            count,
            summary_limit=summary_limit,
            allow_supplement=allow_supplement,
        )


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
    today_str = datetime.now(JST).strftime("%Y年%m月%d日")
    return select_and_summarize(
        articles=articles,
        count=3,
        summary_limit=80,
        allow_supplement=True,
        category_instruction=(
            "【コンビニ業界に関する直近のニュース・動向】として、"
            "「店舗オペレーション」「労務・最賃」「DX」「新商品・戦略動向」の観点から"
            "重要度の高いニュース・業界動向を3つ"
        ),
        summary_style_instruction=(
            "**2行程度（60〜80文字以内）**の簡潔なまとめとして、直近のニュースや業界動向の要点のみを伝えること"
            "（です・ます調または体言止めで統一）"
        ),
        extra_constraints=(
            "- 【出力ルール】現場向けの具体的なアクション提案や指示出しは一切不要。"
            "あくまで「直近のニュースや業界動向の要点」を、見出し＋2行程度の簡潔なまとめとして3つ出力すること。\n"
            f"- 【記事不足時の補完】取得したRSS記事だけで上記カテゴリ（店舗オペレーション、労務・最賃、DX、新商品・戦略動向）が3つ揃わない場合は、"
            f"直近のコンビニ業界トレンドや当日（{today_str}）の時期・季節商戦に関わる動向で補完し（補完分の `index` は `-1` とする）、"
            "「該当がありません」とせず必ず3つ出力すること。"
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

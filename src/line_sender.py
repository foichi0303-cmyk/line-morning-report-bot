"""LINE Messaging API 送信モジュール（Push Message / Flex Message対応）"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)

LINE_PUSH_API_URL = "https://api.line.me/v2/bot/message/push"


def _is_valid_uri(url: str) -> bool:
    return bool(url) and url.startswith(("https://", "http://")) and len(url) <= 1000


def _build_article_block(
    item: Dict[str, str],
    prefix: str,
    button_color: str,
) -> Dict[str, Any]:
    headline = (item.get("headline") or "記事タイトル").strip()
    source = (item.get("source") or "").strip()
    published = (item.get("published_str") or "").strip()
    url = (item.get("url") or "").strip()

    contents: List[Dict[str, Any]] = [
        {
            "type": "text",
            "text": f"{prefix}{headline}",
            "size": "sm",
            "weight": "bold",
            "color": "#0f172a",
            "wrap": True,
        }
    ]

    meta_parts = [part for part in (source, published) if part]
    if meta_parts:
        contents.append(
            {
                "type": "text",
                "text": " ・ ".join(meta_parts),
                "size": "xs",
                "color": "#64748b",
                "wrap": True,
                "margin": "xs",
            }
        )

    if _is_valid_uri(url):
        contents.append(
            {
                "type": "button",
                "style": "primary",
                "color": button_color,
                "height": "sm",
                "margin": "sm",
                "action": {
                    "type": "uri",
                    "label": "記事を読む",
                    "uri": url,
                },
            }
        )

    return {
        "type": "box",
        "layout": "vertical",
        "backgroundColor": "#f8fafc",
        "cornerRadius": "md",
        "paddingAll": "12px",
        "margin": "sm",
        "contents": contents,
    }


def build_article_links_flex(
    date_label: str,
    convenience_news: List[Dict[str, str]],
    ai_news: List[Dict[str, str]],
    nikkei_news: List[Dict[str, str]] | None = None,
) -> Dict[str, Any]:
    """元記事リンク用のFlex Message（カード型）を作成する。"""
    body_contents: List[Dict[str, Any]] = [
        {
            "type": "text",
            "text": "日経トップニュース",
            "size": "sm",
            "weight": "bold",
            "color": "#92400e",
            "wrap": True,
        }
    ]

    if nikkei_news:
        for item in nikkei_news:
            body_contents.append(
                _build_article_block(
                    item=item,
                    prefix="★ ",
                    button_color="#1e3a8a",
                )
            )
    else:
        body_contents.append(
            {
                "type": "text",
                "text": "該当記事なし",
                "size": "sm",
                "color": "#64748b",
                "margin": "sm",
            }
        )

    body_contents.append(
        {
            "type": "separator",
            "margin": "lg",
            "color": "#e2e8f0",
        }
    )

    body_contents.append(
        {
            "type": "text",
            "text": "コンビニ・小売業界ニュース",
            "size": "sm",
            "weight": "bold",
            "color": "#15803d",
            "margin": "lg",
            "wrap": True,
        }
    )

    if convenience_news:
        for i, item in enumerate(convenience_news, start=1):
            body_contents.append(
                _build_article_block(
                    item=item,
                    prefix=f"{i}. ",
                    button_color="#1e293b",
                )
            )
    else:
        body_contents.append(
            {
                "type": "text",
                "text": "該当記事なし",
                "size": "sm",
                "color": "#64748b",
                "margin": "sm",
            }
        )

    body_contents.append(
        {
            "type": "separator",
            "margin": "lg",
            "color": "#e2e8f0",
        }
    )

    body_contents.append(
        {
            "type": "text",
            "text": "岡山県ニュース",
            "size": "sm",
            "weight": "bold",
            "color": "#0f766e",
            "margin": "lg",
            "wrap": True,
        }
    )

    if ai_news:
        for item in ai_news:
            body_contents.append(
                _build_article_block(
                    item=item,
                    prefix="・",
                    button_color="#0f766e",
                )
            )
    else:
        body_contents.append(
            {
                "type": "text",
                "text": "該当記事なし",
                "size": "sm",
                "color": "#64748b",
                "margin": "sm",
            }
        )

    alt_text = f"📰 {date_label} の元記事リンク"[:400]
    return {
        "type": "flex",
        "altText": alt_text,
        "contents": {
            "type": "bubble",
            "size": "mega",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0f172a",
                "paddingAll": "16px",
                "contents": [
                    {
                        "type": "text",
                        "text": f"📰 {date_label} の元記事リンク",
                        "color": "#ffffff",
                        "size": "md",
                        "weight": "bold",
                        "wrap": True,
                    }
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "paddingAll": "16px",
                "contents": body_contents,
            },
        },
    }


def build_url_list_text(
    date_label: str,
    convenience_news: List[Dict[str, str]],
    ai_news: List[Dict[str, str]],
    nikkei_news: List[Dict[str, str]] | None = None,
) -> str:
    """元記事リンク用のFlex MessageをJSON文字列として返す（main.pyとの互換性維持）。"""
    flex_message = build_article_links_flex(
        date_label=date_label,
        convenience_news=convenience_news,
        ai_news=ai_news,
        nikkei_news=nikkei_news,
    )
    return json.dumps(flex_message, ensure_ascii=False)


def _resolve_second_message(url_list_text: str | Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(url_list_text, dict) and url_list_text.get("type") == "flex":
        return url_list_text

    if isinstance(url_list_text, str):
        try:
            parsed = json.loads(url_list_text)
            if isinstance(parsed, dict) and parsed.get("type") == "flex":
                return parsed
        except json.JSONDecodeError:
            pass
        return {
            "type": "text",
            "text": url_list_text[:5000],
        }

    return {
        "type": "text",
        "text": str(url_list_text)[:5000],
    }


def send_line_report(image_url: str, url_list_text: str) -> None:
    """1回のPush Messageリクエストで「まとめ画像」と「元記事Flex Message」を同時送信する（1通消費）。"""
    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
    target_id = os.getenv("LINE_TARGET_ID")

    if not token:
        raise RuntimeError("環境変数 LINE_CHANNEL_ACCESS_TOKEN が設定されていません。")
    if not target_id:
        raise RuntimeError("環境変数 LINE_TARGET_ID が設定されていません。")

    if not image_url.startswith("https://"):
        raise ValueError(f"LINEの画像URLはhttps://である必要があります: {image_url}")

    second_message = _resolve_second_message(url_list_text)

    payload: Dict[str, Any] = {
        "to": target_id,
        "messages": [
            {
                "type": "image",
                "originalContentUrl": image_url,
                "previewImageUrl": image_url,
            },
            second_message,
        ],
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }

    resp = requests.post(LINE_PUSH_API_URL, json=payload, headers=headers, timeout=20)
    if not resp.ok:
        logger.error("LINE送信エラー: status=%s body=%s", resp.status_code, resp.text)
        resp.raise_for_status()

    logger.info("LINE Push Message の送信に成功しました。image_url=%s", image_url)

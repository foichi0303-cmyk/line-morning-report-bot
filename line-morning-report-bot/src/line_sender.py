"""LINE Messaging API 送信モジュール（Push Message）"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)

LINE_PUSH_API_URL = "https://api.line.me/v2/bot/message/push"


def build_url_list_text(
    date_label: str,
    convenience_news: List[Dict[str, str]],
    ai_news: List[Dict[str, str]],
) -> str:
    """元記事URLリストのテキストメッセージを作成する。"""
    lines = [f"📰 {date_label} の元記事リンク"]

    lines.append("\n【コンビニ業界ニュース】")
    if convenience_news:
        for i, item in enumerate(convenience_news, start=1):
            source = f"（{item['source']}）" if item.get("source") else ""
            lines.append(f"{i}. {item['headline']}{source}\n{item['url']}")
    else:
        lines.append("該当記事なし")

    lines.append("\n【AI注目ニュース】")
    if ai_news:
        for item in ai_news:
            source = f"（{item['source']}）" if item.get("source") else ""
            lines.append(f"・{item['headline']}{source}\n{item['url']}")
    else:
        lines.append("該当記事なし")

    return "\n".join(lines)


def send_line_report(image_url: str, url_list_text: str) -> None:
    """1回のPush Messageリクエストで「まとめ画像」と「元記事URLリスト」を同時送信する（1通消費）。"""
    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
    target_id = os.getenv("LINE_TARGET_ID")

    if not token:
        raise RuntimeError("環境変数 LINE_CHANNEL_ACCESS_TOKEN が設定されていません。")
    if not target_id:
        raise RuntimeError("環境変数 LINE_TARGET_ID が設定されていません。")

    if not image_url.startswith("https://"):
        raise ValueError(f"LINEの画像URLはhttps://である必要があります: {image_url}")

    payload: Dict[str, Any] = {
        "to": target_id,
        "messages": [
            {
                "type": "image",
                "originalContentUrl": image_url,
                "previewImageUrl": image_url,
            },
            {
                "type": "text",
                "text": url_list_text[:5000],  # LINEテキスト上限5000文字の安全対策
            },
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

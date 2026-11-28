"""株価情報取得モジュール（yfinance使用）"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List

import yfinance as yf

logger = logging.getLogger(__name__)


@dataclass
class StockQuote:
    symbol: str
    name: str
    price: float | None
    change: float | None
    change_pct: float | None
    as_of: str
    error: str | None = None

    @property
    def direction(self) -> str:
        """表示色分け用の方向フラグ: up / down / flat"""
        if self.change is None:
            return "flat"
        if self.change > 0:
            return "up"
        if self.change < 0:
            return "down"
        return "flat"

    @property
    def price_formatted(self) -> str:
        if self.price is None:
            return "取得失敗"
        return f"{self.price:,.1f}" if self.symbol == "3382.T" else f"{self.price:,.2f}"

    @property
    def change_formatted(self) -> str:
        if self.change is None:
            return "---"
        sign = "+" if self.change > 0 else ""
        return f"{sign}{self.change:,.1f}円" if self.symbol == "3382.T" else f"{sign}{self.change:,.2f}円"

    @property
    def change_pct_formatted(self) -> str:
        if self.change_pct is None:
            return "---"
        sign = "+" if self.change_pct > 0 else ""
        return f"{sign}{self.change_pct:.2f}%"


TARGETS = [
    ("3382.T", "セブン＆アイHD"),
    ("^N225", "日経平均株価"),
]


def fetch_stock_quote(symbol: str, name: str) -> StockQuote:
    """指定ティッカーの直近終値・前日比を取得する。"""
    try:
        ticker = yf.Ticker(symbol)
        # 祝日・連休を考慮し直近14日分から営業日データを取得
        hist = ticker.history(period="14d", interval="1d")
        if hist is None or hist.empty:
            raise ValueError("履歴データが空です")

        closes = hist["Close"].dropna()
        if len(closes) < 2:
            raise ValueError(f"営業日データが不足しています（{len(closes)}日分）")

        latest_close = float(closes.iloc[-1])
        prev_close = float(closes.iloc[-2])
        change = latest_close - prev_close
        change_pct = (change / prev_close) * 100.0 if prev_close != 0 else 0.0
        as_of_date = closes.index[-1].strftime("%m/%d")

        return StockQuote(
            symbol=symbol,
            name=name,
            price=latest_close,
            change=change,
            change_pct=change_pct,
            as_of=as_of_date,
        )
    except Exception as exc:
        logger.exception("株価取得に失敗しました: %s (%s)", symbol, exc)
        return StockQuote(
            symbol=symbol,
            name=name,
            price=None,
            change=None,
            change_pct=None,
            as_of="--/--",
            error=str(exc),
        )


def fetch_all_stocks() -> List[StockQuote]:
    """対象銘柄すべての株価を取得する。"""
    return [fetch_stock_quote(symbol, name) for symbol, name in TARGETS]

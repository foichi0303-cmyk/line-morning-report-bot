"""株価情報取得モジュール（yfinance使用）"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta, timezone
from typing import Dict, List

import yfinance as yf

logger = logging.getLogger(__name__)

JST = timezone(timedelta(hours=9))
# 東京証券取引所の通常取引終了時刻（15:30 JST）
TSE_CLOSE_TIME = dt_time(15, 30)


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


def _get_max_finalized_date_jst(now_jst: datetime) -> date:
    """JST基準で確定終値が存在しうる最新日付を返す。

    東京市場の開場前〜場中（15:30 JST未満）は前日までを確定終値対象とし、
    15:30 JST以降は当日も確定終値対象とする。
    """
    if now_jst.time() >= TSE_CLOSE_TIME:
        return now_jst.date()
    return now_jst.date() - timedelta(days=1)


def _to_jst_date(ts: datetime) -> date:
    """pandas Timestamp / datetime をJST基準の日付に変換する。"""
    if ts.tzinfo is not None:
        return ts.astimezone(JST).date()
    return ts.date()


def _extract_daily_closes_jst(hist, max_finalized_date: date) -> Dict[date, float]:
    """日足履歴データからJST日付ごとの有効な終値マップを構築する。"""
    daily_closes: Dict[date, float] = {}
    if hist is None or hist.empty or "Close" not in hist:
        return daily_closes

    closes = hist["Close"].dropna()
    for ts, val in closes.items():
        price = float(val)
        if not math.isfinite(price) or price <= 0:
            continue
        d = _to_jst_date(ts)
        if d <= max_finalized_date:
            daily_closes[d] = price
    return daily_closes


def _supplement_from_metadata(
    symbol: str,
    ticker: yf.Ticker,
    daily_closes: Dict[date, float],
    max_finalized_date: date,
) -> None:
    """Yahoo Financeの日足Closeが翌朝までnullになる遅延をhistory_metadataで補完する。"""
    meta = getattr(ticker, "history_metadata", None) or {}
    reg_time = meta.get("regularMarketTime")
    reg_price = meta.get("regularMarketPrice")
    if reg_time is None or reg_price is None:
        return

    try:
        price = float(reg_price)
        if not math.isfinite(price) or price <= 0:
            return
        reg_dt_jst = datetime.fromtimestamp(int(reg_time), tz=timezone.utc).astimezone(JST)
        reg_date = reg_dt_jst.date()
    except (TypeError, ValueError, OSError):
        return

    if reg_date > max_finalized_date:
        logger.debug(
            "[%s] regularMarketTime(%s)は確定終値対象日(%s)より未来のためスキップ",
            symbol,
            reg_dt_jst.strftime("%Y-%m-%d %H:%M JST"),
            max_finalized_date,
        )
        return

    if reg_date not in daily_closes:
        daily_closes[reg_date] = price
        logger.info(
            "[%s] 日足Close欠損をhistory_metadataで補完: %s (%s) -> %.2f",
            symbol,
            reg_date.strftime("%Y-%m-%d"),
            reg_dt_jst.strftime("%H:%M JST"),
            price,
        )


def _supplement_from_intraday(
    symbol: str,
    ticker: yf.Ticker,
    daily_closes: Dict[date, float],
    max_finalized_date: date,
) -> None:
    """history_metadataでも最新営業日が補完できなかった場合、時間足から直近終値を補完する。"""
    try:
        intraday = ticker.history(period="5d", interval="60m")
    except Exception as exc:
        logger.debug("[%s] 時間足フォールバック取得失敗: %s", symbol, exc)
        return

    if intraday is None or intraday.empty or "Close" not in intraday:
        return

    closes = intraday["Close"].dropna()
    latest_by_date: Dict[date, float] = {}
    for ts, val in closes.items():
        price = float(val)
        if not math.isfinite(price) or price <= 0:
            continue
        d = _to_jst_date(ts)
        if d <= max_finalized_date:
            latest_by_date[d] = price

    for d, price in latest_by_date.items():
        if d not in daily_closes:
            daily_closes[d] = price
            logger.info(
                "[%s] 日足Close欠損を時間足で補完: %s -> %.2f",
                symbol,
                d.strftime("%Y-%m-%d"),
                price,
            )


def fetch_stock_quote(symbol: str, name: str) -> StockQuote:
    """指定ティッカーのJST基準・直近確定終値および前日比を取得する。"""
    try:
        now_jst = datetime.now(JST)
        max_finalized_date = _get_max_finalized_date_jst(now_jst)

        ticker = yf.Ticker(symbol)
        # 祝日・連休を考慮し直近14日分から営業日データを取得
        hist = ticker.history(period="14d", interval="1d")
        daily_closes = _extract_daily_closes_jst(hist, max_finalized_date)

        # Yahoo Financeの日足配列は翌朝まで直近営業日のCloseがnullになることがあるため
        # history_metadata（regularMarketPrice / regularMarketTime）で補完する
        _supplement_from_metadata(symbol, ticker, daily_closes, max_finalized_date)

        # それでも最新日付が古い場合は時間足から補完を試みる
        latest_date_so_far = max(daily_closes) if daily_closes else None
        if latest_date_so_far is None or latest_date_so_far < max_finalized_date:
            _supplement_from_intraday(symbol, ticker, daily_closes, max_finalized_date)

        sorted_dates = sorted(daily_closes.keys())
        if len(sorted_dates) < 2:
            raise ValueError(f"営業日データが不足しています（{len(sorted_dates)}日分）")

        latest_date = sorted_dates[-1]
        prev_date = sorted_dates[-2]
        latest_close = daily_closes[latest_date]
        prev_close = daily_closes[prev_date]
        change = latest_close - prev_close
        change_pct = (change / prev_close) * 100.0 if prev_close != 0 else 0.0
        as_of_date = latest_date.strftime("%m/%d")

        logger.info(
            "[%s] 終値確定: %s=%.2f, 前営業日 %s=%.2f (差=%+.2f, %+.2f%%)",
            symbol,
            latest_date.strftime("%Y-%m-%d"),
            latest_close,
            prev_date.strftime("%Y-%m-%d"),
            prev_close,
            change,
            change_pct,
        )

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

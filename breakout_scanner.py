"""
DFM / ADX High-Volume Breakout Scanner
=======================================
Detects breakouts on Dubai Financial Market and Abu Dhabi Securities Exchange.

Signals fired when ALL of the following align:
  1. Volume >= 2.5x the 20-day average (configurable)
  2. Price >= 1.5% above the 20-day high (breakout of resistance)
  3. Optional: Golden Cross confirmation on the 4H chart (SMA-50 > SMA-200)

Alerts are pushed via Telegram bot in real time.

Requirements:
    pip install yfinance pandas numpy requests python-telegram-bot schedule
"""

import time
import logging
import schedule
import requests
import pandas as pd
import numpy as np
import yfinance as yf
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Optional

# ──────────────────────────────────────────────
#  CONFIGURATION
# ──────────────────────────────────────────────

TELEGRAM_BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"   # from @BotFather
TELEGRAM_CHAT_ID   = "YOUR_CHAT_ID_HERE"     # your personal or group chat ID

# Yahoo Finance tickers for DFM / ADX blue chips
# Format: "SYMBOL.DU" for DFM,  "SYMBOL.AD" for ADX
WATCHLIST = {
    # ── DFM ──────────────────────────────────
    "EMAAR.DU":   "Emaar Properties",
    "DIB.DU":     "Dubai Islamic Bank",
    "DU.DU":      "du Telecom (EITC)",
    "DEWA.DU":    "Dubai Electricity & Water",
    "EMIRATES.DU":"Emirates NBD",
    "DFM.DU":     "Dubai Financial Market",
    # ── ADX ──────────────────────────────────
    "FAB.AD":     "First Abu Dhabi Bank",
    "ADNOC.AD":   "ADNOC Distribution",
    "TAQA.AD":    "Abu Dhabi National Energy",
    "ALDAR.AD":   "Aldar Properties",
    "ADIB.AD":    "Abu Dhabi Islamic Bank",
    "IHC.AD":     "International Holding Co.",
}

# Algorithm parameters
VOLUME_MULTIPLIER    = 2.5   # vol must exceed N × 20-day avg
VOLUME_LOOKBACK_DAYS = 20    # rolling window for average volume
PRICE_BREAKOUT_PCT   = 1.5   # % above 20-day high to confirm breakout
GOLDEN_CROSS_CONFIRM = True  # require SMA-50 > SMA-200 on 4H
SCAN_INTERVAL_SEC    = 60    # how often to scan (seconds)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("scanner")


# ──────────────────────────────────────────────
#  DATA STRUCTURES
# ──────────────────────────────────────────────

@dataclass
class TickerState:
    symbol:       str
    name:         str
    last_price:   float = 0.0
    change_pct:   float = 0.0
    volume:       int   = 0
    avg_volume:   float = 0.0
    vol_ratio:    float = 0.0
    high_20d:     float = 0.0
    signal:       str   = "none"          # "none" | "watch" | "breakout" | "golden_cross"
    alerted:      bool  = False           # prevents duplicate alerts per session


# ──────────────────────────────────────────────
#  DATA FETCHING
# ──────────────────────────────────────────────

def fetch_ohlcv(symbol: str, period: str = "3mo", interval: str = "1d") -> Optional[pd.DataFrame]:
    """Download OHLCV data via yfinance. Returns None on failure."""
    try:
        df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=True)
        if df.empty:
            log.warning(f"No data returned for {symbol}")
            return None
        df.dropna(inplace=True)
        return df
    except Exception as exc:
        log.error(f"Fetch failed for {symbol}: {exc}")
        return None


def fetch_4h_ohlcv(symbol: str) -> Optional[pd.DataFrame]:
    """Fetch 4-hour candles (last 60 days) for golden-cross check."""
    return fetch_ohlcv(symbol, period="60d", interval="4h")


# ──────────────────────────────────────────────
#  INDICATORS
# ──────────────────────────────────────────────

def rolling_avg_volume(df: pd.DataFrame, window: int = 20) -> float:
    """20-day simple moving average of volume (excluding today)."""
    if len(df) < window + 1:
        return float(df["Volume"].mean())
    return float(df["Volume"].iloc[-(window + 1):-1].mean())


def high_n_days(df: pd.DataFrame, n: int = 20) -> float:
    """Highest closing price over the past N days (excluding today)."""
    if len(df) < n + 1:
        return float(df["Close"].max())
    return float(df["Close"].iloc[-(n + 1):-1].max())


def golden_cross(df_4h: pd.DataFrame) -> bool:
    """
    Returns True when SMA-50 > SMA-200 on 4-hour chart.
    Indicates medium-term bullish momentum — reduces false breakout alerts.
    """
    if len(df_4h) < 200:
        return False   # insufficient data; skip confirmation
    close = df_4h["Close"]
    sma50  = close.rolling(50).mean().iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    return float(sma50) > float(sma200)


def atr(df: pd.DataFrame, period: int = 14) -> float:
    """Average True Range — measures volatility for stop-loss sizing."""
    high  = df["High"]
    low   = df["Low"]
    close = df["Close"]
    tr    = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low  - close.shift()).abs(),
    ], axis=1).max(axis=1)
    return float(tr.rolling(period).mean().iloc[-1])


# ──────────────────────────────────────────────
#  SIGNAL DETECTION
# ──────────────────────────────────────────────

def evaluate(symbol: str, name: str) -> Optional[TickerState]:
    """
    Core breakout logic.

    Conditions for BREAKOUT signal:
      ① Today's volume  ≥  VOLUME_MULTIPLIER × 20-day avg volume
      ②  Latest close   ≥  20-day high  ×  (1 + PRICE_BREAKOUT_PCT / 100)
      ③  (optional)     Golden Cross confirmed on 4H

    Conditions for WATCH signal:
      Volume ≥ 1.8× avg  AND  price within 0.5% of 20-day high
    """
    state = TickerState(symbol=symbol, name=name)

    df = fetch_ohlcv(symbol)
    if df is None or len(df) < VOLUME_LOOKBACK_DAYS + 2:
        return None

    latest       = df.iloc[-1]
    prev_close   = float(df["Close"].iloc[-2])
    state.last_price = float(latest["Close"])
    state.volume     = int(latest["Volume"])
    state.change_pct = round((state.last_price - prev_close) / prev_close * 100, 2)
    state.avg_volume = rolling_avg_volume(df, VOLUME_LOOKBACK_DAYS)
    state.vol_ratio  = round(state.volume / state.avg_volume, 2) if state.avg_volume > 0 else 0.0
    state.high_20d   = high_n_days(df, VOLUME_LOOKBACK_DAYS)

    breakout_threshold = state.high_20d * (1 + PRICE_BREAKOUT_PCT / 100)
    volume_surge       = state.vol_ratio >= VOLUME_MULTIPLIER

    # ── BREAKOUT ──
    if volume_surge and state.last_price >= breakout_threshold:
        if GOLDEN_CROSS_CONFIRM:
            df_4h = fetch_4h_ohlcv(symbol)
            gc    = golden_cross(df_4h) if df_4h is not None else False
            state.signal = "breakout" if gc else "watch"
        else:
            state.signal = "breakout"

    # ── WATCH (softer signal) ──
    elif state.vol_ratio >= 1.8 and state.last_price >= state.high_20d * 0.995:
        state.signal = "watch"

    return state


# ──────────────────────────────────────────────
#  ALERTS (TELEGRAM)
# ──────────────────────────────────────────────

def send_telegram(message: str) -> None:
    """Push a Markdown-formatted alert to the configured Telegram chat."""
    if TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        log.info(f"[TELEGRAM] {message}")   # dry-run mode
        return
    url     = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": message, "parse_mode": "Markdown"}
    try:
        r = requests.post(url, json=payload, timeout=10)
        r.raise_for_status()
    except Exception as exc:
        log.error(f"Telegram send failed: {exc}")


def format_breakout_alert(s: TickerState) -> str:
    exch  = "DFM" if s.symbol.endswith(".DU") else "ADX"
    emoji = "🚀" if s.signal == "breakout" else "👁"
    return (
        f"{emoji} *{s.symbol.split('.')[0]}* ({s.name}) — *{s.signal.upper()}*\n"
        f"Exchange: `{exch}`\n"
        f"Price:    `{s.last_price:.2f} AED`  ({'+' if s.change_pct>=0 else ''}{s.change_pct:.2f}%)\n"
        f"Volume:   `{s.vol_ratio:.1f}×` average  ({s.volume:,} shares)\n"
        f"20d High: `{s.high_20d:.2f} AED`\n"
        f"ATR hint: size stops 1.5–2× ATR from entry\n"
        f"_Scanned at {datetime.now(timezone.utc).strftime('%H:%M UTC')} — verify before acting_"
    )


# ──────────────────────────────────────────────
#  MAIN SCAN LOOP
# ──────────────────────────────────────────────

# Persists TickerState across scans to avoid duplicate alerts in the same session
STATES: dict[str, TickerState] = {}


def scan_all() -> None:
    log.info(f"── Scanning {len(WATCHLIST)} tickers ──")
    breakouts = []

    for symbol, name in WATCHLIST.items():
        state = evaluate(symbol, name)
        if state is None:
            continue

        prev = STATES.get(symbol)

        # Fire alert only when signal upgrades and hasn't been sent yet
        if state.signal in ("breakout", "watch"):
            if prev is None or prev.signal != state.signal or not prev.alerted:
                msg = format_breakout_alert(state)
                send_telegram(msg)
                state.alerted = True
                breakouts.append(state)
                log.info(f"  ALERT  {symbol:<14} {state.signal:<9}  vol={state.vol_ratio:.1f}×  chg={state.change_pct:+.2f}%")
            else:
                log.info(f"  ·      {symbol:<14} {state.signal:<9}  vol={state.vol_ratio:.1f}×  (already alerted)")
        else:
            log.info(f"  ·      {symbol:<14} {'—':<9}  vol={state.vol_ratio:.1f}×")

        STATES[symbol] = state

    log.info(f"  Breakouts this scan: {len(breakouts)}")


def run_scheduler() -> None:
    log.info("DFM/ADX Breakout Scanner starting…")
    log.info(f"  Volume threshold : {VOLUME_MULTIPLIER}× avg")
    log.info(f"  Price breakout   : {PRICE_BREAKOUT_PCT}% above 20d high")
    log.info(f"  Golden Cross     : {'ON' if GOLDEN_CROSS_CONFIRM else 'OFF'}")
    log.info(f"  Scan interval    : {SCAN_INTERVAL_SEC}s")

    scan_all()   # immediate first scan
    schedule.every(SCAN_INTERVAL_SEC).seconds.do(scan_all)

    while True:
        schedule.run_pending()
        time.sleep(1)


if __name__ == "__main__":
    run_scheduler()

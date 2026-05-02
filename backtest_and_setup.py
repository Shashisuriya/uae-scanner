"""
Telegram Bot Setup + Signal Backtester
=======================================
1. Run setup_telegram() once to find your chat ID.
2. Run backtest() to validate the algorithm on historical data before going live.
"""

import pandas as pd
import numpy as np
import yfinance as yf
import requests
from breakout_scanner import (
    fetch_ohlcv, rolling_avg_volume, high_n_days,
    VOLUME_MULTIPLIER, PRICE_BREAKOUT_PCT, VOLUME_LOOKBACK_DAYS,
    TELEGRAM_BOT_TOKEN, WATCHLIST,
)


# ──────────────────────────────────────────────
#  TELEGRAM: FIND YOUR CHAT ID
# ──────────────────────────────────────────────

def setup_telegram() -> None:
    """
    1. Message your bot on Telegram.
    2. Run this function — it prints your chat_id.
    3. Paste that value into TELEGRAM_CHAT_ID in breakout_scanner.py.
    """
    if TELEGRAM_BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("Set TELEGRAM_BOT_TOKEN first.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    r   = requests.get(url, timeout=10)
    updates = r.json().get("result", [])
    if not updates:
        print("No messages found — send /start to your bot first.")
        return
    for u in updates:
        chat = u.get("message", {}).get("chat", {})
        print(f"Chat ID: {chat.get('id')}  |  Name: {chat.get('first_name', '')} {chat.get('last_name', '')}")


# ──────────────────────────────────────────────
#  BACKTESTER
# ──────────────────────────────────────────────

def backtest(symbol: str, period: str = "1y", hold_days: int = 5) -> pd.DataFrame:
    """
    Walk-forward backtest of the breakout signal.

    For each day where the signal would have fired, records:
    - Entry price (next open)
    - Return after `hold_days` calendar days
    - Whether the trade was profitable

    Args:
        symbol    : ticker, e.g. "EMAAR.DU"
        period    : yfinance period string, e.g. "1y", "2y"
        hold_days : number of trading days to hold after signal

    Returns:
        DataFrame with one row per triggered signal.
    """
    df = fetch_ohlcv(symbol, period=period)
    if df is None or len(df) < VOLUME_LOOKBACK_DAYS + hold_days + 5:
        print(f"Insufficient data for {symbol}")
        return pd.DataFrame()

    results = []
    window  = VOLUME_LOOKBACK_DAYS

    for i in range(window + 1, len(df) - hold_days - 1):
        window_df = df.iloc[:i]
        today     = df.iloc[i]

        avg_vol   = rolling_avg_volume(window_df, window)
        high_20   = high_n_days(window_df, window)
        vol_ratio = today["Volume"] / avg_vol if avg_vol > 0 else 0
        threshold = high_20 * (1 + PRICE_BREAKOUT_PCT / 100)

        if vol_ratio >= VOLUME_MULTIPLIER and float(today["Close"]) >= threshold:
            entry_price = float(df.iloc[i + 1]["Open"])         # next open
            exit_price  = float(df.iloc[i + 1 + hold_days]["Close"])
            ret_pct     = (exit_price - entry_price) / entry_price * 100

            results.append({
                "date":        df.index[i].strftime("%Y-%m-%d"),
                "entry_price": round(entry_price, 3),
                "exit_price":  round(exit_price, 3),
                "vol_ratio":   round(vol_ratio, 2),
                "return_pct":  round(ret_pct, 2),
                "win":         ret_pct > 0,
            })

    if not results:
        print(f"No signals fired for {symbol} in the given period.")
        return pd.DataFrame()

    result_df = pd.DataFrame(results)
    wins      = result_df["win"].sum()
    total     = len(result_df)
    avg_ret   = result_df["return_pct"].mean()
    avg_win   = result_df.loc[result_df["win"],  "return_pct"].mean()
    avg_loss  = result_df.loc[~result_df["win"], "return_pct"].mean()

    print(f"\n{'─'*50}")
    print(f" Backtest: {symbol}  ({period}, hold={hold_days}d)")
    print(f"{'─'*50}")
    print(f" Signals fired : {total}")
    print(f" Win rate      : {wins/total*100:.1f}%  ({wins}W / {total-wins}L)")
    print(f" Avg return    : {avg_ret:+.2f}%")
    print(f" Avg win       : {avg_win:+.2f}%")
    print(f" Avg loss      : {avg_loss:+.2f}%")
    print(f" Best trade    : {result_df['return_pct'].max():+.2f}%")
    print(f" Worst trade   : {result_df['return_pct'].min():+.2f}%")
    print(f"{'─'*50}\n")
    print(result_df.to_string(index=False))
    return result_df


def backtest_all(period: str = "1y", hold_days: int = 5) -> None:
    """Run the backtester across the full watchlist and print a summary table."""
    summary = []
    for symbol in WATCHLIST:
        df = fetch_ohlcv(symbol, period=period)
        if df is None or len(df) < VOLUME_LOOKBACK_DAYS + hold_days + 5:
            continue
        result_df = backtest(symbol, period=period, hold_days=hold_days)
        if result_df.empty:
            continue
        wins  = result_df["win"].sum()
        total = len(result_df)
        summary.append({
            "symbol":    symbol,
            "signals":   total,
            "win_rate":  f"{wins/total*100:.0f}%",
            "avg_ret":   f"{result_df['return_pct'].mean():+.2f}%",
        })

    if summary:
        print("\n\n══ SUMMARY ══")
        print(pd.DataFrame(summary).to_string(index=False))


if __name__ == "__main__":
    # Un-comment one:
    # setup_telegram()
    backtest("EMAAR.DU", period="1y", hold_days=5)
    # backtest_all()

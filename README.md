# DFM / ADX Breakout Scanner

## Quick Start

### 1. Install dependencies
```bash
pip install yfinance pandas numpy requests schedule
```

### 2. Set up Telegram alerts
1. Message @BotFather on Telegram → create a new bot → copy the token
2. Paste the token into `TELEGRAM_BOT_TOKEN` in `breakout_scanner.py`
3. Run `backtest_and_setup.py` → call `setup_telegram()` to get your chat ID
4. Paste the chat ID into `TELEGRAM_CHAT_ID`

### 3. Backtest before going live
```bash
python backtest_and_setup.py
```
This replays the algorithm over 1 year of historical data and prints win rate,
average return, and every individual signal.

### 4. Run the live scanner
```bash
python breakout_scanner.py
```
Scans every 60 seconds (configurable). Alerts fire on Telegram instantly.

---

## How it works

The algorithm fires a **BREAKOUT** alert when all three conditions are met
on the same candle:

| Condition | Default |
|-----------|---------|
| Today's volume ≥ N× 20-day avg | 2.5× |
| Latest close ≥ breakout above 20-day high | +1.5% |
| Golden Cross confirmed on 4H chart (SMA-50 > SMA-200) | optional, on by default |

A softer **WATCH** alert fires when volume ≥ 1.8× avg and price is within
0.5% of the 20-day high — useful to monitor stocks building momentum.

---

## Watchlist (DFM + ADX blue chips)

| Symbol | Name | Exchange |
|--------|------|----------|
| EMAAR.DU | Emaar Properties | DFM |
| DIB.DU | Dubai Islamic Bank | DFM |
| DEWA.DU | Dubai Electricity & Water | DFM |
| EMIRATES.DU | Emirates NBD | DFM |
| FAB.AD | First Abu Dhabi Bank | ADX |
| ADNOC.AD | ADNOC Distribution | ADX |
| TAQA.AD | Abu Dhabi National Energy | ADX |
| ALDAR.AD | Aldar Properties | ADX |
| IHC.AD | International Holding Co. | ADX |

Add or remove tickers by editing the `WATCHLIST` dict in `breakout_scanner.py`.

---

## Tuning parameters

```python
VOLUME_MULTIPLIER    = 2.5   # stricter = fewer, higher-quality signals
PRICE_BREAKOUT_PCT   = 1.5   # % above resistance needed to confirm
VOLUME_LOOKBACK_DAYS = 20    # rolling window for average volume
GOLDEN_CROSS_CONFIRM = True  # set False for more signals (less filtered)
SCAN_INTERVAL_SEC    = 60    # seconds between scans
```

---

## Upgrading to professional data

Yahoo Finance (`yfinance`) is free and works well for daily candles.
For intraday streaming and tighter fills, replace `fetch_ohlcv()` with:

- **Interactive Brokers (IBKR)** — `ib_insync` library, DFM/ADX supported
- **Saxo Bank OpenAPI** — REST + streaming WebSocket, strong UAE coverage
- **Bloomberg B-PIPE** — institutional grade, requires subscription

The rest of the algorithm is data-source agnostic.

---

## Disclaimer
This tool is for informational and educational purposes only.
It does not constitute financial advice. Always do your own research
and consult a licensed financial advisor before trading.

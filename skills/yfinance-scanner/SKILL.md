# Skill: yfinance Scanner (Regime / RSI Detection)

## What this covers
Fetching OHLCV data from yfinance and computing technical indicators (RSI, EMAs) to classify market regime. Covers multi-ticker downloads, column flattening, and crypto/futures quirks.

## Basic download
```python
import yfinance as yf
import pandas as pd

df = yf.download(symbol, period="6mo", interval="1d",
                 auto_adjust=True, progress=False)
```
`auto_adjust=True` adjusts for splits/dividends and removes the Adj Close column.

## Column flattening (critical for multi-level output)
yfinance returns a MultiIndex DataFrame when `group_by='ticker'` or in some edge cases. Flatten it:
```python
def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df
```
Apply immediately after every `yf.download()` call.

## Crypto/futures fallback
Some tickers (crypto, futures) return zero-price data from `yf.download()` due to column flattening issues. Use the Ticker API as fallback:
```python
def _safe_download(symbol: str, period: str, interval: str) -> pd.DataFrame:
    df = yf.download(symbol, period=period, interval=interval,
                     auto_adjust=True, progress=False)
    df = _flatten_columns(df)
    if df.empty or "Close" not in df.columns or df["Close"].replace(0, None).isna().all():
        df = yf.Ticker(symbol).history(period=period, interval=interval,
                                       auto_adjust=True)
        df = _flatten_columns(df)
    return df
```

## RSI calculation
```python
def compute_rsi(series: pd.Series, period: int = 14) -> float:
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return round(float(rsi.iloc[-1]), 2)
```

## EMA calculation
```python
def compute_ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()
```

## Regime classification (two-timeframe)
Combine daily RSI + weekly trend to classify regime:
```
Daily RSI > 60 + Weekly uptrend  → STRONG_BULL
Daily RSI 50–60 + Weekly uptrend → BULL_EXTENDED
Daily RSI 40–50 + Weekly uptrend → BULL_DIPS
Daily RSI 40–60 + Weekly sideways → NEUTRAL
Daily RSI < 40 + Weekly sideways → DISTRIBUTION
Daily RSI 50–60 + Weekly downtrend → BEAR_RALLY
Daily RSI < 50 + Weekly downtrend → STRONG_BEAR / MACRO_BEAR
```

## Scanning all tickers
```python
def scan_all_tickers(symbols: list[str]) -> list[dict]:
    results = []
    for symbol in symbols:
        try:
            result = scan_ticker(symbol)
            if result:
                results.append(result)
        except Exception as e:
            logger.error(f"scan_ticker failed for {symbol}: {e}")
    return results
```
Always wrap individual ticker scans in try/except — one bad ticker should never abort the whole scan.

## Supported ticker formats
| Type | Example | Notes |
|---|---|---|
| US equity | `AAPL`, `NVDA` | Always works |
| Crypto | `BTC-USD`, `SOL-USD` | May need `_safe_download` fallback |
| Futures | `GC=F` (Gold), `SI=F` (Silver) | Use `_safe_download`; front-month contract |
| ETF | `SPY`, `QQQ` | Works like equity |

## Gotchas
- `yf.download()` silently returns empty DataFrame for delisted or invalid tickers — always check `df.empty`.
- After `auto_adjust=True`, the column is `Close`, not `Adj Close`.
- `progress=False` suppresses the progress bar (essential for server-side use).
- Futures symbols with `=F` suffix work in yfinance but only return the front-month contract.
- Rate limits: yfinance has no official SLA. Add a short sleep between bulk scans if hitting 429s.
- Do not scan on weekends — markets are closed and data won't update. Use `day_of_week="mon-fri"` in APScheduler.

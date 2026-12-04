"""
Data layer: fetch S&P 500 constituents + per-stock fundamentals from Yahoo Finance.

Everything is cached to data_cache.csv next to this file so the GUI / scorer
can reload instantly without re-downloading.
"""
import os
import time
import math
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(HERE, "data_cache.csv")

CONSTITUENTS_URL = (
    "https://raw.githubusercontent.com/datasets/"
    "s-and-p-500-companies/master/data/constituents.csv"
)
WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
MAX_CAGR_YEARS = 5


# ---------------------------------------------------------------- universe
def get_sp500_universe():
    """Return DataFrame[ticker, name, sector, sub_industry] (GICS classification)."""
    df = None
    try:
        df = pd.read_csv(CONSTITUENTS_URL)
    except Exception:
        pass
    if df is None or "GICS Sub-Industry" not in df.columns:
        import requests
        from io import StringIO
        html = requests.get(
            WIKI_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20
        ).text
        df = pd.read_html(StringIO(html))[0]

    name_col = "Security" if "Security" in df.columns else "Name"
    out = pd.DataFrame({
        "ticker": df["Symbol"].astype(str).str.strip().str.upper()
                  .str.replace(".", "-", regex=False),
        "name": df[name_col].astype(str),
        "sector": df["GICS Sector"].astype(str),
        "sub_industry": df["GICS Sub-Industry"].astype(str),
    })
    return out.drop_duplicates("ticker").reset_index(drop=True)


# ---------------------------------------------------------------- helpers
def _num(x):
    try:
        x = float(x)
        return x if math.isfinite(x) else np.nan
    except (TypeError, ValueError):
        return np.nan


def _row(df, names):
    """First matching row (by index name) from a yfinance statement, as a Series."""
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            s = pd.to_numeric(df.loc[n], errors="coerce").dropna()
            if not s.empty:
                return s
    return None


def cagr_from_series(s, max_years=MAX_CAGR_YEARS, allow_negative_start=False):
    """
    CAGR over the longest window available (capped at max_years).
    Returns (cagr, years_used).  Rules for non-positive values:
      start > 0, end > 0   -> normal CAGR
      start > 0, end <= 0  -> -1.0  (collapsed; ranks at the bottom)
      start <= 0, end > 0  -> NaN   (turnaround; scored neutral)
      start <= 0, end <= 0 -> -1.0
    """
    if s is None or len(s) < 2:
        return np.nan, 0.0
    s = s.copy()
    s.index = pd.to_datetime(s.index)
    s = s.sort_index()
    end_date = s.index[-1]
    cutoff = end_date - pd.Timedelta(days=int(365.25 * max_years) + 45)
    s = s[s.index >= cutoff]
    if len(s) < 2:
        return np.nan, 0.0
    start, end = s.iloc[0], s.iloc[-1]
    years = (s.index[-1] - s.index[0]).days / 365.25
    if years < 0.9:
        return np.nan, years
    if start > 0 and end > 0:
        return (end / start) ** (1 / years) - 1, years
    if start > 0 and end <= 0:
        return -1.0, years
    if start <= 0 and end > 0:
        return np.nan, years
    return -1.0, years


# ---------------------------------------------------------------- per stock
def fetch_one(ticker, retries=3):
    last_err = ""
    for attempt in range(retries):
        try:
            t = yf.Ticker(ticker)
            info = t.info or {}

            price = _num(info.get("currentPrice") or info.get("regularMarketPrice")
                         or info.get("previousClose"))
            t_eps = _num(info.get("trailingEps"))
            pe = _num(info.get("trailingPE"))
            if (np.isnan(pe) or pe <= 0) and t_eps > 0 and price > 0:
                pe = price / t_eps
            if t_eps <= 0:
                pe = np.nan            # negative earnings -> no meaningful P/E
            ps = _num(info.get("priceToSalesTrailing12Months"))

            de = _num(info.get("debtToEquity"))
            de = de / 100.0 if not np.isnan(de) else np.nan   # Yahoo reports in %
            neg_equity = False
            shares = _num(info.get("sharesOutstanding") or info.get("impliedSharesOutstanding"))
            bvps, net_debt, fcf = _num(info.get("bookValue")), np.nan, np.nan
            try:
                bs = t.balance_sheet
                debt = _row(bs, ["Total Debt"])
                cash = _row(bs, ["Cash And Cash Equivalents",
                                 "Cash Cash Equivalents And Short Term Investments"])
                eq = _row(bs, ["Stockholders Equity", "Common Stock Equity",
                               "Total Equity Gross Minority Interest"])
                last_debt = debt.sort_index().iloc[-1] if debt is not None else 0.0
                last_cash = cash.sort_index().iloc[-1] if cash is not None else 0.0
                net_debt = last_debt - last_cash
                if eq is not None:
                    latest_eq = eq.sort_index().iloc[-1]
                    neg_equity = latest_eq <= 0
                    if np.isnan(bvps) and shares > 0:
                        bvps = latest_eq / shares
                    if np.isnan(de) and debt is not None and latest_eq > 0:
                        de = last_debt / latest_eq
            except Exception:
                pass
            try:
                cf = t.cashflow
                f = _row(cf, ["Free Cash Flow"])
                if f is None:
                    ocf = _row(cf, ["Operating Cash Flow"])
                    capex = _row(cf, ["Capital Expenditure"])
                    if ocf is not None:
                        f = ocf + (capex.reindex(ocf.index).fillna(0) if capex is not None else 0)
                if f is not None:
                    fcf = f.sort_index().iloc[-1]
            except Exception:
                pass

            inc = t.income_stmt
            rev = _row(inc, ["Total Revenue", "Operating Revenue"])
            eps = _row(inc, ["Diluted EPS", "Basic EPS"])
            if eps is None:
                ni = _row(inc, ["Net Income Common Stockholders", "Net Income"])
                sh = _row(inc, ["Diluted Average Shares", "Basic Average Shares"])
                if ni is not None and sh is not None:
                    eps = (ni / sh).dropna()
            rev_cagr, rev_yrs = cagr_from_series(rev)
            eps_cagr, eps_yrs = cagr_from_series(eps)

            return {
                "ticker": ticker,
                "price": price,
                "market_cap": _num(info.get("marketCap")),
                "sma50": _num(info.get("fiftyDayAverage")),
                "eps": t_eps, "bvps": bvps, "fcf": fcf,
                "shares": shares, "net_debt": net_debt,
                "pe": pe,
                "ps": ps if ps and ps > 0 else np.nan,
                "de": de,
                "neg_equity": bool(neg_equity),
                "neg_earnings": bool(t_eps <= 0) if not np.isnan(t_eps) else False,
                "rev_cagr": rev_cagr,
                "rev_cagr_years": round(rev_yrs, 1),
                "eps_cagr": eps_cagr,
                "eps_cagr_years": round(eps_yrs, 1),
                "error": "",
            }
        except Exception as e:
            last_err = str(e)[:120]
            time.sleep(1.5 * (attempt + 1))
    return {"ticker": ticker, "error": last_err}


# ---------------------------------------------------------------- bulk
def fetch_all(progress_cb=None, workers=6, tickers=None):
    """
    Download everything, save to cache, return DataFrame.
    progress_cb(done, total, ticker) is called after each stock.
    """
    uni = get_sp500_universe()
    if tickers:
        uni = uni[uni["ticker"].isin(tickers)]
    total = len(uni)
    rows = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fetch_one, tk): tk for tk in uni["ticker"]}
        for i, f in enumerate(as_completed(futs), 1):
            rows.append(f.result())
            if progress_cb:
                progress_cb(i, total, futs[f])
    data = uni.merge(pd.DataFrame(rows), on="ticker", how="left")
    data["fetched_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    data.to_csv(CACHE_PATH, index=False)
    return data


def load_cache():
    if not os.path.exists(CACHE_PATH):
        return None
    return pd.read_csv(CACHE_PATH)

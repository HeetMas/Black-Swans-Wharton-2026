"""
Point-in-time (PIT) data for backtesting.

Fundamentals: SEC EDGAR XBRL "companyfacts" (every value carries the date it was
FILED, so on any past date we only use numbers the market could actually see).
Prices: Yahoo Finance daily history (split-adjusted Close for valuation,
Adj Close incl. dividends for returns).

Per-share values (EPS, revenue/share) are converted to today's split basis
using the splits that happened after each filing, so they line up with
Yahoo's split-adjusted prices.
"""
import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from data import get_sp500_universe

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, "pit_cache")
FACTS_PATH = os.path.join(CACHE_DIR, "facts.csv.gz")
PRICES_PATH = os.path.join(CACHE_DIR, "prices.csv.gz")

# SEC requires a User-Agent with your name + email. PUT YOURS HERE:
SEC_USER_AGENT = os.environ.get("SEC_USER_AGENT", "YourName your.email@example.com")  # SEC requires a real contact

TAGS = {
    "revenue": ["Revenues",
                "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "SalesRevenueGoodsNet",
                "RevenuesNetOfInterestExpense"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic",
            "EarningsPerShareBasicAndDiluted"],
    "dil_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding",
                   "WeightedAverageNumberOfSharesOutstandingBasic"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "ltd_total": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligations",
                  "DebtLongtermAndShorttermCombinedAmount"],
    "ltd_noncurrent": ["LongTermDebtNoncurrent",
                       "LongTermDebtAndCapitalLeaseObligationsNoncurrent"],
    "ltd_current": ["LongTermDebtCurrent", "DebtCurrent",
                    "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "st_debt": ["ShortTermBorrowings", "CommercialPaper"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment",
              "PaymentsToAcquireProductiveAssets"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
}
TAGS["net_income"] = ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersDiluted",
                      "NetIncomeLossAvailableToCommonStockholdersBasic"]
REQUIRED_TAG = "NetIncomeLoss"   # cache-version check (re-downloads older caches once)

# SEC reports Berkshire per-share numbers per CLASS A share; 1 A = 1500 B.
CLASS_RATIO = {"BRK-B": 1500.0}
ALL_TAGS = {t for v in TAGS.values() for t in v}
FLOW_FIELDS = {"revenue", "eps", "dil_shares", "ocf", "capex", "net_income"}


# ============================================================ SEC download
def _sec_get(url, session, lock, last, min_gap=0.13):
    for attempt in range(4):
        with lock:                       # stay under SEC's 10 req/s limit
            wait = last[0] + min_gap - time.time()
            if wait > 0:
                time.sleep(wait)
            last[0] = time.time()
        r = session.get(url, timeout=30)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            return None
        time.sleep(2 * (attempt + 1))
    r.raise_for_status()


def get_cik_map(session):
    j = session.get("https://www.sec.gov/files/company_tickers.json", timeout=30).json()
    return {v["ticker"].upper().replace(".", "-"): int(v["cik_str"]) for v in j.values()}


def _extract(ticker, facts):
    rows = []
    for tax in ("us-gaap", "ifrs-full"):
        for tag, body in facts.get("facts", {}).get(tax, {}).items():
            if tag not in ALL_TAGS:
                continue
            for unit, items in body.get("units", {}).items():
                for it in items:
                    form = it.get("form", "")
                    if not form.startswith(("10-K", "10-Q", "20-F", "40-F")):
                        continue
                    rows.append((ticker, tag, unit, it.get("start"), it["end"],
                                 it["val"], it["filed"], form))
    return rows


def download_facts(progress_cb=None, workers=6):
    os.makedirs(CACHE_DIR, exist_ok=True)
    s = requests.Session()
    s.headers.update({"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    uni = get_sp500_universe()
    ciks = get_cik_map(s)
    lock, last = threading.Lock(), [0.0]
    all_rows, total = [], len(uni)

    def job(tk):
        cik = ciks.get(tk) or ciks.get(tk.replace("-", ""))
        if not cik:
            return []
        j = _sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
                     s, lock, last)
        return _extract(tk, j) if j else []

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(job, tk): tk for tk in uni["ticker"]}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                all_rows.extend(f.result())
            except Exception:
                pass
            if progress_cb:
                progress_cb(i, total, futs[f])

    df = pd.DataFrame(all_rows, columns=["ticker", "tag", "unit", "start", "end",
                                         "val", "filed", "form"])
    df.to_csv(FACTS_PATH, index=False, compression="gzip")
    return df


def load_facts():
    if not os.path.exists(FACTS_PATH):
        return None
    df = pd.read_csv(FACTS_PATH, parse_dates=["start", "end", "filed"])
    df["days"] = (df["end"] - df["start"]).dt.days
    return df


# ============================================================ prices
def download_prices(tickers, start, progress_cb=None):
    os.makedirs(CACHE_DIR, exist_ok=True)
    tickers = sorted(set(tickers) | {"SPY", "RSP"})
    frames = []
    chunks = [tickers[i:i + 50] for i in range(0, len(tickers), 50)]
    for n, ch in enumerate(chunks, 1):
        d = yf.download(ch, start=start, auto_adjust=False, actions=True,
                        progress=False, group_by="column", threads=True)
        for field, name in [("Close", "close"), ("Adj Close", "adj"),
                            ("Stock Splits", "split")]:
            if field in d:
                x = d[field].stack().rename("v").reset_index()
                x.columns = ["date", "ticker", "v"]
                x["field"] = name
                frames.append(x)
        if progress_cb:
            progress_cb(n, len(chunks), f"prices {n}/{len(chunks)}")
    p = pd.concat(frames)
    p.to_csv(PRICES_PATH, index=False, compression="gzip")
    return _pivot_prices(p)


def _pivot_prices(p):
    out = {f: p[p.field == f].pivot_table(index="date", columns="ticker", values="v")
           for f in ("close", "adj", "split")}
    for f in out:
        out[f].index = pd.to_datetime(out[f].index)
        out[f] = out[f].sort_index()
    return out


def load_prices():
    if not os.path.exists(PRICES_PATH):
        return None
    return _pivot_prices(pd.read_csv(PRICES_PATH))


# ============================================================ PIT snapshot
def _split_factor_after(splits, ticker, dates):
    """Product of split ratios strictly after each date (today's basis multiplier)."""
    if ticker not in splits.columns:
        return np.ones(len(dates))
    s = splits[ticker]
    s = s[(s > 0) & (s != 1)]
    if s.empty:
        return np.ones(len(dates))
    return np.array([s[s.index > d].prod() for d in dates])


def _annual(f, field, asof, splits=None, ticker=None):
    """Annual series (index = FY end) using only facts filed <= asof."""
    x = f[(f.field == field) & (f.filed <= asof) & f.days.between(340, 390)]
    if x.empty:
        return pd.Series(dtype=float)
    x = x.sort_values(["end", "prio", "filed"], ascending=[True, True, False])
    x = x.drop_duplicates("end", keep="first")       # best tag, latest restatement
    x = x[x.end >= x.end.max() - pd.Timedelta(days=int(365.25 * 5) + 45)]
    vals = x.val.values.astype(float)
    if splits is not None and field in ("eps", "dil_shares"):
        adj = _split_factor_after(splits, ticker, x.filed.values)
        vals = vals / adj if field == "eps" else vals * adj
    return pd.Series(vals, index=x.end.values)


def _ttm(f, field, asof, splits=None, ticker=None):
    """
    Trailing-12-month value = last fiscal year + current YTD - prior-year YTD,
    using the latest 10-Q filed on/before asof. Falls back to the last fiscal year.
    Returns (value, period_end).
    """
    annual = _annual(f, field, asof, splits, ticker)
    if annual.empty:
        return np.nan, None
    fy_end, fy_val = pd.Timestamp(annual.index[-1]), annual.iloc[-1]
    base = f[(f.field == field) & (f.filed <= asof) & f.start.notna()]
    q = base[base.form.str.startswith("10-Q") & (base.end > fy_end)
             & (base.start - fy_end).dt.days.between(0, 20)]
    if q.empty:
        return fy_val, fy_end
    cur = q.sort_values(["end", "prio", "filed"], ascending=[False, True, False]).iloc[0]
    pri = base[base.days.between(cur.days - 12, cur.days + 12)
               & (cur.end - base.end).dt.days.between(350, 380)]
    if pri.empty:
        return fy_val, fy_end
    pri = pri.assign(same=(pri.filed == cur.filed)).sort_values(
        ["same", "prio", "filed"], ascending=[False, True, False]).iloc[0]
    cv, pv = float(cur.val), float(pri.val)
    if splits is not None and field == "eps":
        cv /= _split_factor_after(splits, ticker, [cur.filed])[0]
        pv /= _split_factor_after(splits, ticker, [pri.filed])[0]
    return fy_val + cv - pv, cur.end


def _instant(f, field, asof):
    x = f[(f.field == field) & (f.filed <= asof) & f.start.isna()]
    if x.empty:
        return None, None
    x = x.sort_values(["end", "prio", "filed"], ascending=[False, True, False])
    r = x.iloc[0]
    return float(r.val), r.end


def _cagr(s):
    from data import cagr_from_series
    return cagr_from_series(s if len(s) else None)


def prepare_facts(facts):
    """Map tags -> fields with priority; do once."""
    rows = []
    for field, tags in TAGS.items():
        for p, t in enumerate(tags):
            rows.append((t, field, p))
    m = pd.DataFrame(rows, columns=["tag", "field", "prio"])
    f = facts.merge(m, on="tag")
    # units: USD for money, USD/shares for EPS, shares for share counts
    ok = ((f.field == "eps") & f.unit.str.contains("/", na=False)) | \
         ((f.field == "dil_shares") & (f.unit == "shares")) | \
         (~f.field.isin(["eps", "dil_shares"]) & (f.unit == "USD"))
    return {tk: g for tk, g in f[ok].groupby("ticker")}


def snapshot(asof, universe, facts_by_tk, prices, max_staleness_days=550):
    """
    Build the same columns the live screener uses, but as of `asof`,
    using only filings made on/before that date and the price on that date.
    """
    asof = pd.Timestamp(asof)
    close = prices["close"].loc[:asof]
    splits = prices["split"]
    if close.empty:
        raise ValueError("No price data before " + str(asof.date()))
    px_row = close.ffill().iloc[-1]
    sma50 = close.tail(50).mean()          # 50-day SMA using prices up to asof only
    rows = []
    for _, u in universe.iterrows():
        tk = u.ticker
        rec = {"ticker": tk, "error": ""}
        f = facts_by_tk.get(tk)
        price = px_row.get(tk, np.nan)
        if f is None or pd.isna(price):
            rec["error"] = "no data"
            rows.append(rec)
            continue
        rev = _annual(f, "revenue", asof)
        eps = _annual(f, "eps", asof, splits, tk)
        sh = _annual(f, "dil_shares", asof, splits, tk)
        if rev.empty or (asof - rev.index.max()).days > max_staleness_days:
            rec["error"] = "stale/missing financials"
            rows.append(rec)
            continue

        ratio = CLASS_RATIO.get(tk, 1.0)
        ttm_eps, _ = _ttm(f, "eps", asof, splits, tk)
        ttm_rev, _ = _ttm(f, "revenue", asof)
        ttm_eps /= ratio
        last_eps = ttm_eps

        # diluted share count: reported weighted-average, else implied = net income / EPS
        shares = sh.iloc[-1] * ratio if len(sh) and sh.iloc[-1] > 0 else np.nan
        if np.isnan(shares):
            ni = _annual(f, "net_income", asof)
            if len(ni) and len(eps) and eps.iloc[-1] and abs(eps.iloc[-1]) > 1e-6:
                implied = ni.iloc[-1] / eps.iloc[-1] * ratio
                shares = implied if implied > 0 else np.nan

        pe = price / last_eps if pd.notna(last_eps) and last_eps > 0 else np.nan
        rps = ttm_rev / shares if shares > 0 else np.nan
        ps = price / rps if pd.notna(rps) and rps > 0 else np.nan

        eq, eq_end = _instant(f, "equity", asof)
        debt = np.nan
        tot, _ = _instant(f, "ltd_total", asof)
        if tot is not None:
            debt = tot
        else:
            nc, _ = _instant(f, "ltd_noncurrent", asof)
            cur, _ = _instant(f, "ltd_current", asof)
            if nc is not None or cur is not None:
                debt = (nc or 0) + (cur or 0)
        st, _ = _instant(f, "st_debt", asof)
        if st is not None:
            debt = (0 if np.isnan(debt) else debt) + st
        neg_eq = eq is not None and eq <= 0
        de = debt / eq if (eq and eq > 0 and not np.isnan(debt)) else np.nan

        # intrinsic-value inputs (all as of `asof`, per-share on today's split basis)
        bvps = eq / shares if (eq is not None and shares > 0) else np.nan
        ocf = _annual(f, "ocf", asof)
        capex = _annual(f, "capex", asof)
        fcf = np.nan
        if len(ocf):
            cx = capex.get(ocf.index[-1], 0.0) if len(capex) else 0.0
            fcf = ocf.iloc[-1] - (0.0 if pd.isna(cx) else cx)
        cash, _ = _instant(f, "cash", asof)
        net_debt = (0 if np.isnan(debt) else debt) - (cash or 0)

        rc, ry = _cagr(rev)
        ec, ey = _cagr(eps)
        rec.update({
            "price": price,
            "sma50": sma50.get(tk, np.nan),
            "market_cap": price * shares,
            "pe": pe, "ps": ps, "de": de,
            "neg_equity": bool(neg_eq),
            "neg_earnings": bool(pd.notna(last_eps) and last_eps <= 0),
            "rev_cagr": rc, "rev_cagr_years": round(ry, 1),
            "eps_cagr": ec, "eps_cagr_years": round(ey, 1),
            "fy_end": rev.index.max().date(),
            "eps": last_eps, "bvps": bvps, "fcf": fcf,
            "shares": shares, "net_debt": net_debt,
        })
        rows.append(rec)
    snap = universe.merge(pd.DataFrame(rows), on="ticker", how="left")
    snap["neg_equity"] = snap["neg_equity"].fillna(False).astype(bool)
    snap["neg_earnings"] = snap["neg_earnings"].fillna(False).astype(bool)
    return snap

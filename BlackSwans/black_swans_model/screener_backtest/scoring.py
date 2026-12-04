"""
Composite scoring.

Factors (each turned into a 0-100 percentile score across the S&P 500):
  1. P/E  relative to industry average   (lower = better)
  2. P/S  relative to industry average   (lower = better)
  3. Revenue CAGR, up to 5 yrs           (higher = better)
  4. EPS CAGR, up to 5 yrs               (higher = better)
  5. Debt/Equity relative to industry    (lower = better)

"Industry" = GICS Sub-Industry. If a sub-industry has fewer than MIN_PEERS
stocks with data, the stock is compared to its GICS Sector instead.
Industry "average" uses the MEDIAN so one extreme stock can't distort it.
"""
import re

import numpy as np
import pandas as pd

from intrinsic import add_intrinsic

DEFAULT_WEIGHTS = {"pe": 25, "ps": 15, "rev": 20, "eps": 20, "de": 20}
FACTOR_LABELS = {
    "pe": "P/E vs industry",
    "ps": "P/S vs industry",
    "rev": "Revenue CAGR",
    "eps": "EPS CAGR",
    "de": "Debt/Equity vs industry",
}
MIN_PEERS = 4

# "Commodity / metal" stocks: profits follow raw-material prices, so P/E and
# intrinsic value look cheapest right at the top of the cycle.
COMMODITY_SUB_INDUSTRIES = {
    "Steel", "Aluminum", "Copper", "Gold", "Silver",
    "Diversified Metals & Mining", "Precious Metals & Minerals",
    "Fertilizers & Agricultural Chemicals", "Commodity Chemicals",
    "Agricultural Products & Services", "Paper & Forest Products", "Forest Products",
    "Oil & Gas Exploration & Production", "Oil & Gas Refining & Marketing",
    "Integrated Oil & Gas", "Oil & Gas Drilling", "Oil & Gas Equipment & Services",
    "Coal & Consumable Fuels",
}
COMMODITY_TICKERS = {"ALB"}   # lithium, classified as Specialty Chemicals


def company_key(name, ticker=""):
    """Same company, different share class -> same key.
    'Fox Corporation (Class A)' / '(Class B)', 'Alphabet Inc. (Class C)', BRK-A/BRK-B."""
    n = re.sub(r"\s*\(?\bClass [A-Z]\b\)?", "", str(name), flags=re.I)
    n = re.sub(r"[^a-z0-9]", "", n.lower())
    return n or str(ticker).split("-")[0]


def is_commodity(df):
    return df["sub_industry"].isin(COMMODITY_SUB_INDUSTRIES) | df["ticker"].isin(COMMODITY_TICKERS)
NEUTRAL = 50.0


def _peer_group(df):
    sub_counts = df.groupby("sub_industry")["ticker"].transform("count")
    return np.where(sub_counts >= MIN_PEERS, df["sub_industry"], df["sector"])


def _relative(df, col, group_col):
    """value / median(value of peers with a valid, positive value)."""
    valid = df[col].where(df[col] > 0)
    med = valid.groupby(df[group_col]).transform("median")
    return valid / med, med


def _pct_score(s, higher_is_better):
    r = s.rank(pct=True, na_option="keep")
    return (r if higher_is_better else 1 - r + r.min()) * 100


def compute_scores(raw, weights=None, iv_max_mult=10.0):
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    df = raw.copy()
    if "error" in df.columns:
        df = df[df["error"].fillna("") == ""]
    df = df.reset_index(drop=True)
    df["peer_group"] = _peer_group(df)

    # clean D/E: negative equity -> no ratio (penalised below)
    df.loc[df["neg_equity"].astype(bool), "de"] = np.nan

    df["pe_rel"], df["ind_pe"] = _relative(df, "pe", "peer_group")
    df["ps_rel"], df["ind_ps"] = _relative(df, "ps", "peer_group")
    # D/E can legitimately be 0 (no debt); add small floor so median isn't 0
    de_pos = df["de"].where(df["de"] >= 0) + 0.01
    df["ind_de"] = de_pos.groupby(df["peer_group"]).transform("median") - 0.01
    df["de_rel"] = de_pos / (df["ind_de"] + 0.01)

    # factor scores
    df["s_pe"] = _pct_score(df["pe_rel"], False)
    df.loc[df["neg_earnings"].astype(bool), "s_pe"] = 0.0      # losing money
    df["s_pe"] = df["s_pe"].fillna(NEUTRAL)

    df["s_ps"] = _pct_score(df["ps_rel"], False).fillna(NEUTRAL)
    df["s_rev"] = _pct_score(df["rev_cagr"], True).fillna(NEUTRAL)
    df["s_eps"] = _pct_score(df["eps_cagr"], True).fillna(NEUTRAL)

    df["s_de"] = _pct_score(df["de_rel"], False)
    df.loc[df["neg_equity"].astype(bool), "s_de"] = 0.0         # negative equity
    df["s_de"] = df["s_de"].fillna(NEUTRAL)

    tot = sum(w.values()) or 1
    df["composite"] = sum(df[f"s_{k}"] * v for k, v in w.items()) / tot

    # how many of the 5 factors had real data
    df["coverage"] = (
        df[["pe_rel", "ps_rel", "rev_cagr", "eps_cagr", "de_rel"]].notna().sum(axis=1)
        + df["neg_earnings"].astype(bool).astype(int)
    ).clip(upper=5)

    df = add_intrinsic(df, max_mult=iv_max_mult)
    df["commodity"] = is_commodity(df)
    df = df.sort_values("composite", ascending=False).reset_index(drop=True)
    df["rank"] = np.arange(1, len(df) + 1)
    return df


def top_picks(scored, n=10, max_per_group=2, cap_by="sub_industry", min_coverage=4,
              below_iv=True, margin=0.0, above_sma=True, exclude_commodities=False,
              sort_by=None, exclude=(), held=None, require_pos_fcf=True,
              require_pos_growth=True):
    """
    Best n stocks, at most max_per_group from any one industry/sector.
    below_iv: only stocks whose price < intrinsic value * (1 - margin).
    above_sma: only stocks trading above their 50-day simple moving average.
    exclude_commodities: skip metals, mining, energy, fertilizer, etc. (see list above).
    require_pos_fcf: only stocks with positive free cash flow (missing FCF = excluded).
             Financials are exempt - bank/insurer FCF swings with deposits and float.
    require_pos_growth: only stocks whose revenue CAGR (3-5 yrs) is above zero.
    sort_by: column to rank candidates by, highest first (default: composite score order).
             "iv_upside" = cheapest vs intrinsic value first.
    exclude: tickers that can't be picked.  held: rows already owned (count toward
             the per-group cap and the one-share-class-per-company rule).
    """
    pool = scored[scored["coverage"] >= min_coverage]
    if below_iv:
        pool = pool[pool["price"] < pool["iv"] * (1 - margin)]
    if exclude_commodities:
        pool = pool[~is_commodity(pool)]
    if require_pos_fcf and "fcf" in pool.columns:
        fin = pool["sector"] == "Financials" if "sector" in pool.columns else False
        pool = pool[(pool["fcf"] > 0) | fin]
    if require_pos_growth:
        pool = pool[pool["rev_cagr"] > 0]
    if above_sma and "sma50" in pool.columns:
        pool = pool[pool["price"] > pool["sma50"]]
    if exclude:
        pool = pool[~pool["ticker"].isin(set(exclude))]
    if sort_by:
        pool = pool.sort_values(sort_by, ascending=False)
    counts, picks = {}, []
    seen_companies = set()
    if held is not None and len(held):
        for _, h in held.iterrows():
            counts[h[cap_by]] = counts.get(h[cap_by], 0) + 1
            seen_companies.add(company_key(h.get("name", ""), h["ticker"]))
    for _, row in pool.iterrows():
        g = row[cap_by]
        if counts.get(g, 0) >= max_per_group:
            continue
        ck = company_key(row.get("name", ""), row["ticker"])
        if ck in seen_companies:          # one share class per company
            continue
        seen_companies.add(ck)
        counts[g] = counts.get(g, 0) + 1
        picks.append(row)
        if len(picks) >= n:
            break
    return pd.DataFrame(picks).reset_index(drop=True)


if __name__ == "__main__":
    # quick CLI:  python scoring.py [--refresh]
    import sys
    from data import load_cache, fetch_all

    raw = None if "--refresh" in sys.argv else load_cache()
    if raw is None:
        print("Downloading S&P 500 data (takes a few minutes)...")
        raw = fetch_all(lambda i, n, t: print(f"\r  {i}/{n} {t:<6}", end=""))
        print()
    scored = compute_scores(raw)
    top = top_picks(scored)
    cols = ["ticker", "name", "sub_industry", "composite", "pe", "ind_pe",
            "ps", "ind_ps", "rev_cagr", "eps_cagr", "de", "ind_de", "price", "iv", "iv_upside"]
    with pd.option_context("display.width", 200, "display.max_columns", 20,
                           "display.float_format", "{:.2f}".format):
        print(top[cols].to_string(index=False))

"""
Intrinsic value = average of the models that can be computed for a stock:
  1. Graham Number        sqrt(22.5 * EPS * BVPS)
  2. Graham formula       EPS * (8.5 + 2g) * 4.4 / AAA yield      (g in %)
  3. DCF (5 yrs)          FCF grown at g, 9% discount, 2.5% terminal, minus net debt

g = revenue CAGR (3-5 yr average), capped at 20% so one boom period can't be
extrapolated forever (no floor; the screener filters out negative growth).
Revenue growth is used instead of EPS growth because EPS growth explodes after
cyclical boom years.
A model is skipped when its inputs are missing or negative (e.g. negative FCF),
when it gives > 10x the share price (data error), and DCF is skipped for Financials.
Same settings as ../valuation.py.
"""
import math
import numpy as np
import pandas as pd

AAA_YIELD = 4.4
DISCOUNT_RATE = 0.09
TERMINAL_GROWTH = 0.025
G_MAX = 0.20                              # growth cap used in Graham formula + DCF
DCF_YEARS = 5


def _ok(*xs):
    return all(x is not None and not pd.isna(x) for x in xs)


def graham_number(eps, bvps):
    if not _ok(eps, bvps) or eps <= 0 or bvps <= 0:
        return np.nan
    return math.sqrt(22.5 * eps * bvps)


def graham_formula(eps, g, aaa=AAA_YIELD):
    if not _ok(eps, g) or eps <= 0:
        return np.nan
    v = eps * (8.5 + 2 * g * 100) * 4.4 / aaa
    return v if v > 0 else np.nan          # big revenue decline -> formula goes negative


def dcf(fcf, g, shares, net_debt, r=DISCOUNT_RATE, tg=TERMINAL_GROWTH, years=DCF_YEARS):
    if not _ok(fcf, shares) or fcf <= 0 or shares <= 0:
        return np.nan
    g = 0.05 if pd.isna(g) else g
    pv, cf = 0.0, fcf
    for t in range(1, years + 1):
        cf *= 1 + g
        pv += cf / (1 + r) ** t
    pv += cf * (1 + tg) / (r - tg) / (1 + r) ** years
    equity = pv - (0 if pd.isna(net_debt) else net_debt)
    return equity / shares if equity > 0 else np.nan


def add_intrinsic(df, max_mult=10.0):
    """Adds iv_graham_num, iv_graham, iv_dcf, iv (average), iv_upside. Needs columns
    eps, bvps, fcf, shares, net_debt, rev_cagr, price. Missing columns -> NaN."""
    df = df.copy()
    for c in ("eps", "bvps", "fcf", "shares", "net_debt", "price"):
        if c not in df:
            df[c] = np.nan
    g = df["rev_cagr"].clip(upper=G_MAX)    # 3-5 yr average, capped at 20%
    df["iv_graham_num"] = [graham_number(e, b) for e, b in zip(df.eps, df.bvps)]
    df["iv_graham"] = [graham_formula(e, gg) for e, gg in zip(df.eps, g)]
    df["iv_dcf"] = [dcf(f, gg, s, nd) for f, gg, s, nd
                    in zip(df.fcf, g, df.shares, df.net_debt)]
    # DCF on bank/insurer "free cash flow" is meaningless (deposits, float) -> skip
    if "sector" in df:
        df.loc[df["sector"] == "Financials", "iv_dcf"] = np.nan
    # sanity guard: a model saying > max_mult x the price is treated as unreliable
    # and dropped (10x = data error; 3x = stricter "cap" option in the GUI/CLI)
    for c in ("iv_graham_num", "iv_graham", "iv_dcf"):
        df.loc[df[c] > max_mult * df["price"], c] = np.nan
    df["iv"] = df[["iv_graham_num", "iv_graham", "iv_dcf"]].mean(axis=1, skipna=True)
    df["iv_upside"] = df["iv"] / df["price"] - 1
    return df

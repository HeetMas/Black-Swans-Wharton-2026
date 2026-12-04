"""
Point-in-time backtest of the composite screener.

On each rebalance date it rebuilds the scores using ONLY data available then
(SEC filings filed before that date + that day's price), picks the top N with
the same industry cap as the live screener, holds them equal-weight, and
tracks total return (dividends included) until the next rebalance / today.

CLI:  python backtest.py --years 3 --rebalance annual
      python backtest.py --start 2023-10-02 --rebalance none
"""
import os
import argparse
import datetime as dt

import numpy as np
import pandas as pd

from data import get_sp500_universe
from scoring import compute_scores, top_picks
import pit_data

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "backtest_output")
REBAL_MONTHS = {"none": None, "annual": 12, "semiannual": 6, "quarterly": 3}


def ensure_data(start, progress_cb=None, refresh=False):
    """Load cached facts/prices, download if missing (or refresh=True)."""
    log = progress_cb or (lambda i, n, msg: None)
    facts = None if refresh else pit_data.load_facts()
    if facts is not None and pit_data.REQUIRED_TAG not in set(facts["tag"].unique()):
        facts = None      # old cache without cash-flow tags -> re-download once
    if facts is None:
        pit_data.download_facts(lambda i, n, t: log(i, n, f"SEC filings {i}/{n} ({t})"))
        facts = pit_data.load_facts()
    uni = get_sp500_universe()
    prices = None if refresh else pit_data.load_prices()
    need_from = pd.Timestamp(start) - pd.Timedelta(days=10)
    if prices is None or prices["close"].index.min() > need_from \
            or prices["close"].index.max() < pd.Timestamp.today() - pd.Timedelta(days=5):
        prices = pit_data.download_prices(uni["ticker"].tolist(),
                                          start=(need_from - pd.Timedelta(days=120)).date(),
                                          progress_cb=log)
    return uni, pit_data.prepare_facts(facts), prices


def _perf(series, rf=0.04):
    r = series.pct_change().dropna()
    yrs = (series.index[-1] - series.index[0]).days / 365.25
    tot = series.iloc[-1] / series.iloc[0] - 1
    cagr = (1 + tot) ** (1 / yrs) - 1 if yrs > 0 else np.nan
    vol = r.std() * np.sqrt(252)
    sharpe = (cagr - rf) / vol if vol else np.nan
    dd = (series / series.cummax() - 1).min()
    return {"Total return": tot, "CAGR": cagr, "Volatility": vol,
            "Sharpe (rf 4%)": sharpe, "Max drawdown": dd}


def market_drops(curves, strat_col, bench_col="S&P 500 (SPY)", threshold=0.05):
    """
    Every S&P 500 drop of >= threshold from a prior high: when it peaked, bottomed,
    how far SPY fell, and what the strategy (and other series) did over the same window.
    """
    spy = curves[bench_col].dropna()
    rows, peak_d, peak_v, in_dd = [], spy.index[0], spy.iloc[0], False
    trough_d, trough_v = peak_d, peak_v

    def close_episode(end_d):
        r = {"Peak": peak_d.date(), "Bottom": trough_d.date(),
             "Recovered": end_d.date() if end_d is not None else "not yet",
             "Days": (trough_d - peak_d).days}
        for c in curves.columns:
            s = curves[c]
            r[c] = s.loc[trough_d] / s.loc[peak_d] - 1
        rows.append(r)

    for d, v in spy.items():
        if v >= peak_v:
            if in_dd:
                close_episode(d)
                in_dd = False
            peak_d, peak_v, trough_d, trough_v = d, v, d, v
        else:
            if v < trough_v:
                trough_d, trough_v = d, v
            if trough_v / peak_v - 1 <= -threshold:
                in_dd = True
    if in_dd:
        close_episode(None)
    out = pd.DataFrame(rows)
    if not out.empty:
        out["Strategy - SPY"] = out[strat_col] - out[bench_col]
    return out


def capture_stats(curves, strat_col, bench_col="S&P 500 (SPY)"):
    """Monthly up/down capture and beta vs the S&P 500."""
    m = curves[[strat_col, bench_col]].resample("ME").last().pct_change().dropna()
    s, b = m[strat_col], m[bench_col]
    up, dn = b > 0, b < 0
    beta = np.cov(s, b)[0, 1] / np.var(b, ddof=1) if len(m) > 2 else np.nan
    return {
        "Beta vs SPY": beta,
        "Up capture": s[up].mean() / b[up].mean() if up.any() else np.nan,
        "Down capture": s[dn].mean() / b[dn].mean() if dn.any() else np.nan,
        "SPY down months": int(dn.sum()),
        "Strategy beat SPY in down months": f"{int((s[dn] > b[dn]).sum())}/{int(dn.sum())}",
        "Worst month (strategy)": s.min(),
        "Worst month (SPY)": b.min(),
    }


def fmt_drops(dd):
    if dd is None or dd.empty:
        return "No S&P 500 drops of 5% or more in this period."
    t = dd.copy()
    for c in t.columns:
        if t[c].dtype == float:
            t[c] = t[c].map(lambda v: f"{v * 100:+.1f}%")
    return t.to_string(index=False)


def fmt_capture(c):
    lines = []
    for k, v in c.items():
        if isinstance(v, float):
            v = f"{v:.2f}" if k in ("Beta vs SPY", "Up capture", "Down capture") else f"{v * 100:+.1f}%"
        lines.append(f"  {k:<36}{v}")
    return "\n".join(lines)


def run_backtest(start, rebalance="annual", n=10, max_per_group=2,
                 cap_by="sub_industry", weights=None, min_coverage=4,
                 cost_bps=10, below_iv=True, margin=0.0, above_sma=True,
                 exclude_commodities=False, iv_max_mult=10.0, hold_until_iv=False,
                 require_pos_fcf=True, require_pos_growth=True, data=None, progress_cb=None):
    """hold_until_iv: at each rebalance, only sell holdings whose price is now at/above
    their (re-calculated) intrinsic value, and replace them with the cheapest stocks
    (biggest discount to intrinsic value) that pass all filters."""
    log = progress_cb or (lambda i, n_, msg: None)
    start = pd.Timestamp(start)
    uni, facts_by_tk, prices = data or ensure_data(start, progress_cb)
    adj = prices["adj"].ffill()
    adj = adj[adj.index >= start - pd.Timedelta(days=7)]
    days = adj.index[adj.index >= start]
    if len(days) < 5:
        raise ValueError("Not enough price history after start date")
    end = days[-1]

    # rebalance dates (first trading day on/after each scheduled date)
    step = REBAL_MONTHS[rebalance]
    sched = [start]
    while step:
        nxt = sched[-1] + pd.DateOffset(months=step)
        if nxt >= end:
            break
        sched.append(nxt)
    rebal_days = [days[days >= d][0] for d in sched]

    port_val = pd.Series(index=days, dtype=float)
    holdings_log, snaps, trades = [], [], []
    held_tickers = []
    value = 1.0
    prev_w = {}

    for k, d in enumerate(rebal_days):
        log(k + 1, len(rebal_days), f"Scoring as of {d.date()}")
        # score with info available the day BEFORE we trade (no look-ahead)
        snap = pit_data.snapshot(d - pd.Timedelta(days=1), uni, facts_by_tk, prices)
        scored = compute_scores(snap, weights, iv_max_mult=iv_max_mult)
        pick_kw = dict(max_per_group=max_per_group, cap_by=cap_by, min_coverage=min_coverage,
                       below_iv=below_iv, margin=margin, above_sma=above_sma,
                       exclude_commodities=exclude_commodities,
                       require_pos_fcf=require_pos_fcf,
                       require_pos_growth=require_pos_growth)
        seg_end = rebal_days[k + 1] if k + 1 < len(rebal_days) else end
        seg = adj.loc[d:seg_end]
        has_px = lambda t: t in seg.columns and not pd.isna(seg[t].iloc[0])
        action = {}

        if hold_until_iv and held_tickers:
            by_tk = scored.set_index("ticker")
            kept = []
            for t in held_tickers:
                r = by_tk.loc[t] if t in by_tk.index else None
                if r is None or not has_px(t):
                    reason = "no data"
                elif pd.isna(r["iv"]):
                    reason = "intrinsic value can't be calculated"
                elif r["price"] >= r["iv"]:
                    reason = f"price {r['price']:.2f} >= intrinsic value {r['iv']:.2f}"
                else:
                    kept.append(t)
                    continue
                trades.append({"date": d.date(), "ticker": t, "action": "SELL", "reason": reason})
            kept_rows = scored[scored["ticker"].isin(kept)]
            repl = top_picks(scored, n=max(n - len(kept), 0), sort_by="iv_upside",
                             exclude=kept, held=kept_rows, **pick_kw) if len(kept) < n else scored.iloc[0:0]
            for t in repl.get("ticker", []):
                trades.append({"date": d.date(), "ticker": t, "action": "BUY",
                               "reason": "cheapest vs intrinsic value"})
            picks = pd.concat([kept_rows, repl], ignore_index=True)
            action = {**{t: "held" for t in kept}, **{t: "bought" for t in repl.get("ticker", [])}}
        else:
            picks = top_picks(scored, n=n, **pick_kw)
            for t in picks.ticker:
                action[t] = "held" if t in prev_w else "bought"
                if t not in prev_w:
                    trades.append({"date": d.date(), "ticker": t, "action": "BUY", "reason": "top score"})
            for t in set(prev_w) - set(picks.ticker):
                trades.append({"date": d.date(), "ticker": t, "action": "SELL", "reason": "dropped out of top picks"})
        snaps.append(scored.assign(asof=d.date()))

        tick = [t for t in picks.ticker if has_px(t)]
        if hold_until_iv and held_tickers:
            kept_w = {t: prev_w.get(t, 0) for t in tick if action.get(t) == "held"}
            new_tk = [t for t in tick if action.get(t) != "held"]
            free = max(1 - sum(kept_w.values()), 0)
            new_w = dict(kept_w)
            for t in new_tk:
                new_w[t] = free / len(new_tk)
            tot = sum(new_w.values()) or 1
            new_w = {t: w / tot for t, w in new_w.items()}
        else:
            new_w = {t: 1 / len(tick) for t in tick}
        held_tickers = list(tick)
        # transaction costs on turnover
        turnover = sum(abs(new_w.get(t, 0) - prev_w.get(t, 0))
                       for t in set(new_w) | set(prev_w))
        value *= 1 - turnover * cost_bps / 1e4

        # buy & hold within the segment (weights drift)
        rel = seg[tick] / seg[tick].iloc[0]
        rel = rel.ffill().fillna(1.0)
        wvec = pd.Series(new_w)[tick]
        path = value * (rel * wvec).sum(axis=1)
        port_val.loc[path.index] = path.values
        value = path.iloc[-1]
        last = rel.iloc[-1] * wvec
        prev_w = (last / last.sum()).to_dict()

        for _, p in picks.iterrows():
            t = p.ticker
            ret = rel[t].iloc[-1] - 1 if t in rel else np.nan
            holdings_log.append({
                "rebalance_date": d.date(), "held_until": seg_end.date(),
                "ticker": t, "action": action.get(t, ""),
                "weight": new_w.get(t, np.nan), "name": p["name"], "industry": p.sub_industry,
                "sector": p.sector, "score": p.composite, "pe": p.pe,
                "ind_pe": p.ind_pe, "ps": p.ps, "rev_cagr": p.rev_cagr,
                "eps_cagr": p.eps_cagr, "de": p.de, "fy_used": p.get("fy_end"),
                "intrinsic_value": p.iv, "iv_graham_num": p.iv_graham_num,
                "iv_graham": p.iv_graham, "iv_dcf": p.iv_dcf,
                "upside_then": p.iv_upside,
                "sma50_then": p.get("sma50"),
                "entry_price": prices["close"].loc[:d, t].ffill().iloc[-1]
                if t in prices["close"] else np.nan,
                "return_incl_div": ret,
                # inputs behind the score / intrinsic value (shown in the app's stock details)
                **{k: p.get(k) for k in ("price", "eps", "bvps", "fcf", "shares", "net_debt",
                                         "ind_ps", "ind_de", "peer_group", "neg_earnings",
                                         "neg_equity", "rev_cagr_years", "eps_cagr_years",
                                         "s_pe", "s_ps", "s_rev", "s_eps", "s_de", "coverage")},
            })

    bench = pd.DataFrame({"Composite Top %d" % n: port_val.ffill()})
    for b, label in [("SPY", "S&P 500 (SPY)"), ("RSP", "Equal-wt S&P (RSP)")]:
        if b in adj:
            s = adj[b].loc[days]
            bench[label] = s / s.iloc[0]
    metrics = pd.DataFrame({c: _perf(bench[c].dropna()) for c in bench}).T
    strat = bench.columns[0]
    drops = market_drops(bench, strat) if "S&P 500 (SPY)" in bench else pd.DataFrame()
    capture = capture_stats(bench, strat) if "S&P 500 (SPY)" in bench else {}
    return {
        "curves": bench, "metrics": metrics, "drops": drops, "capture": capture,
        "holdings": pd.DataFrame(holdings_log), "trades": pd.DataFrame(trades),
        "snapshots": pd.concat(snaps, ignore_index=True),
        "start": days[0].date(), "end": end.date(), "rebalance": rebalance,
    }


def save_results(res, out_dir=OUT_DIR):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    os.makedirs(out_dir, exist_ok=True)
    res["curves"].to_csv(os.path.join(out_dir, "equity_curves.csv"))
    res["metrics"].to_csv(os.path.join(out_dir, "metrics.csv"))
    if res.get("drops") is not None:
        res["drops"].to_csv(os.path.join(out_dir, "market_drops.csv"), index=False)
    if res.get("capture"):
        pd.Series(res["capture"]).to_csv(os.path.join(out_dir, "capture_stats.csv"))
    res["holdings"].to_csv(os.path.join(out_dir, "holdings.csv"), index=False)
    if res.get("trades") is not None:
        res["trades"].to_csv(os.path.join(out_dir, "trades.csv"), index=False)
    res["snapshots"].to_csv(os.path.join(out_dir, "all_scores_by_date.csv"), index=False)
    fig = plot_curves(res, plt.figure(figsize=(11, 5.5)))
    fig.savefig(os.path.join(out_dir, "backtest.png"), dpi=130, bbox_inches="tight")
    plt.close(fig)
    return out_dir


def plot_curves(res, fig):
    ax = fig.add_subplot(111)
    styles = ["-", "--", ":", "-."]
    for i, c in enumerate(res["curves"].columns):
        s = res["curves"][c].dropna()
        ax.plot(s.index, (s - 1) * 100, styles[i % 4], lw=2.2 if i == 0 else 1.4, label=c)
    for d in res["holdings"]["rebalance_date"].unique()[1:]:
        ax.axvline(pd.Timestamp(d), color="grey", lw=0.8, alpha=0.5)
    ax.axhline(0, color="black", lw=0.6)
    ax.set_ylabel("Cumulative return (%)")
    ax.set_title(f"Point-in-time backtest  {res['start']} → {res['end']}  "
                 f"(rebalance: {res['rebalance']})")
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left")
    fig.tight_layout()
    return fig


def fmt_metrics(m):
    out = m.copy()
    for c in out.columns:
        out[c] = out[c].map(lambda v: f"{v:.2f}" if "Sharpe" in c else f"{v * 100:.1f}%")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", help="YYYY-MM-DD (default: --years ago)")
    ap.add_argument("--years", type=float, default=3)
    ap.add_argument("--rebalance", default="annual", choices=list(REBAL_MONTHS))
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--max-per-group", type=int, default=2)
    ap.add_argument("--cap-by", default="sub_industry", choices=["sub_industry", "sector"])
    ap.add_argument("--no-iv-filter", action="store_true",
                    help="don't require price < intrinsic value")
    ap.add_argument("--no-sma-filter", action="store_true",
                    help="don't require price > 50-day SMA")
    ap.add_argument("--mos", type=float, default=0.0,
                    help="margin of safety, e.g. 0.2 = price must be 20%% below IV")
    ap.add_argument("--no-commodities", action="store_true",
                    help="never buy metal/mining/energy/fertilizer stocks")
    ap.add_argument("--iv-cap", type=float, default=10.0,
                    help="drop any valuation model above this multiple of price (e.g. 3)")
    ap.add_argument("--hold-until-iv", action="store_true",
                    help="only sell when price >= intrinsic value; replace with cheapest stock")
    ap.add_argument("--allow-neg-fcf", action="store_true",
                    help="allow buying stocks with negative/missing free cash flow")
    ap.add_argument("--allow-neg-growth", action="store_true",
                    help="allow buying stocks whose revenue CAGR is negative")
    ap.add_argument("--refresh", action="store_true", help="re-download SEC + prices")
    a = ap.parse_args()
    start = a.start or (dt.date.today() - dt.timedelta(days=int(365.25 * a.years))).isoformat()

    def log(i, n, msg):
        print(f"\r  {msg:<60}", end="", flush=True)

    data = ensure_data(start, log, refresh=a.refresh)
    res = run_backtest(start, a.rebalance, a.n, a.max_per_group, a.cap_by,
                       below_iv=not a.no_iv_filter, margin=a.mos,
                       above_sma=not a.no_sma_filter,
                       exclude_commodities=a.no_commodities, iv_max_mult=a.iv_cap,
                       hold_until_iv=a.hold_until_iv,
                       require_pos_fcf=not a.allow_neg_fcf,
                       require_pos_growth=not a.allow_neg_growth,
                       data=data, progress_cb=log)
    print()
    out = save_results(res)
    pd.set_option("display.width", 200)
    print("\n=== Performance ===")
    print(fmt_metrics(res["metrics"]).to_string())
    print("\n=== When the S&P 500 fell 5%+ ===")
    print(fmt_drops(res["drops"]))
    print("\n=== Up/down capture (monthly) ===")
    print(fmt_capture(res["capture"]))
    h = res["holdings"].copy()
    h["return_incl_div"] = h["return_incl_div"].map(lambda v: f"{v * 100:+.1f}%")
    h["score"] = h["score"].round(1)
    print("\n=== Picks ===")
    h["intrinsic_value"] = h["intrinsic_value"].round(2)
    h["upside_then"] = h["upside_then"].map(lambda v: f"{v * 100:+.0f}%")
    print(h[["rebalance_date", "ticker", "name", "industry", "score", "entry_price",
             "intrinsic_value", "upside_then", "return_incl_div"]].to_string(index=False))
    print(f"\nSaved CSVs + chart to {out}")

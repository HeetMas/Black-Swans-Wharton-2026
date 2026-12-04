import sys, time, json, multiprocessing as mp
import pandas as pd
import backtest, pit_data
from data import get_sp500_universe
PARAMS = dict(rebalance="annual", cost_bps=0, n=15, max_per_group=3, cap_by="sector", min_coverage=4,
              below_iv=False, margin=0.20, above_sma=True, exclude_commodities=True,
              iv_max_mult=3.0, hold_until_iv=False, require_pos_fcf=True, require_pos_growth=True)
t0 = time.time()
UNI = get_sp500_universe()
FACTS = pit_data.prepare_facts(pit_data.load_facts())
PRICES = pit_data.load_prices()
print("data loaded", round(time.time() - t0), "s", len(UNI), flush=True)

def one(start):
    t = time.time()
    res = backtest.run_backtest(start, data=(UNI, FACTS, PRICES), **PARAMS)
    m = res["metrics"]
    c = res["curves"]
    out = {"start": start, "end": str(res["end"]),
           "cagr": m.loc[m.index[0], "CAGR"], "vol": m.loc[m.index[0], "Volatility"],
           "sharpe": m.loc[m.index[0], "Sharpe (rf 4%)"], "mdd": m.loc[m.index[0], "Max drawdown"],
           "total": m.loc[m.index[0], "Total return"],
           "spy_cagr": m.loc["S&P 500 (SPY)", "CAGR"], "spy_mdd": m.loc["S&P 500 (SPY)", "Max drawdown"],
           "secs": round(time.time() - t)}
    c.to_csv(f"equity_curve_{start}.csv")
    print(json.dumps(out), flush=True)
    return out

if __name__ == "__main__":
    starts = sys.argv[1:]
    ctx = mp.get_context("spawn" if sys.platform == "win32" else "fork")
    with ctx.Pool(2) as p:
        rows = p.map(one, starts)
    pd.DataFrame(rows).to_csv("backtest_summary_" + starts[0] + ".csv", index=False)

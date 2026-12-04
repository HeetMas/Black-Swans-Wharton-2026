"""Monte Carlo simulation behind the report's funding probabilities, facility
contributions and co-sponsor range (report Section 3, Tables 6 and 7, Figure 1).

Model, one path per simulation:
  * Laura invests $300,000 at the start of 2027 and $150,000 at the start of 2028.
  * Each year's stock return is lognormal: log(1 + r) ~ Normal(ln(1 + g), vol).
  * From 2029, if stocks reach 1.5x the reserve's current cost, the whole reserve
    is bought at once. Otherwise half is bought at the start of 2031 and the rest
    at the start of 2032. Bonds then earn the reserve yield.
  * At the start of 2033 the reserve ($408,278) is set aside; the surplus is split
    85% facility / 15% kept in stocks. If 85% falls short of the low end but the
    whole surplus does not, Laura tops up from the 15% buffer.

Run:  python monte_carlo.py      (prints every figure quoted in the report)
"""
import numpy as np
import config as C

R, Y = C.RESERVE_COST, C.RESERVE_YIELD


def simulate(g, vol=C.VOLATILITY, n=C.N_PATHS, seed=C.SEED, return_paths=False):
    """Total portfolio value at the start of 2033 (and optionally each year)."""
    rng = np.random.default_rng(seed)
    mu = np.log(1 + g)
    eq, bd = np.zeros(n), np.zeros(n)
    locked = np.zeros(n, bool)
    path = []
    for yr in range(2027, 2033):
        eq += C.CONTRIBUTIONS.get(yr, 0)
        pv = R / (1 + Y) ** (2033 - yr)                       # reserve cost this year
        if yr >= C.EARLY_LOCK_FROM:                           # early full purchase
            can = (~locked) & (eq >= pv * C.EARLY_LOCK_MULTIPLE)
            bd[can] += pv; eq[can] -= pv; locked |= can
        if yr == C.STAGED_YEARS[0]:                           # first half
            need = np.where(locked, 0, 0.5 * R / (1 + Y) ** (2033 - yr))
            mv = np.minimum(need, eq); eq -= mv; bd += mv
        if yr == C.STAGED_YEARS[1]:                           # remainder
            need = np.where(locked, 0, np.maximum(pv - bd, 0))
            mv = np.minimum(need, eq); eq -= mv; bd += mv; locked[:] = True
        path.append(eq + bd)
        eq *= np.exp(rng.normal(mu, vol, n))
        bd *= 1 + Y
    path.append(eq + bd)
    return np.array(path) if return_paths else eq + bd


def simulate_from_2031(value_2031, g=C.CASES["base"], vol=C.VOLATILITY, n=C.N_PATHS, seed=C.SEED):
    """Re-run only 2031-2032 from an actual start-of-2031 portfolio value (Table 7)."""
    rng = np.random.default_rng(seed)
    mu = np.log(1 + g)
    eq, bd = np.full(n, float(value_2031)), np.zeros(n)
    mv = 0.5 * R / (1 + Y) ** 2; eq -= mv; bd += mv
    eq *= np.exp(rng.normal(mu, vol, n)); bd *= 1 + Y
    need = np.maximum(R / (1 + Y) - bd, 0); mv = np.minimum(need, eq); eq -= mv; bd += mv
    eq *= np.exp(rng.normal(mu, vol, n)); bd *= 1 + Y
    return eq + bd


def value_at_2031(g, vol=C.VOLATILITY, n=C.N_PATHS, seed=C.SEED):
    """Portfolio value at the start of 2031, before any reserve purchase."""
    rng = np.random.default_rng(seed)
    mu = np.log(1 + g)
    eq = np.zeros(n)
    for yr in range(2027, 2031):
        eq += C.CONTRIBUTIONS.get(yr, 0)
        eq *= np.exp(rng.normal(mu, vol, n))
    return eq


def summarise(total):
    surplus = np.maximum(total - R, 0)
    facility = C.FACILITY_SHARE * surplus
    short = R - total[total < R]
    return {
        "funded": (total >= R).mean(),
        "total_p10_p50_p90": np.percentile(total, [10, 50, 90]),
        "facility_p10_p50_p90": np.percentile(facility, [10, 50, 90]),
        "kept_p50": np.median((1 - C.FACILITY_SHARE) * surplus),
        "p_low_end": (surplus >= C.LOW_END_TODAY).mean(),           # reached with top-up
        "p_above_high_end": (facility > C.HIGH_END_TODAY).mean(),
        "low_end_rule": np.percentile(surplus, C.RANGE_LOW_PCTL),
        "high_end_rule": np.percentile(facility, C.RANGE_HIGH_PCTL),
        "shortfall_median": np.median(short) if len(short) else 0.0,
        "shortfall_p90": np.percentile(short, 90) if len(short) else 0.0,
    }


def k(x):
    return f"${x/1000:,.0f}k"


if __name__ == "__main__":
    print(f"Reserve cost ${R:,.0f} at {Y:.2%}; {C.N_PATHS:,} paths, seed {C.SEED}\n")
    cases = {**{f"{n} ({g:.1%})": (g, C.VOLATILITY) for n, g in C.CASES.items()},
             "S&P 500 index (13.5%)": (C.SP500["return"], C.SP500["volatility"])}
    print("Table 6 - funding probability and facility contribution")
    for name, (g, v) in cases.items():
        s = summarise(simulate(g, v))
        f10, f50, f90 = s["facility_p10_p50_p90"]
        print(f"  {name:24s} funded {s['funded']:.1%} | facility 10th {k(f10)}, median {k(f50)}, "
              f"90th {k(f90)} | P(>= $255k) {s['p_low_end']:.1%} | P(> $600k) {s['p_above_high_end']:.1%}")
    fund = [summarise(simulate(g)).get("funded") for g in C.CASES.values()]
    print(f"  average funded probability of the three cases: {np.mean(fund):.1%}\n")

    b = summarise(simulate(C.CASES["base"]))
    t10, t50, t90 = b["total_p10_p50_p90"]
    print("Base case details")
    print(f"  portfolio before reserve (2033): 10th {k(t10)}, median {k(t50)}, 90th {k(t90)}")
    print(f"  median kept as 15% buffer: {k(b['kept_p50'])}")
    print(f"  co-sponsor rule today: low end {k(b['low_end_rule'])} (20th pct of surplus), "
          f"high end {k(b['high_end_rule'])} (80th pct of 85% of surplus)")
    print(f"  portfolio needed for $255k: ${R + C.LOW_END_TODAY:,.0f}")
    print(f"  shortfall paths: {1 - b['funded']:.1%}, median gap {k(b['shortfall_median'])}, "
          f"90th pct {k(b['shortfall_p90'])}\n")

    v31 = value_at_2031(C.CASES["base"])
    print(f"Median portfolio at the start of 2031 (base): {k(np.median(v31))}")
    print("Table 7 - range from an actual 2031 value (rounded to $5,000)")
    for v in (550_000, 650_000, 750_000, 900_000):
        s = summarise(simulate_from_2031(v))
        lo = round(s["low_end_rule"] / 5000) * 5000
        hi = round(s["high_end_rule"] / 5000) * 5000
        print(f"  ${v:,}: ${lo:,.0f} - ${hi:,.0f}")

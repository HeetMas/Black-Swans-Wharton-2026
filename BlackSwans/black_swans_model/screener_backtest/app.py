"""
S&P 500 Composite Score - desktop GUI (Tkinter, no extra install needed).

Defaults match the settings used in our Final Report: top 15, at most 3 per sector,
exclude commodity stocks, positive FCF and revenue growth, above the 50-day SMA,
no intrinsic-value filter. Weights: P/E 25, P/S 15, revenue CAGR 20, EPS CAGR 20, D/E 20.

Run:  python app.py
"""
import threading
import queue
import datetime as dt
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import pandas as pd

from data import load_cache, fetch_all
from scoring import compute_scores, top_picks, DEFAULT_WEIGHTS, FACTOR_LABELS


def fmt_pct(x):
    return "" if pd.isna(x) else f"{x * 100:.1f}%"


def fmt_num(x, d=2):
    return "" if pd.isna(x) else f"{x:,.{d}f}"


def fmt_cap(x):
    if pd.isna(x):
        return ""
    return f"${x / 1e12:.2f}T" if x >= 1e12 else f"${x / 1e9:.1f}B"


def fmt_money(x):
    if x is None or pd.isna(x):
        return "n/a"
    sign, a = ("-" if x < 0 else ""), abs(x)
    if a >= 1e12:
        return f"{sign}${a / 1e12:,.2f}T"
    if a >= 1e9:
        return f"{sign}${a / 1e9:,.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:,.1f}M"
    return f"{sign}${a:,.0f}"


def _val(d, k):
    v = d.get(k)
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    return v


def stock_report(row, iv_max_mult=10.0, margin=0.0):
    """Full text breakdown of one stock: factors, inputs and every intrinsic value model.
    Works for rows from the screener tables and from backtest holdings."""
    import intrinsic as ivm
    d = row.to_dict() if hasattr(row, "to_dict") else dict(row)
    for a, b in {"industry": "sub_industry", "score": "composite", "intrinsic_value": "iv",
                 "upside_then": "iv_upside", "sma50_then": "sma50"}.items():
        if _val(d, b) is None and _val(d, a) is not None:
            d[b] = d[a]
    if _val(d, "price") is None:
        d["price"] = _val(d, "entry_price")
    v = lambda k: _val(d, k)
    n = lambda k, dd=2: fmt_num(v(k), dd) if v(k) is not None else "n/a"
    p = lambda k: fmt_pct(v(k)) if v(k) is not None else "n/a"
    price = v("price")
    L = []

    # ---- header
    L.append(f"{v('ticker')}  -  {v('name') or ''}")
    L.append(f"{v('sector') or ''} / {v('sub_industry') or ''}"
             + (f"   (compared against: {v('peer_group')})" if v("peer_group") else ""))
    if v("rebalance_date"):
        r = v("return_incl_div")
        L.append(f"Backtest: held {v('rebalance_date')} -> {v('held_until')}"
                 + (f", return {r * 100:+.1f}% incl. dividends" if r is not None else "")
                 + (f", weight {v('weight') * 100:.1f}%" if v("weight") is not None else ""))
    if v("composite") is not None:
        L.append(f"Composite score {v('composite'):.1f}"
                 + (f"   (factors with data: {int(v('coverage'))}/5)" if v("coverage") is not None else ""))
    if v("fy_used") or v("fy_end"):
        L.append(f"Financials from fiscal year ending {v('fy_used') or v('fy_end')}")

    # ---- factors
    L.append("")
    L.append("FACTORS                    value     industry    score (0-100)")
    sc = lambda k: f"{v(k):6.1f}" if v(k) is not None else "   n/a"
    L.append(f"  P/E                   {n('pe'):>9}   {n('ind_pe'):>9}     {sc('s_pe')}"
             + ("   negative earnings" if v("neg_earnings") else ""))
    L.append(f"  P/S                   {n('ps'):>9}   {n('ind_ps'):>9}     {sc('s_ps')}")
    ry = f" ({int(v('rev_cagr_years'))}y)" if v("rev_cagr_years") is not None else ""
    ey = f" ({int(v('eps_cagr_years'))}y)" if v("eps_cagr_years") is not None else ""
    L.append(f"  Revenue CAGR{ry:<6}   {p('rev_cagr'):>9}               {sc('s_rev')}")
    L.append(f"  EPS CAGR{ey:<10}   {p('eps_cagr'):>9}               {sc('s_eps')}")
    L.append(f"  Debt / Equity         {n('de'):>9}   {n('ind_de'):>9}     {sc('s_de')}"
             + ("   negative equity" if v("neg_equity") else ""))

    # ---- inputs
    eps, bvps, fcf, shares, nd = v("eps"), v("bvps"), v("fcf"), v("shares"), v("net_debt")
    rc = v("rev_cagr")
    g = None if rc is None else min(rc, ivm.G_MAX)   # 3-5 yr revenue CAGR, capped at 20%
    have_inputs = any(x is not None for x in (eps, bvps, fcf, shares))
    L.append("")
    L.append("INPUTS")
    L.append(f"  Price {n('price')}    EPS {n('eps')}    Book value/share {n('bvps')}")
    L.append(f"  Free cash flow {fmt_money(fcf)}    Shares {fmt_money(shares).lstrip('$')}"
             f"    Net debt {fmt_money(nd)}")
    if g is not None:
        yrs = f" over {int(v('rev_cagr_years'))} yrs" if v("rev_cagr_years") is not None else ""
        L.append(f"  Growth used g = {g * 100:.1f}%  (revenue CAGR {rc * 100:.1f}%{yrs}"
                 + (f", capped at {ivm.G_MAX * 100:.0f}%)" if rc > ivm.G_MAX else ")"))
    if rc is not None and rc <= 0:
        L.append("  ** Revenue is shrinking - fails the positive-growth filter **")
    if fcf is not None and fcf <= 0 and v("sector") != "Financials":
        L.append("  ** Free cash flow is negative - fails the positive-FCF filter **")
    if not have_inputs:
        L.append("  (inputs not saved in this backtest - re-run the backtest to see them)")

    # ---- intrinsic value models
    L.append("")
    L.append("INTRINSIC VALUE")

    def status(key, raw, why_missing):
        """final value used, and a note if it was dropped"""
        used = v(key)
        if raw is None or pd.isna(raw):
            return used, f"not used: {why_missing}"
        if price and raw > iv_max_mult * price:
            return None, f"dropped: {raw:,.2f} is more than {iv_max_mult:g}x the price"
        return used if used is not None else raw, ""

    # 1) Graham number
    L.append("  1) Graham Number = sqrt(22.5 x EPS x book value per share)")
    if have_inputs:
        raw = ivm.graham_number(eps, bvps)
        used, note = status("iv_graham_num", raw,
                            "EPS or book value missing/negative")
        if not pd.isna(raw):
            L.append(f"       = sqrt(22.5 x {eps:.2f} x {bvps:.2f}) = {raw:,.2f}")
        L.append(f"       -> {fmt_num(used) if used is not None else '-'}   {note}")
    else:
        L.append(f"       -> {n('iv_graham_num')}")

    # 2) Graham formula
    L.append(f"  2) Graham formula = EPS x (8.5 + 2g) x 4.4 / AAA yield ({ivm.AAA_YIELD}%)")
    if have_inputs:
        raw = ivm.graham_formula(eps, g)
        used, note = status("iv_graham", raw,
                            "EPS missing/negative, no growth rate, or result below zero")
        if not pd.isna(raw):
            L.append(f"       = {eps:.2f} x (8.5 + 2 x {g * 100:.1f}) x 4.4 / {ivm.AAA_YIELD}"
                     f" = {raw:,.2f}")
        L.append(f"       -> {fmt_num(used) if used is not None else '-'}   {note}")
    else:
        L.append(f"       -> {n('iv_graham')}")

    # 3) DCF
    r_, tg, yrs = ivm.DISCOUNT_RATE, ivm.TERMINAL_GROWTH, ivm.DCF_YEARS
    L.append(f"  3) DCF: {yrs} years of FCF growing at g, {r_ * 100:.0f}% discount rate, "
             f"{tg * 100:.1f}% terminal growth, minus net debt")
    if have_inputs:
        raw = ivm.dcf(fcf, g, shares, nd)
        if v("sector") == "Financials":
            used, note = None, "not used: DCF is skipped for Financials (FCF is not meaningful)"
        else:
            used, note = status("iv_dcf", raw, "FCF missing/negative, or debt larger than value")
        if fcf is not None and shares and fcf > 0:
            gg = 0.05 if g is None else g
            L.append(f"       Year   FCF            present value")
            cf, pv_sum = fcf, 0.0
            for t in range(1, yrs + 1):
                cf *= 1 + gg
                pv = cf / (1 + r_) ** t
                pv_sum += pv
                L.append(f"       {t:>4}   {fmt_money(cf):>12}   {fmt_money(pv):>12}")
            tv = cf * (1 + tg) / (r_ - tg)
            tv_pv = tv / (1 + r_) ** yrs
            ev = pv_sum + tv_pv
            eq = ev - (nd or 0)
            L.append(f"       Terminal value {fmt_money(tv)}  -> present value {fmt_money(tv_pv)}")
            L.append(f"       Enterprise value {fmt_money(ev)} - net debt {fmt_money(nd or 0)}"
                     f" = equity {fmt_money(eq)}")
            L.append(f"       / {fmt_money(shares).lstrip('$')} shares = "
                     + (f"{eq / shares:,.2f} per share" if eq > 0 else "negative (not used)"))
        L.append(f"       -> {fmt_num(used) if used is not None else '-'}   {note}")
    else:
        L.append(f"       -> {n('iv_dcf')}")

    iv = v("iv")
    L.append("")
    if iv is not None:
        up = iv / price - 1 if price else None
        L.append(f"  Intrinsic value (average of models used) = {iv:,.2f}")
        if price:
            L.append(f"  Price {price:,.2f}  ->  {'upside' if up >= 0 else 'overvalued by'} "
                     f"{abs(up) * 100:.1f}%")
        if margin:
            buy = iv * (1 - margin)
            L.append(f"  Buy below (with {margin * 100:.0f}% margin of safety): {buy:,.2f}  -> "
                     + ("PASSES" if price and price < buy else "does not pass"))
    else:
        L.append("  Intrinsic value: can't be calculated (no model had usable data)")

    sma = v("sma50")
    if sma is not None and price:
        L.append(f"  50-day SMA {sma:,.2f}  -> price is "
                 + ("ABOVE (trend up)" if price > sma else "BELOW (trend down)"))
    return "\n".join(L)


COLUMNS = [
    # (key, heading, width, formatter)
    ("rank", "#", 40, lambda x: f"{int(x)}"),
    ("ticker", "Ticker", 65, str),
    ("name", "Company", 190, str),
    ("sub_industry", "Industry", 200, str),
    ("composite", "Score", 60, lambda x: fmt_num(x, 1)),
    ("pe", "P/E", 60, fmt_num),
    ("ind_pe", "Ind P/E", 65, fmt_num),
    ("ps", "P/S", 55, fmt_num),
    ("ind_ps", "Ind P/S", 65, fmt_num),
    ("rev_cagr", "Rev CAGR", 75, fmt_pct),
    ("eps_cagr", "EPS CAGR", 75, fmt_pct),
    ("de", "D/E", 55, fmt_num),
    ("ind_de", "Ind D/E", 65, fmt_num),
    ("price", "Price", 70, fmt_num),
    ("iv", "Intrinsic $", 80, fmt_num),
    ("iv_upside", "Upside", 65, fmt_pct),
    ("sma50", "50d SMA", 70, fmt_num),
    ("market_cap", "Mkt Cap", 75, fmt_cap),
]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("S&P 500 Composite Stock Screener")
        self.geometry("1350x720")
        self.minsize(1000, 560)
        self.raw = None
        self.scored = None
        self.picks = None
        self.q = queue.Queue()
        self._build()
        self.after(100, self._startup)

    # ------------------------------------------------------------ layout
    def _build(self):
        ttk.Style(self).configure("Treeview", rowheight=24)
        side = ttk.Frame(self, padding=10)
        side.pack(side="left", fill="y")
        main = ttk.Frame(self, padding=(0, 10, 10, 10))
        main.pack(side="left", fill="both", expand=True)

        # weights
        wf = ttk.LabelFrame(side, text="Factor weights", padding=8)
        wf.pack(fill="x")
        self.w_vars = {}
        self.w_labels = {}
        for k, label in FACTOR_LABELS.items():
            ttk.Label(wf, text=label).pack(anchor="w")
            row = ttk.Frame(wf)
            row.pack(fill="x", pady=(0, 6))
            v = tk.IntVar(value=DEFAULT_WEIGHTS[k])
            val = ttk.Label(row, width=3, text=str(v.get()))
            s = ttk.Scale(row, from_=0, to=50, variable=v, length=160,
                          command=lambda _x, v=v, val=val: val.config(text=str(int(float(v.get())))))
            s.bind("<ButtonRelease-1>", lambda e: self.recompute())
            s.pack(side="left")
            val.pack(side="left", padx=4)
            self.w_vars[k] = v
            self.w_labels[k] = val
        ttk.Button(wf, text="Reset weights", command=self._reset_weights).pack(fill="x")

        # selection rules
        sf = ttk.LabelFrame(side, text="Selection", padding=8)
        sf.pack(fill="x", pady=10)
        self.n_var = tk.IntVar(value=15)
        self.cap_var = tk.IntVar(value=3)
        self.capby_var = tk.StringVar(value="Sector")
        self.cov_var = tk.IntVar(value=4)
        for label, var, lo, hi in [("Show top N", self.n_var, 5, 50),
                                    ("Max per group", self.cap_var, 1, 5),
                                    ("Min factors with data", self.cov_var, 1, 5)]:
            r = ttk.Frame(sf)
            r.pack(fill="x", pady=2)
            ttk.Label(r, text=label).pack(side="left")
            ttk.Spinbox(r, from_=lo, to=hi, textvariable=var, width=4,
                        command=self.recompute).pack(side="right")
        self.iv_var = tk.BooleanVar(value=False)
        self.mos_var = tk.IntVar(value=0)
        ttk.Checkbutton(sf, text="Only buy below intrinsic value", variable=self.iv_var,
                        command=self.recompute).pack(anchor="w", pady=(4, 0))
        self.nocom_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="Exclude commodity / metal stocks", variable=self.nocom_var,
                        command=self.recompute).pack(anchor="w")
        self.ivcap_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="Cap intrinsic value at 3x price", variable=self.ivcap_var,
                        command=self.recompute).pack(anchor="w")
        self.fcf_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="Only buy positive free cash flow", variable=self.fcf_var,
                        command=self.recompute).pack(anchor="w")
        self.growth_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="Only buy positive revenue growth", variable=self.growth_var,
                        command=self.recompute).pack(anchor="w")
        self.sma_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sf, text="Only buy above 50-day SMA", variable=self.sma_var,
                        command=self.recompute).pack(anchor="w")
        r = ttk.Frame(sf)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text="Margin of safety %").pack(side="left")
        ttk.Spinbox(r, from_=0, to=60, increment=5, textvariable=self.mos_var, width=4,
                    command=self.recompute).pack(side="right")
        r = ttk.Frame(sf)
        r.pack(fill="x", pady=2)
        ttk.Label(r, text="Group by").pack(side="left")
        cb = ttk.Combobox(r, textvariable=self.capby_var, width=9, state="readonly",
                          values=["Industry", "Sector"])
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda e: self.recompute())

        # actions
        af = ttk.LabelFrame(side, text="Data", padding=8)
        af.pack(fill="x")
        self.refresh_btn = ttk.Button(af, text="Download fresh data", command=self.refresh)
        self.refresh_btn.pack(fill="x", pady=2)
        ttk.Button(af, text="Export results to CSV", command=self.export).pack(fill="x", pady=2)
        self.prog = ttk.Progressbar(af, length=180, mode="determinate")
        self.prog.pack(fill="x", pady=(8, 2))
        self.status = ttk.Label(af, text="", wraplength=190, foreground="#555")
        self.status.pack(fill="x")

        # tabs
        nb = ttk.Notebook(main)
        nb.pack(fill="both", expand=True)
        self.tree_top = self._make_tree(nb)
        self.tree_all = self._make_tree(nb)
        nb.add(self.tree_top.master, text="  Top picks  ")
        nb.add(self.tree_all.master, text="  All S&P 500  ")
        nb.add(self._build_backtest_tab(nb), text="  Backtest  ")

        df_ = ttk.Frame(main)
        df_.pack(fill="x", pady=(8, 0))
        self.detail = tk.Text(df_, height=12, wrap="none", font=("Consolas", 10),
                              relief="flat", background=self.cget("background"))
        dys = ttk.Scrollbar(df_, orient="vertical", command=self.detail.yview)
        dxs = ttk.Scrollbar(df_, orient="horizontal", command=self.detail.xview)
        self.detail.configure(yscrollcommand=dys.set, xscrollcommand=dxs.set)
        dxs.pack(side="bottom", fill="x")
        dys.pack(side="right", fill="y")
        self.detail.pack(side="left", fill="x", expand=True)
        self.detail.insert("1.0", "Click a stock to see its full breakdown "
                                  "(double-click opens it in its own window).")
        self.detail.config(state="disabled")

    def _make_tree(self, parent):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=[c[0] for c in COLUMNS], show="headings")
        for key, head, width, _ in COLUMNS:
            tree.heading(key, text=head, command=lambda k=key, t=tree: self._sort(t, k))
            tree.column(key, width=width, anchor="w" if key in ("name", "sub_industry", "ticker") else "e")
        ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        tree.bind("<<TreeviewSelect>>", lambda e, t=tree: self._show_detail(t))
        tree.bind("<Double-1>", lambda e, t=tree: self._show_detail(t, popup=True))
        tree._df = None
        tree._sort_desc = {}
        return tree

    # ------------------------------------------------------------ logic
    def _startup(self):
        self.raw = load_cache()
        if self.raw is not None and ("fcf" not in self.raw.columns
                                     or "sma50" not in self.raw.columns):
            if messagebox.askyesno("Data update needed",
                                   "Intrinsic value needs extra data (FCF, book value, net debt).\n"
                                   "Re-download S&P 500 data now? (5-10 minutes)"):
                self.refresh()
                return
        if self.raw is None:
            if messagebox.askyesno("No data yet",
                                   "No cached data found.\nDownload S&P 500 data now? "
                                   "(takes about 5-10 minutes)"):
                self.refresh()
            return
        ts = self.raw["fetched_at"].iloc[0] if "fetched_at" in self.raw else "?"
        self.status.config(text=f"Loaded cached data from {ts}")
        self.recompute()

    def _weights(self):
        return {k: int(float(v.get())) for k, v in self.w_vars.items()}

    def _iv_mult(self):
        return 3.0 if self.ivcap_var.get() else 10.0

    def _reset_weights(self):
        for k, v in self.w_vars.items():
            v.set(DEFAULT_WEIGHTS[k])
            self.w_labels[k].config(text=str(DEFAULT_WEIGHTS[k]))
        self.recompute()

    def recompute(self):
        if self.raw is None:
            return
        try:
            self.scored = compute_scores(self.raw, self._weights(), iv_max_mult=self._iv_mult())
            cap_by = "sub_industry" if self.capby_var.get() == "Industry" else "sector"
            self.picks = top_picks(self.scored, n=int(self.n_var.get()),
                                   max_per_group=int(self.cap_var.get()),
                                   cap_by=cap_by, min_coverage=int(self.cov_var.get()),
                                   below_iv=self.iv_var.get(),
                                   margin=int(self.mos_var.get()) / 100,
                                   above_sma=self.sma_var.get(),
                                   exclude_commodities=self.nocom_var.get(),
                                   require_pos_fcf=self.fcf_var.get(),
                                   require_pos_growth=self.growth_var.get())
        except Exception as e:
            messagebox.showerror("Scoring error", str(e))
            return
        self._fill(self.tree_top, self.picks)
        self._fill(self.tree_all, self.scored)

    def _fill(self, tree, df):
        tree._df = df
        tree.delete(*tree.get_children())
        for i, row in df.iterrows():
            vals = [f(row.get(k)) if not (k in ("name", "sub_industry") and pd.isna(row.get(k)))
                    else "" for k, _, _, f in COLUMNS]
            tree.insert("", "end", iid=str(i), values=vals)

    def _sort(self, tree, key):
        if tree._df is None:
            return
        desc = not tree._sort_desc.get(key, key in ("composite", "rev_cagr", "eps_cagr", "market_cap"))
        tree._sort_desc[key] = desc
        self._fill(tree, tree._df.sort_values(key, ascending=not desc,
                                              na_position="last").reset_index(drop=True))

    def _show_detail(self, tree, popup=False):
        sel = tree.selection()
        if not sel or tree._df is None:
            return
        r = tree._df.loc[int(sel[0])]
        try:
            text = stock_report(r, iv_max_mult=self._iv_mult(),
                                margin=int(self.mos_var.get()) / 100)
        except Exception as e:
            text = f"Couldn't build the breakdown for this stock: {e}"
        self.detail.config(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.config(state="disabled")
        if popup:
            self._popup(f"{r.get('ticker', '')} - details", text)

    def _popup(self, title, text):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("820x640")
        t = tk.Text(win, wrap="none", font=("Consolas", 10), padx=10, pady=8)
        ys = ttk.Scrollbar(win, orient="vertical", command=t.yview)
        xs = ttk.Scrollbar(win, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        xs.pack(side="bottom", fill="x")
        ys.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        t.insert("1.0", text)
        t.config(state="disabled")

    # ------------------------------------------------------------ download
    def refresh(self):
        self.refresh_btn.config(state="disabled")
        self.status.config(text="Fetching S&P 500 list...")

        def work():
            try:
                data = fetch_all(lambda i, n, t: self.q.put(("prog", i, n, t)))
                self.q.put(("done", data))
            except Exception as e:
                self.q.put(("err", str(e)))

        threading.Thread(target=work, daemon=True).start()
        self.after(200, self._poll)

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "prog":
                    _, i, n, t = msg
                    self.prog.config(maximum=n, value=i)
                    self.status.config(text=t if " " in str(t) else f"Downloading {i}/{n}  ({t})")
                elif msg[0] == "bt_done":
                    self.bt_btn.config(state="normal")
                    self.status.config(text="Backtest done. Saved to backtest_output folder")
                    self._show_bt(msg[1])
                    return
                elif msg[0] == "bt_err":
                    self.bt_btn.config(state="normal")
                    self.status.config(text="Backtest failed")
                    messagebox.showerror("Backtest failed", msg[1])
                    return
                elif msg[0] == "done":
                    self.raw = msg[1]
                    bad = (self.raw["error"].fillna("") != "").sum()
                    self.status.config(text=f"Done. {len(self.raw) - bad} stocks loaded"
                                            + (f", {bad} failed" if bad else ""))
                    self.refresh_btn.config(state="normal")
                    self.recompute()
                    return
                elif msg[0] == "err":
                    self.status.config(text="Download failed")
                    self.refresh_btn.config(state="normal")
                    messagebox.showerror("Download failed", msg[1])
                    return
        except queue.Empty:
            pass
        self.after(200, self._poll)

    def export(self):
        if self.scored is None:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv",
                                            initialfile="composite_scores.csv")
        if path:
            self.scored.to_csv(path, index=False)
            if self.picks is not None:
                self.picks.to_csv(path.replace(".csv", "_top.csv"), index=False)
            self.status.config(text=f"Saved to {path}")


    # ------------------------------------------------------------ backtest tab
    def _build_backtest_tab(self, parent):
        f = ttk.Frame(parent, padding=8)
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Label(bar, text="Start date").pack(side="left")
        default_start = (dt.date.today() - dt.timedelta(days=int(365.25 * 3))).isoformat()
        self.bt_start = tk.StringVar(value=default_start)
        ttk.Entry(bar, textvariable=self.bt_start, width=11).pack(side="left", padx=(4, 12))
        ttk.Label(bar, text="Rebalance").pack(side="left")
        self.bt_rebal = tk.StringVar(value="annual")
        ttk.Combobox(bar, textvariable=self.bt_rebal, width=10, state="readonly",
                     values=["none", "annual", "semiannual", "quarterly"]).pack(side="left", padx=(4, 12))
        self.bt_btn = ttk.Button(bar, text="Run backtest", command=self.run_bt)
        self.bt_btn.pack(side="left")
        self.bt_hold = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Only sell above intrinsic value (replace with cheapest)",
                        variable=self.bt_hold).pack(side="left", padx=(12, 0))
        self.bt_refresh = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Re-download data", variable=self.bt_refresh).pack(side="left", padx=8)
        ttk.Label(bar, text="(uses the weights & selection rules on the left)",
                  foreground="#777").pack(side="left", padx=8)

        pan = ttk.PanedWindow(f, orient="vertical")
        pan.pack(fill="both", expand=True, pady=(8, 0))
        self.bt_chart = ttk.Frame(pan, height=300)
        low = ttk.Frame(pan)
        pan.add(self.bt_chart, weight=3)
        pan.add(low, weight=2)
        self.bt_metrics = tk.Text(low, height=16, font=("Consolas", 10), relief="flat",
                                  background=self.cget("background"))
        self.bt_metrics.pack(fill="x")
        cols = [("rebalance_date", "Bought", 85), ("held_until", "Held until", 85),
                ("ticker", "Ticker", 60), ("name", "Company", 180), ("industry", "Industry", 190),
                ("score", "Score", 55), ("pe", "P/E then", 65), ("rev_cagr", "Rev CAGR", 70),
                ("eps_cagr", "EPS CAGR", 70), ("entry_price", "Entry $", 70),
                ("intrinsic_value", "IV then", 70), ("upside_then", "Upside then", 80),
                ("return_incl_div", "Return", 70)]
        tf = ttk.Frame(low)
        tf.pack(fill="both", expand=True)
        self.bt_tree = ttk.Treeview(tf, columns=[c[0] for c in cols], show="headings", height=8)
        for k, h, w in cols:
            self.bt_tree.heading(k, text=h)
            self.bt_tree.column(k, width=w, anchor="w" if k in ("name", "industry", "ticker") else "e")
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.bt_tree.yview)
        self.bt_tree.configure(yscrollcommand=ys.set)
        self.bt_tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        self.bt_tree.tag_configure("up", foreground="#0a7a2f")
        self.bt_tree.tag_configure("down", foreground="#b3261e")
        self.bt_tree._df = None
        self.bt_tree.bind("<<TreeviewSelect>>", lambda e: self._show_detail(self.bt_tree))
        self.bt_tree.bind("<Double-1>", lambda e: self._show_detail(self.bt_tree, popup=True))
        self.bt_data = None
        self.after(300, self._load_last_holdings)
        return f

    def _load_last_holdings(self):
        """Show the holdings from the last saved backtest so they can be clicked right away."""
        import os
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "backtest_output", "holdings.csv")
        if os.path.exists(path) and self.bt_tree._df is None:
            try:
                self._fill_bt_holdings(pd.read_csv(path))
            except Exception:
                pass

    def _fill_bt_holdings(self, hold):
        hold = hold.reset_index(drop=True)
        self.bt_tree._df = hold
        self.bt_tree.delete(*self.bt_tree.get_children())
        for i, h in hold.iterrows():
            r = h["return_incl_div"]
            self.bt_tree.insert("", "end", iid=str(i),
                                tags=("up" if pd.notna(r) and r >= 0 else "down",), values=[
                h.rebalance_date, h.held_until, h.ticker, h["name"], h.industry,
                f"{h.score:.1f}", fmt_num(h.pe), fmt_pct(h.rev_cagr), fmt_pct(h.eps_cagr),
                fmt_num(h.entry_price), fmt_num(h.intrinsic_value), fmt_pct(h.upside_then),
                f"{r * 100:+.1f}%" if pd.notna(r) else ""])

    def run_bt(self):
        try:
            start = pd.Timestamp(self.bt_start.get())
        except Exception:
            messagebox.showerror("Bad date", "Use YYYY-MM-DD")
            return
        import backtest
        params = dict(rebalance=self.bt_rebal.get(), n=int(self.n_var.get()),
                      max_per_group=int(self.cap_var.get()),
                      cap_by="sub_industry" if self.capby_var.get() == "Industry" else "sector",
                      weights=self._weights(), min_coverage=int(self.cov_var.get()),
                      below_iv=self.iv_var.get(), margin=int(self.mos_var.get()) / 100,
                      above_sma=self.sma_var.get(),
                      exclude_commodities=self.nocom_var.get(), iv_max_mult=self._iv_mult(),
                      hold_until_iv=self.bt_hold.get(),
                      require_pos_fcf=self.fcf_var.get(),
                      require_pos_growth=self.growth_var.get())
        refresh = self.bt_refresh.get()
        self.bt_btn.config(state="disabled")
        cb = lambda i, n, msg: self.q.put(("prog", i, n, msg))

        def work():
            try:
                # reload if nothing cached, user asked, or cached prices don't go back far enough
                too_short = (self.bt_data is not None and
                             self.bt_data[2]["close"].index.min() > start - pd.Timedelta(days=10))
                if self.bt_data is None or refresh or too_short:
                    self.bt_data = backtest.ensure_data(start, cb, refresh=refresh)
                res = backtest.run_backtest(start, data=self.bt_data, progress_cb=cb, **params)
                backtest.save_results(res)
                self.q.put(("bt_done", res))
            except Exception as e:
                import traceback
                self.q.put(("bt_err", f"{e}\n\n{traceback.format_exc()[-800:]}"))

        threading.Thread(target=work, daemon=True).start()
        self.after(200, self._poll)

    def _show_bt(self, res):
        import backtest
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        for w in self.bt_chart.winfo_children():
            w.destroy()
        fig = backtest.plot_curves(res, Figure(figsize=(9, 3.6), dpi=96))
        FigureCanvasTkAgg(fig, master=self.bt_chart).get_tk_widget().pack(fill="both", expand=True)
        self.bt_metrics.config(state="normal")
        self.bt_metrics.delete("1.0", "end")
        self.bt_metrics.insert("1.0", backtest.fmt_metrics(res["metrics"]).to_string()
                               + "\n\nWhen the S&P 500 fell 5%+ (peak -> bottom):\n"
                               + backtest.fmt_drops(res.get("drops"))
                               + "\n\nUp/down capture (monthly):\n"
                               + backtest.fmt_capture(res.get("capture", {})))
        self.bt_metrics.config(state="disabled")
        self._fill_bt_holdings(res["holdings"])


if __name__ == "__main__":
    App().mainloop()

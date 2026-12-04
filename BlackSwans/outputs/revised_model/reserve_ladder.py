"""Operating Reserve: cash-flow-matched Treasury ladder (report Table 5).

Each $50,000 payment (Jan 1, 2034-2042) is covered by the principal and final
coupons of the Treasury maturing before it, plus the coupons that all longer
Treasuries pay in the year before. Face amounts are solved from 2042 backward.
Bonds are priced at the start of 2033 at today's yield for their remaining term.
The 2033 payment is held in cash.

Run:  python reserve_ladder.py
"""
import datetime as dt
import numpy as np
import config as C

VAL = dt.date(2033, 1, 1)


def years(a, b=VAL):
    return (a - b).days / 365.25


def curve(t, shift=0.0):
    ts, ys = zip(*sorted(C.YIELD_CURVE.items()))
    return np.interp(t, ts, ys) / 100 + shift


def cashflows(coupon, maturity):
    """Semiannual cash flows per $100 face after VAL, last one includes principal."""
    out, d = [], maturity
    while d > VAL:
        out.append((d, coupon / 2))
        m, y = d.month - 6, d.year
        if m <= 0:
            m, y = m + 12, y - 1
        d = dt.date(y, m, 15)
    out.sort()
    out[-1] = (out[-1][0], out[-1][1] + 100)
    return out


def build(shift=0.0, bill=C.BILL_RATE):
    bonds = {p: (c, dt.date.fromisoformat(m)) for p, (c, m) in C.LADDER.items()}

    def cash_for(payment_year, c, m):  # per $1 face, grown at the bill rate to Jan 1
        pay = dt.date(payment_year, 1, 1)
        return sum(a * (1 + bill) ** years(pay, d)
                   for d, a in cashflows(c, m) if d.year == payment_year - 1) / 100

    face = {}
    for p in sorted(bonds, reverse=True):
        c, m = bonds[p]
        other = sum(cash_for(p, *bonds[q]) * face[q] for q in bonds if q > p)
        face[p] = (C.PAYMENT - other) / cash_for(p, c, m)

    rows, total = [], C.PAYMENT  # 2033 payment held in cash
    for p in sorted(bonds):
        c, m = bonds[p]
        y = curve(years(m), shift)
        price = sum(a / (1 + y / 2) ** (2 * years(d)) for d, a in cashflows(c, m))
        cost = face[p] * price / 100
        total += cost
        rows.append((p, c, m, y, price, face[p], cost))
    return rows, total


if __name__ == "__main__":
    rows, total = build()
    print("Year  Treasury                 Yield   Price   Face amount   Cost")
    print(f"2033  Cash                         -       -             -   ${C.PAYMENT:,.0f}")
    for p, c, m, y, price, face, cost in rows:
        print(f"{p}  {c:>6}% due {m}   {100*y:.2f}%  {price:6.2f}   ${face:>10,.0f}   ${cost:,.0f}")
    print(f"Total reserve cost (start of 2033): ${total:,.0f}")
    print(f"  if waiting cash earns 0%:         ${build(bill=0.0)[1]:,.0f}")
    print(f"  if yields are 1 point lower:      ${build(shift=-0.01)[1]:,.0f}")
    print(f"  if yields are 1 point higher:     ${build(shift=+0.01)[1]:,.0f}")

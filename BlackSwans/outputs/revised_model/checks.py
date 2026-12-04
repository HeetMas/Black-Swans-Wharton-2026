"""Focused accounting and scenario checks; run from any working directory."""
import datetime as dt
import numpy as np
from analysis import simulate,summary,R,Y
from reserve_ladder import build,cashflows,years
import config as C
rows,total=build()
assert abs(R-total)<1e-8
for yr in range(2034,2043):
    payment=sum(face/100*amount*(1+C.BILL_RATE)**years(dt.date(yr,1,1),date)
                for _,coupon,maturity,_,_,face,_ in rows
                for date,amount in cashflows(coupon,maturity) if date.year==yr-1)
    assert abs(payment-50000)<1e-6,(yr,payment)
a,p,states=simulate();b,_,_=simulate()
assert np.array_equal(a,b)
assert np.allclose(p[0],300000)
assert all(np.all(eq>=0) and np.all(bd>=0) for eq,bd in states.values())
ss=summary(np.array([R-1,R,R+100000,R+300000,R+1000000]))
assert ss['funded']==.8
for v in [550000,650000,750000,900000]:
    t,_,_=simulate(start=2031,value=v,secured=True)
    assert np.all(t>=R-1e-6)
assert summary(simulate(.08)[0])['funded']<summary(a)['funded']
assert summary(simulate(crash=True)[0])['funded']<summary(a)['funded']
print('PASS: annual liability matching, repeatability, contributions, nonnegative balances, reserve protection, stress ordering.')

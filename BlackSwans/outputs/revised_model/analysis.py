"""Revised, offline scenario analysis. Run with Python and NumPy.
Original saved backtests remain unchanged. Outputs are written beside this file.
"""
from pathlib import Path
import json
import numpy as np
import config as C
from reserve_ladder import build
OUT=Path(__file__).resolve().parent
R=build()[1]
Y=C.RESERVE_YIELD

def simulate(g=.148, vol=.197, reserve=R, n=10000, seed=11, start=2027, value=None, secured=False, crash=False):
    rng=np.random.default_rng(seed)
    eq=np.zeros(n) if value is None else np.full(n,float(value))
    bd=np.zeros(n)
    if secured:
        bd[:]=reserve/(1+Y)**(2033-start); eq-=bd
    paths=[]; states={}
    for yr in range(start,2033):
        if value is None:eq+=C.CONTRIBUTIONS.get(yr,0)
        states[yr]=(eq.copy(),bd.copy())
        pv=reserve/(1+Y)**(2033-yr)
        outstanding=np.maximum(pv-bd,0)
        buy=np.zeros(n)
        if yr>=2029:
            early=(eq+bd>=1.5*pv)
            buy=np.where(early,outstanding,0)
        if yr==2031:buy=np.maximum(buy,np.maximum(.5*pv-bd,0))
        if yr==2032:buy=outstanding
        buy=np.minimum(buy,eq)
        eq-=buy; bd+=buy
        assert np.all(eq>=-1e-8) and np.all(bd<=pv+1e-7)
        paths.append(eq+bd)
        gross=np.exp(rng.normal(np.log1p(g),vol,n))
        if crash and yr==2030:gross[:]=.60
        eq*=gross;bd*=1+Y
    paths.append(eq+bd)
    return eq+bd,np.array(paths),states

def summary(total,low=255000,high=600000,reserve=R):
    surplus=np.maximum(total-reserve,0)
    gift=np.minimum(surplus,np.maximum(.85*surplus,low))
    kept=surplus-gift
    assert np.allclose(gift+kept,surplus)
    assert np.all(gift[total<reserve]==0)
    return dict(funded=float(np.mean(total>=reserve)),gift=np.percentile(gift,[10,50,90]).tolist(),buffer_median=float(np.median(kept)),low=float(np.mean(gift>=low)),high=float(np.mean(gift>high)),within=float(np.mean((gift>=low)&(gift<=high))),range=[float(np.percentile(surplus,20)),float(np.percentile(.85*surplus,80))],shortfall_median=float(np.median(reserve-total[total<reserve])) if np.any(total<reserve) else 0)

def main():
    res={'reserve':R,'reserve_zero_bill':build(bill=0)[1],'reserve_lower_yield':build(shift=-.01)[1],'cases':{},'conditional':[]}
    for name,g,v in [('Lower-return',.121,.197),('Base',.148,.197),('Higher-return',.181,.197),('S&P 500',.135,.172),('8% growth stress',.08,.197)]:
        total,_,_=simulate(g,v);res['cases'][name]=summary(total)
    res['cases']['2030 crash']=summary(simulate(crash=True)[0])
    rr=build(shift=-.01)[1]
    res['cases']['Lower yields']=summary(simulate(reserve=rr)[0],reserve=rr)
    total,paths,states=simulate()
    res['median2031']=float(np.median(sum(states[2031])))
    res['locked2031']=float(np.mean(states[2031][1]>=R/(1+Y)**2-1e-6))
    for value in [550000,650000,750000,900000]:
        for secured in [False,True]:
            t,_,_=simulate(start=2031,value=value,secured=secured)
            ss=summary(t);lo=round(ss['range'][0]/5000)*5000;hi=round(ss['range'][1]/5000)*5000
            ss=summary(t,lo,hi)
            res['conditional'].append(dict(value=value,secured=secured,low=lo,high=hi,within=ss['within']))
    (OUT/'results.json').write_text(json.dumps(res,indent=2))
    print(json.dumps(res,indent=2))
if __name__=='__main__':main()

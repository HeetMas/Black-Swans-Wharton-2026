import sys,json,csv
from pathlib import Path
import pandas as pd,numpy as np
sys.path.insert(0,'outputs/revised_model')
from analysis import simulate,summary,R
from reserve_ladder import build
b=Path('black_swans_model/results/backtests');saved=pd.read_csv(b/'backtest_summary_12_start_dates.csv');errors=[]
for f in b.glob('equity_curve_*.csv'):
 d=pd.read_csv(f,index_col=0,parse_dates=True);row=saved[saved.start==f.stem.replace('equity_curve_','')].iloc[0]
 for col,prefix in [('Composite Top 15',''),('S&P 500 (SPY)','spy_')]:
  v=d[col];yrs=(v.index[-1]-v.index[0]).days/365.25
  vals={'cagr':(v.iloc[-1]/v.iloc[0])**(1/yrs)-1,'mdd':(v/v.cummax()-1).min(),'vol':v.pct_change().std()*252**.5}
  for k,value in vals.items():
   if prefix+k in row and abs(value-row[prefix+k])>1e-9:errors.append((str(f),k,value,row[prefix+k]))
print('Backtest metric discrepancies:',errors)
print('Backtest averages',saved[['cagr','vol','mdd','spy_cagr','spy_mdd']].mean().to_dict())
print('Inflation',368000/1.025**7)
# Independently calculate the simulation in scalar paths using identical random draws.
n=10000;z=np.random.default_rng(11).normal(np.log1p(.148),.197,(6,n));out=[]
for i in range(n):
 eq=bd=0.
 for j,yr in enumerate(range(2027,2033)):
  eq+={2027:300000,2028:150000}.get(yr,0);cost=R/1.0482**(2033-yr)
  target=bd
  if yr>=2029 and eq+bd>=1.5*cost:target=cost
  if yr==2031:target=max(target,.5*cost)
  if yr==2032:target=cost
  buy=min(eq,max(0,target-bd));eq-=buy;bd+=buy
  eq*=np.exp(z[j,i]);bd*=1.0482
 out.append(eq+bd)
assert np.allclose(out,simulate()[0],rtol=0,atol=1e-6)
print('Independent scalar simulation matches all 10,000 vector paths.')
print('Baseline',summary(np.array(out)))
from docx import Document
d=Document('outputs/Black_Swans_Final_Report_Polished.docx')
t=d.tables[0];amount=sum(float(row.cells[3].text.replace('$','').replace(',','')) for row in t.rows[1:-1]);weight=sum(float(row.cells[4].text.replace('%','')) for row in t.rows[1:-1]);print('Holdings',amount,weight)
print('Ladder row costs rounded',sum(round(x[-1]) for x in build()[0])+50000,'exact',R)

import argparse
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

p=argparse.ArgumentParser(); p.add_argument('--input',type=Path,default=Path('results/benchmark'));p.add_argument('--output',type=Path,default=Path('results/charts')); args=p.parse_args()
out=args.output;out.mkdir(parents=True,exist_ok=True)
s=pd.read_csv(args.input/'all_benchmark_results.csv');t=pd.read_csv(args.input/'all_transactions.csv')
keys=['Architecture','TargetRequests']; order=['direct_df','direct_dof','bag_df','bag_dof','table_df','table_dof']; labels=['Direct DF','Direct DOF','Bag-DF','Bag-DOF','Table-DF','Table-DOF']; names=dict(zip(order,labels)); ns=[10,100,500,1000]
s=s[s.TargetRequests.isin(ns)].copy();t=t[t.TargetRequests.isin(ns)].copy()
cols=['ComputationMIST','StorageMIST','StorageRebateMIST','NetStorageMIST','NetTotalMIST']
assert len(s)==24 and len(t)==9660 and not t.Digest.duplicated().any() and t.Digest.notna().all()
assert set(map(tuple,s[keys].values))=={(a,n) for a in order for n in ns}
assert (s.Status=='completed').all() and (t.Status=='success').all() and (s.CompletedRequests==s.TargetRequests).all() and (s.FailedTransactions==0).all() and (s.NetTotalMIST<2e9).all()
assert t.groupby(keys)[cols].sum().equals(s.set_index(keys)[cols].sort_index())
assert (t.NetStorageMIST==t.StorageMIST-t.StorageRebateMIST).all() and (t.NetTotalMIST==t.ComputationMIST+t.NetStorageMIST).all()
for key,g in t.groupby(keys):
 assert sorted(g.RequestNumber)==list(range(1,key[1]+1))
assert ((t.NewReputation==(t.RequestNumber-1)//3+1)&(t.ConsumerCount==t.NewReputation)&(t.OldReputation==t.NewReputation-1)&(t.CTINumber==(t.RequestNumber-1)%3+1)).all()
s=s.set_index(keys).loc[[(a,n) for a in order for n in ns]].reset_index()
for c in cols:s[c.replace('MIST','SUI')]=s[c]/1e9
s.to_csv(out/'detailed_gas_results.csv',index=False,float_format='%.9f')
wide=[];links=[];models=[];predictions=[]
for a in order:
 row={'Architecture':names[a]}; link={'Architecture':names[a]}
 for n in ns:
  z=s[(s.Architecture==a)&(s.TargetRequests==n)].iloc[0];g=t[(t.Architecture==a)&(t.TargetRequests==n)].sort_values('RequestNumber')
  row[f'n={n} (computation / net storage / total SUI)']=' / '.join(f'{z[c]:.9f}' for c in ['ComputationSUI','NetStorageSUI','NetTotalSUI'])
  assert z.FirstTransaction==g.SuiScan.iloc[0] and z.LastTransaction==g.SuiScan.iloc[-1]
  link[f'n={n} first']=g.SuiScan.iloc[0];link[f'n={n} last']=g.SuiScan.iloc[-1]
 wide.append(row);links.append(link)
 g=t[(t.Architecture==a)&(t.TargetRequests==10)]; f=g[g.RequestNumber<=3];r=g[g.RequestNumber>3];m={'Architecture':a}
 for typ,col in [('computation','ComputationMIST'),('gross_storage','StorageMIST'),('rebate','StorageRebateMIST'),('net_storage','NetStorageMIST'),('net_total','NetTotalMIST')]:
  slope=r[col].mean()/1e9; intercept=3*(f[col].mean()/1e9-slope);m[typ+'_slope']=slope;m[typ+'_intercept']=intercept
  for n in ns:
   actual=s.loc[(s.Architecture==a)&(s.TargetRequests==n),col].iloc[0]/1e9;pred=slope*n+intercept
   predictions.append({'Architecture':a,'Requests':n,'Component':typ,'MeasuredSUI':actual,'PredictedSUI':pred,'AbsoluteErrorSUI':abs(pred-actual),'RelativeErrorPercent':abs(pred-actual)/abs(actual)*100 if actual else 0})
 models.append(m)
pd.DataFrame(wide).to_csv(out/'report_gas_table.csv',index=False);pd.DataFrame(links).to_csv(out/'report_transaction_links.csv',index=False);pd.DataFrame(models).to_csv(out/'cost_models.csv',index=False,float_format='%.12f');pr=pd.DataFrame(predictions);pr.to_csv(out/'model_validation.csv',index=False,float_format='%.12f')
t.sort_values(keys+['RequestNumber']).to_csv(out/'transaction_evidence.csv',index=False)
plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False,'figure.dpi':160})
def save(name):
 plt.tight_layout();plt.savefig(out/(name+'.png'),dpi=220,bbox_inches='tight');plt.close()
def pivot(col):return s.pivot(index='Architecture',columns='TargetRequests',values=col).loc[order,ns].rename(index=names)
fig,ax=plt.subplots(figsize=(10,5));pivot('NetTotalSUI').plot.bar(ax=ax,rot=0);ax.set(ylabel='Net total gas (SUI)',xlabel='',title='Measured net gas by storage architecture');ax.legend(title='Requests');save('01_total_gas')
fig,ax=plt.subplots(figsize=(9,5));s1000=s[s.TargetRequests==1000].set_index('Architecture').loc[order];s1000[['ComputationSUI','NetStorageSUI']].rename(index=names,columns={'ComputationSUI':'Computation','NetStorageSUI':'Net storage'}).plot.bar(stacked=True,ax=ax,rot=0);ax.set(ylabel='Gas (SUI)',xlabel='',title='Gas breakdown at 1,000 requests');save('02_gas_breakdown')
fig,ax=plt.subplots(figsize=(9,5));piv=pivot('NetStorageSUI');piv.T.plot(ax=ax,marker='o');ax.set(xlabel='Requests',ylabel='Net storage (SUI)',title='Net storage cost growth');ax.legend(fontsize=9);save('03_net_storage')
fig,ax=plt.subplots(figsize=(9,5));s1000[['StorageSUI','StorageRebateSUI']].rename(index=names,columns={'StorageSUI':'Gross storage','StorageRebateSUI':'Storage rebate'}).plot.bar(ax=ax,rot=0);ax.set(ylabel='SUI',xlabel='',title='Gross storage charges and rebates at 1,000 requests');save('04_storage_rebates')
fig,ax=plt.subplots(figsize=(9,5));v=(s1000.NetTotalMIST-s1000.NetTotalMIST.min()).sort_values();ax.barh([names[x] for x in v.index],v.values);ax.invert_yaxis();ax.bar_label(ax.containers[0],fmt='%d',padding=4);ax.set(xlabel='Additional gas (MIST)',title='Additional net gas relative to Bag-DF (n = 1,000)',xlim=(0,v.max()*1.25));save('05_relative_efficiency')
fig,ax=plt.subplots(figsize=(9,5));g=pr[(pr.Component=='net_total')&(pr.Architecture=='direct_df')];ax.plot(g.Requests,g.MeasuredSUI,'o-',label='Measured');ax.plot(g.Requests,g.PredictedSUI,'x--',label='Pilot model');ax.set(xlabel='Requests',ylabel='Net gas (SUI)',title='Direct DF: pilot prediction vs. measured gas');ax.legend();save('06_model_validation')
fig,ax=plt.subplots(figsize=(9,5));g=t[(t.Architecture=='direct_df')&(t.TargetRequests==10)].sort_values('RequestNumber');ax.bar(['Initial access','Repeated access'],[g[g.RequestNumber<=3].NetTotalMIST.mean()/1e9,g[g.RequestNumber>3].NetTotalMIST.mean()/1e9]);ax.set(ylabel='Mean gas (SUI)',title='Direct DF pilot: initial vs. repeated access');save('07_access_cost')
fig,ax=plt.subplots(figsize=(9,5));piv=pivot('ComputationSUI');ax.plot(ns,piv.iloc[0],marker='o');ax.set(xlabel='Requests',ylabel='Computation (SUI)',title='Computation gas: all six architectures overlap');save('08_computation_cost')
(out/'README.txt').write_text('CS 537 Specific 3 baseline analysis\n24 rounds; 9,660 successful unique transactions; exact integer-MIST summary reconciliation.\nModels use first three and remaining seven accesses in each n=10 pilot: G(n)=3*Gf+(n-3)*Gr. Predictions are estimates, not measurements. Gross storage and rebates grow with record size; linear approximation is workload-specific. Links are recorded transaction URLs, not independently queried; first/last are representative only, full evidence in transaction_evidence.csv. Supplementary n>1000 workload remains pending and is excluded.\nRun from project root: python frontend/analyze_results.py\nDependencies: pandas numpy matplotlib\n',encoding='utf-8')
print('Analysis complete',out)

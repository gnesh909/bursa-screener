# Signal journal: replays the EMA21-stack / squeeze rules (same as eq_compute.py) on every
# trading day since JSTART, logs each signal on the day it first appears, and tracks its
# close for the next 10 trading days. Needs `store`, `names`, `sector` from eq_fetch.py.
import io, base64, hashlib, tarfile, os, numpy as np, pandas as pd
from collections import Counter
JSTART='2026-12-17'; NDAYS=10
def _ema(a,n):
    k=2/(n+1); o=np.empty_like(a); o[0]=a[0]
    for i in range(1,len(a)): o[i]=a[i]*k+o[i-1]*(1-k)
    return o
_cl=lambda s: ' '.join(str(s).replace(',',' ').replace('|','/').split())
allD=Counter(x['date'] for v in store.values() for x in v if x.get('close'))
JASOF=Counter(max(x['date'] for x in v) for v in store.values() if v).most_common(1)[0][0]
RUN=sorted(d for d,n in allD.items() if n>=100 and JSTART<=d<=JASOF)
sig={d:{'Fresh cross':{},'New coil':{},'Breakout':{}} for d in RUN}
prevD={}
TD=sorted(d for d,n in allD.items() if n>=100 and d<=JASOF)
for i,d in enumerate(TD):
    if i: prevD[d]=TD[i-1]
CHK=RUN+[prevD[RUN[0]]] if RUN and RUN[0] in prevD else RUN
P={}
for s,det in store.items():
    det=sorted([x for x in det if x.get('close')],key=lambda x:x['date'])
    if len(det)<260: continue
    df=pd.DataFrame(det); c,h,l,v,o=[df[k].astype(float) for k in ('close','high','low','volume','open')]
    dates=list(df.date); ix={d:i for i,d in enumerate(dates)}
    code=s.split('.')[0]; P[code]=(dates,ix,c.values,l.values)
    ca=c.values; e21,e50,e200=_ema(ca,21),_ema(ca,50),_ema(ca,200)
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1); atr=tr.ewm(alpha=1/14,adjust=False).mean().values
    m=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0); up=(m+2*sd).values; lo=(m-2*sd).values; bw=(up-lo)/m.values
    e20=c.ewm(span=20,adjust=False).mean().values; kcu=e20+1.5*atr; kcl=e20-1.5*atr; inkc=(up<kcu)&(lo>kcl)
    cv=(c*v).values; vv=v.values; hh=h.values; ll=l.values; oo=o.values
    for D in CHK:
        t=ix.get(D)
        if t is None or t+1<260: continue
        if ca[t]<0.25 or cv[t-19:t+1].mean()<500000 or (vv[t-19:t+1]==0).sum()>2: continue
        pinned=atr[t]/ca[t]<0.006 and (hh[t-14:t+1].max()/ll[t-14:t+1].min()-1)<0.03
        vavg=vv[t-20:t].mean(); vr=vv[t]/vavg if vavg>0 else 0
        base=dict(code=code,name=_cl(names.get(code,code)),sector=_cl(sector.get(code,'')),close=round(ca[t],3))
        if e21[t]>e50[t]>e200[t] and ca[t]>e21[t]:
            if any(ca[t-k]>e21[t-k] and ca[t-k-1]<=e21[t-k-1] for k in range(3)):
                sig.setdefault(D,{'Fresh cross':{},'New coil':{},'Breakout':{}})['Fresh cross'][code]=dict(base,stop=round(min(ll[t-9:t+1].min(),e50[t]),3),trigger='')
        if not pinned and ca[t]>e200[t] and e50[t]>e200[t]:
            w=bw[t-125:t+1]; rank=(w<bw[t]).mean(); wy=bw[t-126:t]; rank_y=(wy<bw[t-1]).mean()
            sqd=0
            for x in inkc[t::-1]:
                if x: sqd+=1
                else: break
            v5=vv[t-4:t+1].mean()/vavg if vavg>0 else 0; hi20=hh[t-20:t].max()
            tight=rank<=0.35 or sqd>=3; was_tight=rank_y<=0.35 or bool(inkc[t-5:t].sum()>=3)
            firing=was_tight and vr>=1.5 and ca[t]>oo[t] and (ca[t]>up[t] or ca[t]>hi20)
            coiled=tight and v5<=1.0 and not firing
            row=dict(base,stop=round(ll[t-9:t+1].min(),3),trigger=round(max(hi20,up[t]),3))
            S=sig.setdefault(D,{'Fresh cross':{},'New coil':{},'Breakout':{}})
            if firing: S['Breakout'][code]=row
            elif coiled: S['New coil'][code]=row
H=['id,type,code,name,sector,found,found_close,stop,trigger,'+','.join(f'd{k}' for k in range(1,NDAYS+1))+',days,latest_close,latest_pct,best_pct,worst_pct,stop_hit_day,status']
J=[]
for D in RUN:
    for typ in ('Breakout','Fresh cross','New coil'):
        prev=set(sig.get(prevD.get(D),{}).get(typ,{})) if D!=JSTART else set()
        for code,r in sorted(sig[D][typ].items()):
            if code in prev: continue
            dates,ix,ca,ll=P[code]; i0=ix[D]; c0=ca[i0]; pc=[];hit=''
            for k in range(1,NDAYS+1):
                j=i0+k
                if j>=len(ca) or dates[j]>JASOF: break
                pc.append(round((ca[j]/c0-1)*100,2))
                if hit=='' and ll[j]<=r['stop']: hit=k
            last=ca[i0+len(pc)]
            J.append(([D,typ,code],[f"{D}-{code}-{typ.split()[0].lower()}",typ,code,r['name'],r['sector'],D,r['close'],r['stop'],r['trigger']]+pc+['']*(NDAYS-len(pc))+[len(pc),round(last,3),round((last/c0-1)*100,2) if pc else '',max(pc) if pc else '',min(pc) if pc else '',hit,'Complete' if len(pc)>=NDAYS else 'Tracking']))
J.sort(key=lambda x:(x[0][0],x[0][1],x[0][2]),reverse=True)
H+= [','.join(str(x) for x in r) for k,r in J]
os.makedirs('/home/user/jout',exist_ok=True)
open('/home/user/jout/signal_journal.csv','w').write('\n'.join(H)+'\n')
jb=io.BytesIO()
with tarfile.open(fileobj=jb,mode='w:xz',preset=9) as tf: tf.add('/home/user/jout/signal_journal.csv',arcname='signal_journal.csv')
JB64=base64.b64encode(jb.getvalue()).decode(); JPARTS=[JB64[i:i+15000] for i in range(0,len(JB64),15000)]
print('JOURNAL ASOF',JASOF,'RUNS',len(RUN),RUN[0] if RUN else '','..',RUN[-1] if RUN else '','ENTRIES',len(J),Counter(r[1] for k,r in J),'TRACKING',sum(r[-1]=='Tracking' for k,r in J))
print('NEW_TODAY',[(r[1],r[3],r[6]) for k,r in J if r[5]==JASOF])
print('MD5 signal_journal.csv',hashlib.md5(open('/home/user/jout/signal_journal.csv','rb').read()).hexdigest())
print('JPARTS',len(JPARTS))

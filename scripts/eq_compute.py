import os, io, json, base64, hashlib, tarfile, numpy as np, pandas as pd
from collections import Counter
ASOF=Counter(max(x['date'] for x in v) for v in store.values() if v).most_common(1)[0][0]
def ema(a,n):
    k=2/(n+1); o=np.empty_like(a); o[0]=a[0]
    for i in range(1,len(a)): o[i]=a[i]*k+o[i-1]*(1-k)
    return o
def rsi(c,n=14):
    d=np.diff(c); g=np.where(d>0,d,0); l=np.where(d<0,-d,0); ag=g[:n].mean(); al=l[:n].mean()
    for i in range(n,len(d)): ag=(ag*(n-1)+g[i])/n; al=(al*(n-1)+l[i])/n
    return 100 if al==0 else 100-100/(1+ag/al)
cl=lambda s: str(s).replace(',',' ').replace('|','/')
A=['code,name,sector,status,close,chg_pct,ema21,ema50,ema200,dist21_pct,cross_bars_ago,days_stacked,rsi14,vol_ratio,ret20_pct,off_52w_high_pct,stop,avg_value_20d_k']
B=['code,date,close,ema21,ema50,ema200']
S=['code,name,status,close,chg_pct,bb_width_pct,bb_width_rank_6m,squeeze_days,vol_ratio_today,vol_5d_vs_20d,range_20d_pct,trigger,stop,dist50_pct,avg_value_20d_k']
T=['code,date,close,bb_upper,bb_lower,volume']
rowsA=[];rowsS=[];N=0
for s,det in store.items():
    det=sorted([x for x in det if x.get('close')],key=lambda x:x['date'])
    if len(det)<260 or det[-1]['date']!=ASOF: continue
    df=pd.DataFrame(det); c,h,l,v,o=df.close.astype(float),df.high.astype(float),df.low.astype(float),df.volume.astype(float),df.open.astype(float)
    if c.iloc[-1]<0.25 or (c*v).tail(20).mean()<500000 or (v.tail(20)==0).sum()>2: continue
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1); atr=tr.ewm(alpha=1/14,adjust=False).mean()
    pinned=atr.iloc[-1]/c.iloc[-1]<0.006 and (h.tail(15).max()/l.tail(15).min()-1)<0.03
    N+=1
    code=s.split('.')[0]; nm=cl(names.get(code,code)); sec=cl(sector.get(code,'')); dates=list(df.date)
    ca=c.values; e21,e50,e200=ema(ca,21),ema(ca,50),ema(ca,200); val=round((c*v).tail(20).mean()/1000)
    vavg=v.iloc[-21:-1].mean(); vr=v.iloc[-1]/vavg if vavg>0 else 0
    # --- EMA21 trend stack ---
    if e21[-1]>e50[-1]>e200[-1] and ca[-1]>e21[-1]:
        cross=None
        for k in range(3):
            i=len(ca)-1-k
            if ca[i]>e21[i] and ca[i-1]<=e21[i-1]: cross=k; break
        d=ca[-1]/e21[-1]-1
        stt='Fresh cross' if cross is not None else ('Near EMA21' if d<=0.02 else ('Riding trend' if d<=0.08 else 'Extended'))
        stk=(e21>e50)&(e50>e200); days=0
        for x in stk[::-1]:
            if x: days+=1
            else: break
        rowsA.append(([0 if stt=='Fresh cross' else 1 if stt=='Near EMA21' else 2 if stt=='Riding trend' else 3,-val],
          [code,nm,sec,stt,round(ca[-1],3),round((ca[-1]/ca[-2]-1)*100,2),round(e21[-1],4),round(e50[-1],4),round(e200[-1],4),round(d*100,2),'' if cross is None else cross,days,round(rsi(ca),1),round(vr,2),round((ca[-1]/ca[-21]-1)*100,1),round((ca[-1]/ca[-250:].max()-1)*100,1),round(min(l.tail(10).min(),e50[-1]),3),val],
          [f"{code},{dates[i]},{round(ca[i],3)},{round(e21[i],4)},{round(e50[i],4)},{round(e200[i],4)}" for i in range(len(ca)-40,len(ca))]))
    # --- Volatility squeeze ---
    if not pinned and ca[-1]>e200[-1] and e50[-1]>e200[-1]:
        m=c.rolling(20).mean(); sd=c.rolling(20).std(ddof=0); up=m+2*sd; lo=m-2*sd; bw=(up-lo)/m
        e20=c.ewm(span=20,adjust=False).mean(); kcu=e20+1.5*atr; kcl=e20-1.5*atr
        rank=(bw.iloc[-126:]<bw.iloc[-1]).mean(); rank_y=(bw.iloc[-127:-1]<bw.iloc[-2]).mean()
        inkc=(up<kcu)&(lo>kcl); sqd=0
        for x in inkc.iloc[::-1]:
            if x: sqd+=1
            else: break
        v5=v.tail(5).mean()/vavg if vavg>0 else 0; hi20=h.iloc[-21:-1].max()
        tight=rank<=0.35 or sqd>=3; was_tight=rank_y<=0.35 or bool(inkc.iloc[-6:-1].sum()>=3)
        firing=was_tight and vr>=1.5 and ca[-1]>o.iloc[-1] and (ca[-1]>up.iloc[-1] or ca[-1]>hi20)
        coiled=tight and v5<=1.0 and not firing
        if firing or coiled:
            rowsS.append(([0 if firing else 1,round(rank*100),-val],
              [code,nm,'Firing' if firing else 'Coiled',round(ca[-1],3),round((ca[-1]/ca[-2]-1)*100,2),round(bw.iloc[-1]*100,2),round(rank*100),sqd,round(vr,2),round(v5,2),round((h.tail(20).max()-l.tail(20).min())/ca[-1]*100,1),round(max(hi20,up.iloc[-1]),3),round(l.tail(10).min(),3),round((ca[-1]/e50[-1]-1)*100,1),val],
              [f"{code},{dates[i]},{round(ca[i],3)},{round(up.iloc[i],4)},{round(lo.iloc[i],4)},{int(v.iloc[i])}" for i in range(len(ca)-40,len(ca))]))
for k,r,ch in sorted(rowsA,key=lambda x:x[0]): A.append(','.join(str(x) for x in r)); B.extend(ch)
for k,r,ch in sorted(rowsS,key=lambda x:x[0]): S.append(','.join(str(x) for x in r)); T.extend(ch)
os.makedirs('/home/user/out',exist_ok=True)
F={'ema21_stack_screen.csv':A,'ema21_stack_charts.csv':B,'squeeze_screen.csv':S,'squeeze_charts.csv':T}
for fn,L in F.items(): open('/home/user/out/'+fn,'w').write('\n'.join(L)+'\n')
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w:xz',preset=9) as tf:
    for fn in F: tf.add('/home/user/out/'+fn,arcname=fn)
B64=base64.b64encode(buf.getvalue()).decode(); PARTS=[B64[i:i+15000] for i in range(0,len(B64),15000)]
print('ASOF',ASOF,'UNIVERSE',N,'STACK',len(rowsA),Counter(r[1][3] for r in rowsA),'SQUEEZE',len(rowsS),Counter(r[1][2] for r in rowsS))
for fn in F: print('MD5',fn,hashlib.md5(open('/home/user/out/'+fn,'rb').read()).hexdigest())
print('B64LEN',len(B64),'PARTS',len(PARTS))
for r in rowsS:
    if r[1][2]=='Firing': print('FIRING',r[1])
for r in rowsA:
    if r[1][3]=='Fresh cross': print('FRESH',r[1][:6])
print('SQUEEZE_ROWS'); print('\n'.join(S))

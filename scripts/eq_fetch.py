import re, io, json, base64, contextlib, datetime as dt
from concurrent.futures import ThreadPoolExecutor, wait
today=(dt.datetime.utcnow()+dt.timedelta(hours=8)).date(); st=today-dt.timedelta(days=730)
if 'store' not in globals(): store={}; status={}
if 'codes' not in globals():
    names={}; sector={}; codes=None; PREF='full'
    def fl(x):
        try: return float(x)
        except: return 0.0
    try:
        gr,ge=run_composio_tool('GITHUB_GET_REPOSITORY_CONTENT',{'owner':'gnesh909','repo':'bursa-screener','path':'market/data.csv','ref':'main'})
        cc=(gr.get('data') or {}).get('content',{}); b=re.sub(r'\s+','',cc.get('content','')); b+='='*((-len(b))%4)
        T_=base64.b64decode(b).decode().split('\n')
        asof=dt.datetime.strptime(T_[0].split('|')[1].strip(),'%a %d %b %Y').date()
        SEC=json.loads([x for x in T_ if x.startswith('#SEC|')][0][5:])
        rows=[x.split('|') for x in T_ if x and not x.startswith('#')]
        for p in rows:
            if re.fullmatch(r'\d{4}',p[1]):
                names[p[1]]=p[0]; sector[p[1]]=SEC[int(p[2])] if p[2].isdigit() and int(p[2])<len(SEC) else ''
        if asof==today:
            codes=sorted({p[1]+'.KLSE' for p in rows if re.fullmatch(r'\d{4}',p[1]) and fl(p[5])>=0.245 and (fl(p[5])*fl(p[9])*100>=50000 or fl(p[16])>=300)}); PREF='liquid'
    except Exception as ex_: print('prefilter failed',ex_)
    if not codes or len(codes)<200:
        syms=[]
        for off in (0,1000):
            r,e=run_composio_tool('EODHD_APIS_GET_ID_MAPPING',{'filter_ex':'KLSE','page_limit':1000,'page_offset':off})
            syms+=[x['symbol'] for x in r['data']['data']]
        codes=[s for s in syms if re.fullmatch(r'\d{4}\.KLSE',s)]; PREF='full'
    CALLS=0
ARGS={'a':f'{st.month-1:02d}','b':f'{st.day:02d}','c':str(st.year),'d':f'{today.month-1:02d}','e':f'{today.day:02d}','f':str(today.year),'g':'d'}
def fetch(s):
    global CALLS
    CALLS+=1
    r,e=run_composio_tool('EODHD_APIS_GET_EOD_YAHOO_STYLE',dict(ARGS,s=s))
    if e: status[s]='nodata' if 'No data' in str(e) else 'err'; return
    store[s]=r.get('data',{}).get('details',[]); status[s]='ok'
todo=[s for s in codes if status.get(s) not in ('ok','nodata')]
ex=ThreadPoolExecutor(20)
with contextlib.redirect_stdout(io.StringIO()):
    futs=[ex.submit(fetch,s) for s in todo]; done,nd=wait(futs,timeout=140)
ex.shutdown(wait=False,cancel_futures=True)
print('universe',PREF,'codes',len(codes),'ok',len(store),'left',len([s for s in codes if status.get(s) not in ('ok','nodata')]),'EODHD_CALLS',CALLS)

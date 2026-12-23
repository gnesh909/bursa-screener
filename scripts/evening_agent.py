import re, io, html, base64, contextlib, json, datetime as dt, numpy as np, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor, wait
now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8); today = now.date()
UA = {'User-Agent': 'Mozilla/5.0'}
if 'BAR' not in globals(): BAR, calls, credits = {}, 0, 0
def num(x):
    try: return float(str(x).replace(',', ''))
    except Exception: return 0.0
def cells(tr): return [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', x))).strip() for x in re.findall(r'<td.*?</td>', tr, re.S)]
def load_codes(extra):
    with contextlib.redirect_stdout(io.StringIO()):
        r, e = run_composio_tool('GITHUB_GET_REPOSITORY_CONTENT', {'owner':'gnesh909','repo':'bursa-screener','path':'market/data.csv','ref':'main'})
    b = re.sub(r'\s+', '', r['data']['content']['content']); b += '=' * (-len(b) % 4)
    P = [l.split('|') for l in base64.b64decode(b).decode().split('\n') if l and not l.startswith('#')]
    P = [p for p in P if re.fullmatch(r'\d{4}', p[1])]; nm = {p[1]: p[0] for p in P}
    c = {p[1] for p in P if num(p[5]) >= 0.45 and (num(p[5])*num(p[9])*100 >= 50000 or num(p[16]) >= 300)}
    return nm, sorted(c | {x for x in extra if x in nm})
def fetch_prices(limit=125):
    s = today - dt.timedelta(days=729)
    def one(c):
        global calls
        calls += 1
        r, e = run_composio_tool('EODHD_APIS_GET_EOD_YAHOO_STYLE', {'s':c+'.KLSE','a':f'{s.month-1:02d}','b':f'{s.day:02d}','c':str(s.year),'d':f'{today.month-1:02d}','e':f'{today.day:02d}','f':str(today.year),'g':'d'})
        if e:
            if 'No data' in str(e): BAR[c] = None
            return
        cut = '9999' if now.hour >= 18 else (today - dt.timedelta(days=1)).isoformat()
        q = sorted([x for x in r.get('data', {}).get('details', []) if x.get('close') and x['date'] <= cut], key=lambda x: x['date'])
        BAR[c] = ([x['date'] for x in q], np.array([[num(x[k]) for k in ('open','high','low','close','volume')] for x in q], float)) if len(q) >= 60 else None
    ex = ThreadPoolExecutor(20)
    with contextlib.redirect_stdout(io.StringIO()): wait([ex.submit(one, c) for c in codes if c not in BAR], timeout=limit)
    ex.shutdown(wait=False, cancel_futures=True)
    print('codes', len(codes), 'left', sum(c not in BAR for c in codes), 'EODHD_CALLS', calls)
def results_page():
    h = requests.get('https://www.klsescreener.com/v2/financial-reports', timeout=40, headers=UA).text; out = []
    for tr in re.findall(r'<tr>(.*?)</tr>', h, re.S):
        m = re.search(r'/v2/stocks/view/(\w+)"', tr); td = cells(tr)
        if not m or len(td) < 9: continue
        try: d = dt.datetime.strptime(td[0] + ' ' + str(today.year), '%d %b %Y').date()
        except ValueError: continue
        if d > today: d = d.replace(year=d.year - 1)
        y = re.search(r'([↑↓])\s*([\d,.]+)%', td[8])
        out.append(dict(code=m[1], ann=d.isoformat(), profit=num(td[6]), yoy=None if not y else num(y[2]) * (1 if y[1] == '↑' else -1)))
    return out
def growth(c):
    """True if the latest quarter made a profit at least 10% above the same quarter a year before (1 Firecrawl credit)."""
    global credits
    credits += 1
    with contextlib.redirect_stdout(io.StringIO()):
        r, e = run_composio_tool('FIRECRAWL_SCRAPE', {'url':'https://www.klsescreener.com/v2/stocks/view/'+c,'formats':['html'],'onlyMainContent':False,'includeTags':['#quarter_reports'],'timeout':60000})
    d = r
    for _ in range(4):
        if isinstance(d, dict) and 'data' in d: d = d['data']
    rows = []
    for tr in re.findall(r'<tr.*?</tr>', (d or {}).get('html') or '', re.S):
        t = cells(tr)
        if len(t) >= 12 and re.fullmatch(r'\d{4}-\d\d-\d\d', t[6]):
            m = re.fullmatch(r'(-?[\d,.]+)\s*([kmb]?)', t[4].lower())
            if m: rows.append((dt.date.fromisoformat(t[6]), num(m[1]) * {'k':1e3,'m':1e6,'b':1e9}.get(m[2], 1)))
    if not rows: return False
    q, p = max(rows); old = [v for z, v in rows if 350 <= (q - z).days <= 380]
    return bool(old and p > 0 and (old[0] <= 0 or p/old[0] >= 1.1))
def prep(c):
    z = BAR.get(c)
    if not z: return None
    d, a = z; o, h, l, k, v = a.T
    o = np.where(o > 0, o, k); l = np.where(l > 0, l, k); h = np.maximum(h, k); C = pd.Series(k); V = pd.Series(v)
    liq = ((V*C).rolling(20).mean() >= 500000).values & ((V > 0).rolling(20).sum() >= 18).values & (k >= 0.5)
    return dict(d=d, o=o, h=h, l=l, c=k, v=v, E=C.ewm(span=200, adjust=False).mean().values, liq=liq, low10=pd.Series(l).rolling(10).min().values, split=bool((C.pct_change().abs().tail(130) > 0.35).any()))
def track(p):
    """Buy at the next open. Stop = lowest low of the 10 sessions up to the signal, minus 0.005. Target +20%. Sell after 60 sessions."""
    x = prep(p['code']); q = dict(p)
    if x is None or p['signal_date'] not in x['d'] or p.get('status') in ('Target hit', 'Stopped', 'Time up', 'Skipped'): return q
    i = x['d'].index(p['signal_date']); n = len(x['c']); c0 = x['c'][i]
    q.update(latest=round(float(x['c'][-1]), 3), latest_date=x['d'][-1])
    if i + 1 >= n:
        q.update(status='New', entry=round(float(c0), 3), stop=round(float(min(x['low10'][i] - .005, c0*.98)), 3), target=round(float(c0*1.2), 3), change_pct=0.0, days=0, exit_date=''); return q
    if x['split']:
        q['status'] = 'Check split'; return q
    e = float(x['o'][i+1])
    if e / c0 > 1.08: q.update(status='Skipped', entry=round(e, 3), change_pct=0.0, days=0, exit_date=x['d'][i+1]); return q
    s = float(min(x['low10'][i] - .005, e*.98)); t = e*1.2; st, px, j = 'Open', x['c'][-1], n - 1
    for k in range(i + 1, min(n, i + 61)):
        if x['l'][k] <= s: st, px, j = 'Stopped', min(s, x['o'][k]), k; break
        if x['h'][k] >= t: st, px, j = 'Target hit', max(t, x['o'][k]), k; break
        if k == i + 60: st, px, j = 'Time up', x['c'][k], k
    q.update(status=st, entry=round(e, 3), stop=round(s, 3), target=round(t, 3), change_pct=round(float(px/e - 1)*100, 2), days=j - i, exit_date='' if st == 'Open' else x['d'][j])
    return q
def night(waiting, picks, brain):
    X = {c: prep(c) for c in codes if BAR.get(c)}; SCAN = pd.Series([x['d'][-1] for x in X.values()]).mode()[0]
    X = {c: x for c, x in X.items() if x['d'][-1] == SCAN}; seen = {(e['code'], e['ann']): e for e in waiting}
    for r in results_page(): seen.setdefault((r['code'], r['ann']), r)
    keep, tested = [], []
    for (c, a), e in seen.items():
        x = X.get(c)
        if x is None: continue
        t = next((i for i, q in enumerate(x['d']) if q > a), None)
        if t is None: keep.append(e); continue
        if len(x['c']) - 1 - t > 2 or t < 260 or not x['liq'][t]: continue
        tested.append(dict(code=c, name=names.get(c, c), ann=a, signal_date=x['d'][t], yoy=e.get('yoy'), good=bool((e.get('profit') or 0) > 0 and (e.get('yoy') or 0) >= 10), react_pct=round(float(x['c'][t]/x['c'][t-2] - 1)*100, 1), vs200_pct=round(float(x['c'][t]/x['E'][t] - 1)*100, 1)))
    have = {(p['code'], p['signal_date']) for p in picks}; live = {p['code'] for p in picks if p.get('status') in ('Open', 'New')}; new = []
    for e in tested:
        if e['good'] and e['react_pct'] >= brain['min_react_pct'] and e['vs200_pct'] > 0 and (e['code'], e['signal_date']) not in have and e['code'] not in live and not X[e['code']]['split']:
            new.append(dict(setup='Results winner', code=e['code'], name=e['name'], signal_date=e['signal_date'], reason=f"Profit up {e['yoy']:.0f}% on a year ago; price {e['react_pct']:+.1f}% on the results; {e['vs200_pct']:.0f}% above the 200 EMA"))
    R = []
    for c, x in X.items():
        k = x['c']
        if len(k) < 260 or not x['liq'][-1] or x['v'][-1] <= 0 or x['split']: continue
        R.append((c, k[-1]/x['h'][-250:].max()-1, k[-1]/k[-61]-1, k[-1]/k[-121]-1, x['E'][-1]/x['E'][-21]-1, k[-1]/x['E'][-1]-1))
    R = pd.DataFrame(R, columns='code off52 r60 r120 s200 vs200'.split())
    R['score'] = sum(R[k].rank(pct=True) for k in ('off52', 'r60', 'r120', 's200'))/4*100; R = R.sort_values('score', ascending=False)
    top = [dict(code=r.code, name=names.get(r.code, r.code), score=int(round(r.score)), close=round(float(X[r.code]['c'][-1]), 3), vs200_pct=round(r.vs200*100, 1), off_high_pct=round(r.off52*100, 1), r60_pct=round(r.r60*100, 1)) for r in R.head(10).itertuples()]
    sess = max((x['d'] for x in X.values()), key=len); last = max([p['signal_date'] for p in picks if p['setup'] == 'Strong trend'], default='')
    if not last or last not in sess or len(sess) - 1 - sess.index(last) >= 5:
        n2 = 0
        for r in top:
            r['growing'] = growth(r['code'])
            if r['growing'] and n2 < 2 and r['code'] not in live and r['code'] not in {p['code'] for p in new}:
                n2 += 1; new.append(dict(setup='Strong trend', code=r['code'], name=r['name'], signal_date=SCAN, reason=f"Trend score {r['score']}/100 with growing profit; {r['vs200_pct']:.0f}% above the 200 EMA; {-r['off_high_pct']:.0f}% below its yearly high"))
    return dict(scan=SCAN, checked=len(X), ranked=len(R), waiting=keep, tested=tested, new=[(p['code'], p['name'], p['setup']) for p in new], picks=[track(p) for p in picks + new], top=top)
def headlines(c, days=21):
    h = requests.get('https://www.klsescreener.com/v2/news/stock/' + c, timeout=25, headers=UA).text; out = []
    for b in h.split('class="item figure')[1:]:
        a = re.search(r'/v2/news/view/(\d+)/[^"]*">(.*?)</a>', b, re.S); d = re.search(r'data-date="(\d{4}-\d\d-\d\d)', b)
        if a and d and (today - dt.date.fromisoformat(d[1])).days <= days: out.append((d[1], html.unescape(re.sub(r'<[^>]+>', '', a[2])).strip(), 'https://www.klsescreener.com/v2/news/view/' + a[1]))
    return out[:8]
def review(log):
    """How every logged result would have done, by group. log = all tested results so far."""
    rows = []
    for e in log:
        q = track(dict(code=e['code'], signal_date=e['signal_date']))
        if q.get('status') in ('Target hit', 'Stopped', 'Time up'): rows.append(dict(e, ret=q['change_pct'] - .6))
    T = pd.DataFrame(rows)
    if not len(T): return 'no finished trades yet'
    A = T.good & (T.vs200_pct > 0); G = {'rule: good, above 200, jump 3%+': A & (T.react_pct >= 3), 'jump 5%+': A & (T.react_pct >= 5), 'jump 7%+': A & (T.react_pct >= 7), 'jump under 3%': A & (T.react_pct < 3), 'below 200': T.good & (T.vs200_pct <= 0) & (T.react_pct >= 3), 'weak result but jumped': ~T.good & (T.vs200_pct > 0) & (T.react_pct >= 3)}
    return {k: dict(n=int(m.sum()), win=round(float((T.ret[m] > 0).mean()*100)), avg=round(float(T.ret[m].mean()), 2)) for k, m in G.items() if m.sum()}

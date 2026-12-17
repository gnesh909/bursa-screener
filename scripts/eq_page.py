# Builds trend/data.js from /home/user/out CSVs (made by eq_compute.py) and commits it to GitHub Pages.
import csv, json
def _num(x):
    try: return float(x)
    except: return x
def _R(fn): return list(csv.DictReader(open('/home/user/out/'+fn)))
stack=[{k:(v if k in('code','name','sector','status') else ('' if v=='' else _num(v))) for k,v in r.items()} for r in _R('ema21_stack_screen.csv')]
sq=[{k:(v if k in('code','name','status') else _num(v)) for k,v in r.items()} for r in _R('squeeze_screen.csv')]
sc={}
for r in _R('ema21_stack_charts.csv'): sc.setdefault(r['code'],[]).append({'c':float(r['close']),'a':float(r['ema21']),'b':float(r['ema50']),'z':float(r['ema200'])})
qc={}
for r in _R('squeeze_charts.csv'): qc.setdefault(r['code'],[]).append({'c':float(r['close']),'bu':float(r['bb_upper']),'bl':float(r['bb_lower']),'v':float(r['volume'])})
DJ='window.TX='+json.dumps({'asof':ASOF,'universe':N,'stack':stack,'squeeze':sq,'stackCharts':sc,'sqCharts':qc},separators=(',',':'))+';\n'
g,e=run_composio_tool('GITHUB_GET_REPOSITORY_CONTENT',{'owner':'gnesh909','repo':'bursa-screener','path':'trend/data.js','ref':'main'})
sha=None
try: sha=(g.get('data') or {}).get('content',{}).get('sha')
except Exception: pass
args={'owner':'gnesh909','repo':'bursa-screener','path':'trend/data.js','branch':'main','message':'Data '+ASOF,'content':DJ}
if sha: args['sha']=sha
r,e=run_composio_tool('GITHUB_CREATE_OR_UPDATE_FILE_CONTENTS',args)
print('PAGE', 'ok' if not e else 'FAILED '+str(e)[:200], 'bytes', len(DJ))

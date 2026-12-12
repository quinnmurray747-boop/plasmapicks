"""Tracks every +EV play the engine shows on the +EV Board, grades it from ESPN box scores, and keeps a running summary.
data/ev/YYYY-MM-DD.json  {"plays": {"Name|stat": {...play, "tip": iso, "result": W/L/P/V, "actual": n}}}
data/ev_summary.json     totals, by EV size, by stat, by side, and day by day.
A play keeps updating with the latest line until its game tips; after that it is frozen and graded."""
import json, os, re, datetime as dt
from zoneinfo import ZoneInfo
CT=ZoneInfo('America/Chicago')

def tip_times(day, games):
    """team -> tip time (aware) from the slate's 'Sat 7:00pm CT' strings."""
    out={}
    for g in games:
        m=re.search(r'(\d{1,2}):(\d{2})\s*([ap]m)',str(g[2]),re.I)
        if not m: continue
        h=int(m.group(1))%12+(12 if m.group(3).lower()=='pm' else 0)
        t=dt.datetime.combine(day,dt.time(h,int(m.group(2))),CT)
        out[g[0]]=t; out[g[1]]=t
    return out

def snapshot(root, day, games, rows, now):
    d=os.path.join(root,'data','ev'); os.makedirs(d,exist_ok=True)
    p=os.path.join(d,day.isoformat()+'.json')
    cur=json.load(open(p)) if os.path.exists(p) else {'plays':{}}
    tips=tip_times(day,games); live={}
    for r in rows:
        t=tips.get(r['t'])
        if not t: continue
        live[r['n']+'|'+r['st']]=dict(r,tip=t.isoformat())
    plays=cur['plays']; n_new=0
    for k in list(plays):                           # not started and no longer +EV: drop it
        t=dt.datetime.fromisoformat(plays[k]['tip'])
        if now<t and k not in live: del plays[k]
    for k,r in live.items():
        old=plays.get(k)
        if old and now>=dt.datetime.fromisoformat(old['tip']): continue   # frozen at tip
        if now>=dt.datetime.fromisoformat(r['tip']): continue             # first seen after tip: never count it
        if not old: n_new+=1
        plays[k]=r
    cur['plays']=plays; cur['updated']=now.isoformat(timespec='minutes')
    json.dump(cur,open(p,'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
    print('+EV tracker:',len(plays),'plays logged for',day,'(',n_new,'new )')

def units(x):
    if x.get('result')=='W': return 1.0
    if x.get('result')=='L': return -1/(x['mult']-1)
    return 0.0

def summarize(root):
    d=os.path.join(root,'data','ev')
    if not os.path.isdir(d): return
    B=[('0–5%',0,5),('5–10%',5,10),('10–20%',10,20),('20%+',20,1e9)]
    tot={'w':0,'l':0,'p':0,'u':0.0,'risk':0.0,'pm':0.0}; buckets={b[0]:{'w':0,'l':0,'u':0.0,'risk':0.0,'pm':0.0} for b in B}
    stats={}; sides={'OVER':{'w':0,'l':0,'u':0.0,'risk':0.0},'UNDER':{'w':0,'l':0,'u':0.0,'risk':0.0}}; days=[]; pending=0; today=None
    for f in sorted(os.listdir(d)):
        if not f.endswith('.json'): continue
        day=f[:-5]; P=json.load(open(os.path.join(d,f)))['plays'].values()
        dw=dl=0; du=0.0; dn=0
        for x in P:
            dn+=1; r=x.get('result')
            if r not in ('W','L','P'):
                if not r: pending+=1
                continue
            u=units(x); risk=1/(x['mult']-1)
            def add(o):
                o['w']+=r=='W'; o['l']+=r=='L'; o['u']+=u; o['risk']+=risk if r!='P' else 0
                if 'pm' in o and r!='P': o['pm']+=x['p']
            add(tot); tot['p']+=r=='P'
            b=next(b[0] for b in B if b[1]<=x['ev']<b[2]); add(buckets[b])
            add(stats.setdefault(x['st'],{'w':0,'l':0,'u':0.0,'risk':0.0})); add(sides[x['side']])
            dw+=r=='W'; dl+=r=='L'; du+=u
        days.append({'date':day,'n':dn,'w':dw,'l':dl,'u':round(du,2)}); today=day
    fin=lambda o:{k:(round(v,2) if isinstance(v,float) else v) for k,v in o.items()}
    out={'updated':dt.datetime.now(CT).isoformat(timespec='minutes'),'total':fin(tot),'pending':pending,
         'buckets':[dict(fin(buckets[b[0]]),name=b[0]) for b in B],'stats':{k:fin(v) for k,v in stats.items()},'sides':{k:fin(v) for k,v in sides.items()},
         'days':days[-30:][::-1]}
    if today:   # the latest night, biggest +EV first, for the list on the page
        P=sorted(json.load(open(os.path.join(d,today+'.json')))['plays'].values(),key=lambda x:-x['ev'])
        out['latest']={'date':today,'plays':[{k:x.get(k) for k in ('n','t','st','side','line','mult','p','ev','proj','result','actual')} for x in P[:60]]}
    json.dump(out,open(os.path.join(root,'data','ev_summary.json'),'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
    print('+EV tracker summary:',tot['w'],'-',tot['l'],'units',round(tot['u'],2),'pending',pending)

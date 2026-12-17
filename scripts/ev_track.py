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
    START='2026-12-12'   # counted from the first logged night (owner's call)
    RULE='2026-12-14'    # the Top 25 rule was set on Dec 13 after seeing Dec 12-13: those nights stay labeled
    pre={'w':0,'l':0,'p':0,'u':0.0,'risk':0.0,'pm':0.0}
    TOPN=25   # the official tracked list: each night's top 25 by +EV (all plays are still logged as a check)
    RK=[('Top 10',1,10),('11–25',11,25),('26+ (not tracked)',26,10**6)]
    ranks={r[0]:{'w':0,'l':0,'u':0.0,'risk':0.0,'pm':0.0} for r in RK}
    top={'w':0,'l':0,'p':0,'u':0.0,'risk':0.0,'pm':0.0}; tdays=[]
    tot={'w':0,'l':0,'p':0,'u':0.0,'risk':0.0,'pm':0.0}; buckets={b[0]:{'w':0,'l':0,'u':0.0,'risk':0.0,'pm':0.0} for b in B}
    hist=[]
    stats={}; sides={'OVER':{'w':0,'l':0,'u':0.0,'risk':0.0},'UNDER':{'w':0,'l':0,'u':0.0,'risk':0.0}}; days=[]; pending=0; today=None
    for f in sorted(os.listdir(d)):
        if not f.endswith('.json'): continue
        day=f[:-5]; P=sorted(json.load(open(os.path.join(d,f)))['plays'].values(),key=lambda x:-x['ev'])
        dw=dl=0; du=0.0; dn=0; tw=tl=0; tu=0.0
        CAP='2026-12-15'   # from Dec 15: at most 2 plays per player count toward the ranking (owner's rule)
        per={}; i=0
        for x in P:
            if day>=CAP:
                per[x['n']]=per.get(x['n'],0)+1
                if per[x['n']]>2: x['rk']=10**6; continue
            i+=1; x['rk']=i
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
            if x['rk']<=TOPN and day>=START:   # breakdowns cover the official Top 25 only
                b=next(b[0] for b in B if b[1]<=x['ev']<b[2]); add(buckets[b])
                add(stats.setdefault(x['st'],{'w':0,'l':0,'u':0.0,'risk':0.0})); add(sides[x['side']])
            dw+=r=='W'; dl+=r=='L'; du+=u
            if day>=START: add(ranks[next(k for k,a,b in RK if a<=x['rk']<=b)])
            if x['rk']<=TOPN:
                if day>=START: add(top); top['p']+=r=='P'
                else: add(pre); pre['p']+=r=='P'
                tw+=r=='W'; tl+=r=='L'; tu+=u
        hist.append({'date':day,'plays':[{k:x.get(k) for k in ('n','t','st','side','line','mult','ev','result','actual','rk')} for x in sorted([y for y in P if y['rk']<=TOPN],key=lambda y:y['rk'])]})
        days.append({'date':day,'n':min(dn,TOPN),'w':dw,'l':dl,'u':round(du,2),'tw':tw,'tl':tl,'tu':round(tu,2),'pre':day<RULE}); today=day
    fin=lambda o:{k:(round(v,2) if isinstance(v,float) else v) for k,v in o.items()}
    out={'updated':dt.datetime.now(CT).isoformat(timespec='minutes'),'topn':TOPN,'top':fin(top),'pre':fin(pre),'start':START,'rule':RULE,'ranks':[dict(fin(ranks[k]),name=k) for k,a,b in RK],'total':fin(tot),'pending':pending,
         'buckets':[dict(fin(buckets[b[0]]),name=b[0]) for b in B],'stats':{k:fin(v) for k,v in stats.items()},'sides':{k:fin(v) for k,v in sides.items()},
         'days':days[-30:][::-1],'history':hist[-60:][::-1]}
    if today:   # the latest night, biggest +EV first, for the list on the page
        P=sorted(json.load(open(os.path.join(d,today+'.json')))['plays'].values(),key=lambda x:-x['ev'])
        per={}; T=[]
        for x in P:
            per[x['n']]=per.get(x['n'],0)+1
            if per[x['n']]<=2 or today<'2026-12-15': T.append(x)
        out['latest']={'date':today,'plays':[dict({k:x.get(k) for k in ('n','t','st','side','line','mult','p','ev','proj','result','actual')},rk=i) for i,x in enumerate(T[:TOPN],1)]}
    json.dump(out,open(os.path.join(root,'data','ev_summary.json'),'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
    print('+EV tracker summary: top',TOPN,top['w'],'-',top['l'],round(top['u'],2),'u | all',tot['w'],'-',tot['l'],round(tot['u'],2),'u | pending',pending)

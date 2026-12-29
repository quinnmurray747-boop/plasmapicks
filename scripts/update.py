"""Daily PlasmaPicks update: stats from hoopR, lines from the odds feed, checks, then writes the page data."""
import json, re, sys, os, time, datetime as dt
from zoneinfo import ZoneInfo
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(HERE)
sys.path.insert(0,HERE)
import build_stats, fetch_odds, subprocess

def main(box_path):
    now=dt.datetime.now(ZoneInfo('America/Chicago')); today=dt.date.fromisoformat(os.environ['SLATE_DATE']) if os.environ.get('SLATE_DATE') else (now.date()+dt.timedelta(days=1) if now.hour>=21 else now.date())  # late at night, build tomorrow's slate
    d=build_stats.load(box_path)
    players=build_stats.players_str(d); sp=build_stats.splits(d)
    known={p.split('|')[0] for p in players.split(';')}
    # The free odds plan allows 2,500 game-objects a month, so lines are pulled only at the times the Top Plays change:
    # 11 PM, midnight, 8 AM and the 4 PM final (or 30 min before an early first tip), or on a manual run with fetch=1.
    # Every other run reuses the last pull saved in data/odds_cache.json.
    CACHE=os.path.join(ROOT,'data','odds_cache.json')
    def due():
        if os.environ.get('ODDS_FETCH')=='1': return True
        try: c=json.load(open(CACHE))
        except Exception: return True
        if c.get('day')!=today.isoformat(): return True
        last=dt.datetime.fromisoformat(c['at'])
        marks=[now.replace(hour=h,minute=0,second=0,microsecond=0) for h in (0,8,16,23)]
        ft=c['odds'].get('first_tip')
        if ft:
            e=dt.datetime.fromisoformat(str(ft).replace('Z','+00:00')).astimezone(now.tzinfo)-dt.timedelta(minutes=30)
            if e.date()==now.date(): marks.append(e)
        return any(last<m<=now for m in marks)
    for _ in range(5):                            # no games that day (Thanksgiving, All-Star break): show the next slate
        # DraftKings lines come free from ESPN on every run; SportsGameOdds only adds the other books at the scheduled times.
        odds=None
        try: odds=fetch_odds.espn_slate(today, known)
        except Exception as ex: print('ESPN props failed:',ex)
        c=json.load(open(CACHE)) if os.path.exists(CACHE) else {}
        if due():
            try:
                sg=fetch_odds.slate(today, known)
                if sg['games']:
                    c={'day':today.isoformat(),'at':now.isoformat(),'odds':sg}; json.dump(c,open(CACHE,'w'))
            except Exception as ex: print('SportsGameOdds pull failed (',str(ex)[:80],'): DraftKings from ESPN only')
        sg=c.get('odds') if c.get('day')==today.isoformat() else None
        if odds and odds['games']:
            if sg: odds['books']={b:v for b,v in sg.get('books',{}).items() if b!='DraftKings'}; odds['books'].update({sg['underdog'].get('book','FanDuel'):{k:v for k,v in sg['underdog'].items()}} if sg['underdog'].get('book')!='DraftKings' else {})
        elif sg: odds=sg; print('using saved lines from',c['at'])
        else: odds=odds or {'first_tip':None,'games':[],'underdog':{'book':'DraftKings'},'books':{},'out':[],'yesterday':[]}
        if odds['games'] or os.environ.get('SLATE_DATE'): break
        print('no games on',today,'- moving to the next day'); today+=dt.timedelta(days=1)
    teams=build_stats.teams_str(d,today)
    problems=[]
    if not odds['games']: problems.append('no games found for today')
    tot=[g[4] for g in odds['games'] if g[4] is not None]
    for g in odds['games']:   # a game without a spread/total yet uses a pick'em spread and the slate's average total instead of blocking the update
        if g[3] is None or g[4] is None:
            print(f'warning: no spread/total yet for {g[0]}@{g[1]}, using defaults')
            if g[3] is None: g[3]=0.0
            if g[4] is None: g[4]=round(sum(tot)/len(tot),1) if tot else 229.5
    if problems:
        print('NOT PUBLISHED:', '; '.join(problems)); sys.exit(1)
    # players ruled out by hand (data/out.json: {"YYYY-MM-DD": ["Name", ...]}), since the free odds feed has no injury report
    MANUAL_OUT=json.load(open(os.path.join(ROOT,'data','out.json'),encoding='utf-8')) if os.path.exists(os.path.join(ROOT,'data','out.json')) else {}
    stamp=now.strftime('%b. %-d, %-I:%M %p CT')
    label=dt.datetime.combine(today,dt.time()).strftime('%A, %b. %-d')
    SP=os.path.join(ROOT,'data','staff.json'); STAFF=json.load(open(SP,encoding='utf-8')) if os.path.exists(SP) else {}   # owner's own picks, kept in the Top Plays
    def nfl_look(sp):   # NFL staff picks get the same badge as NBA: team colors and jersey number, from ESPN
        if sp.get('league')!='nfl' or sp.get('tcol'): return
        try:
            import urllib.request
            NF='https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/'
            t=json.load(urllib.request.urlopen(NF+sp['t'].lower(),timeout=20))['team']
            sp['tcol']=[t.get('color') or '6d28d9',t.get('alternateColor') or 'ffffff']
            r=json.load(urllib.request.urlopen(NF+str(t['id'])+'/roster',timeout=20))
            want=re.sub('[^a-z]','',sp['n'].lower())
            for grp in r.get('athletes',[]):
                for a in grp.get('items',[]):
                    if re.sub('[^a-z]','',a.get('displayName','').lower())==want and a.get('jersey'): sp['jersey']=str(a['jersey'])
        except Exception as ex: print('NFL lookup failed for',sp.get('n'),ex)
    for pick in STAFF.get(today.isoformat(),[]): nfl_look(pick)
    fb={'date':today.isoformat(),'label':label,'updated':stamp,'games':odds['games'],
        'teams':teams,'players':players,
        'lines':dict({'date':today.isoformat(),'updated':stamp,'source':'Odds feed','in':'','out':';'.join(odds['out']+MANUAL_OUT.get(today.isoformat(),[])),'q':'','ts':int(time.time())},**odds['underdog']),
        'books':odds['books'],'h2h':'','staff':STAFF.get(today.isoformat(),[])}
    try:   # history vs tonight's opponent, last 10 meetings across this season and the two before
        prev=[build_stats.load(x) for x in sys.argv[2:] if os.path.exists(x)]
        HB=build_stats.boost_adjusted(build_stats.pd.concat([d]+prev,ignore_index=True))   # head-to-head with injury boosts taken out
        fb['h2h']=build_stats.h2h(HB,odds['games'])
        cur_ids=set(d.name)   # any-game engine: history vs every opponent, for players active this season
        ha=build_stats.h2h_all(HB); ha={k:v for k,v in ha.items() if k in cur_ids}
        json.dump(ha,open(os.path.join(ROOT,'data','h2h_all.json'),'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':'))
    except Exception as e: print('h2h skipped:',e)
    try:
        import schedule; schedule.refresh(ROOT, now.date())
    except Exception as e: print('schedule skipped:',e)
    fb['firstTip']=odds.get('first_tip')
    try: fb['jersey'],fb['tcol']=build_stats.looks(d)
    except Exception as e: print('badges skipped:',e)
    yd=set(odds.get('yesterday',[]))
    teams=';'.join(t[:-1]+'1' if t.split('|')[0] in yd else t for t in teams.split(';')); fb['teams']=teams
    b2b={t.split('|')[0] for t in teams.split(';') if t.endswith('|1')}
    for g in fb['games']: g[5]=' '.join(f'{t}: playing on the second night of a back-to-back.' for t in (g[0],g[1]) if t in b2b)
    os.makedirs(os.path.join(ROOT,'data'),exist_ok=True)
    json.dump(fb,open(os.path.join(ROOT,'data','slate.json'),'w',encoding='utf-8'),ensure_ascii=False)
    json.dump(sp,open(os.path.join(ROOT,'data','splits.json'),'w',encoding='utf-8'),ensure_ascii=False)
    p=os.path.join(ROOT,'index.html'); s=open(p,encoding='utf-8').read()
    for tag,obj in (('fbdata',fb),('splitdata',sp)):
        blob=json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
        s,n=re.subn(r'(<script id="%s" type="application/json">).*?(</script>)'%tag,lambda m:m.group(1)+blob+m.group(2),s,count=1,flags=re.S)
        assert n==1, tag
    open(p,'w',encoding='utf-8').write(s)
    # ---- Top 5: compute with the page itself, lock before the first tip, grade past days ----
    top=json.loads(subprocess.run(['node',os.path.join(HERE,'top5.js'),p],capture_output=True,text=True,timeout=180).stdout or '[]')
    try:   # +EV tracker: log every +EV line on tonight's board until its game tips
        import ev_track
        evr=json.loads(subprocess.run(['node',os.path.join(HERE,'ev_rows.js'),p],capture_output=True,text=True,timeout=180).stdout or '[]')
        if evr: ev_track.snapshot(ROOT,today,fb['games'],evr,now)
        ev_track.summarize(ROOT)
    except Exception as ex: print('+EV tracker skipped:',ex)
    rp=os.path.join(ROOT,'data','picks.json')
    hist=json.load(open(rp)) if os.path.exists(rp) else {}
    day=hist.get(today.isoformat())
    tip=odds.get('first_tip')
    # The Top 5 is set in stone by the 11 PM CT run the night before. Later runs only refresh the board.
    lock=dt.datetime.combine(today-dt.timedelta(days=1),dt.time(23,0),ZoneInfo('America/Chicago'))
    if tip: lock=min(lock,dt.datetime.fromisoformat(tip))
    lock_iso=lock.astimezone(dt.timezone.utc).isoformat()
    fb['lockAt']=lock_iso
    started=dt.datetime.now(dt.timezone.utc)>=lock
    if top and not (day and day.get('locked')):
        if not day or not started: hist[today.isoformat()]={'label':label,'picks':top,'locked':started,'first_tip':tip,'lock_at':lock_iso}
        else: hist[today.isoformat()]={'label':label,'picks':top,'locked':True,'first_tip':tip,'lock_at':lock_iso}   # lock with the latest numbers
    # Refreshes between the 11 PM set and the 4 PM final: 12:00 AM and 8:00 AM CT. Each rebuilds the Top 5 once with
    # the props posted since (no games have tipped at these hours). A run that misses its window still catches up later.
    md=hist.get(today.isoformat())
    if md and md.get('locked') and not md.get('final') and today==now.date() and top:
        for key,hr in (('refresh_8am',8),('midnight',0)):
            if now.hour>=hr and not md.get(key) and (key=='refresh_8am' or now.hour<8):
                md['first_set']=md.get('first_set') or md['picks']; md['picks']=top; md[key]=now.isoformat(timespec='minutes')
                if key=='refresh_8am': md.setdefault('midnight','skipped')
                print('REFRESH',key,[x['n'] for x in top]); break
    # 4:00 PM CT final update: rebuild today's locked Top 5 once with the latest lines and injuries.
    # Plays in games that have already tipped stay as they are. After this only an Out before tip changes a play.
    day=hist.get(today.isoformat())
    final_at=now.replace(hour=16,minute=0,second=0,microsecond=0)          # 4:00 PM CT, or 30 min before an earlier first tip
    try:
        ft=dt.datetime.fromisoformat(str(odds.get('first_tip')).replace('Z','+00:00')).astimezone(now.tzinfo)-dt.timedelta(minutes=30)
        if ft.date()==now.date() and ft<final_at: final_at=ft
    except Exception: pass
    if day and day.get('locked') and not day.get('final') and today==now.date() and final_at<=now and now.hour<21 and top:
        try:
            import requests
            sb=requests.get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates='+today.strftime('%Y%m%d'),timeout=20).json()
            T={'NO':'NOP','SA':'SAS','UTAH':'UTA','GS':'GSW','NY':'NYK','WSH':'WAS'}; started=set()
            for e in sb.get('events',[]):
                tip=dt.datetime.fromisoformat(e['date'].replace('Z','+00:00'))
                if e['status']['type']['state']!='pre' or tip<=now+dt.timedelta(minutes=5): started|={T.get(c['team']['abbreviation'],c['team']['abbreviation']) for c in e['competitions'][0]['competitors']}
            gi={}
            for i,g in enumerate(odds['games']): gi[g[0]]=i; gi[g[1]]=i
            keep=[x for x in day['picks'] if x['t'] in started or x.get('result')]; per={}
            for x in keep: per[gi.get(x['t'])]=per.get(gi.get(x['t']),0)+1
            for x in top:
                if len(keep)>=5: break
                if x['t'] in started or any(y['n']==x['n'] for y in keep) or per.get(gi.get(x['t']),0)>=2: continue
                keep.append(x); per[gi.get(x['t'])]=per.get(gi.get(x['t']),0)+1
            day['overnight']=day.get('overnight') or day['picks']; day['picks']=keep
            day['final']=True; day['final_at']=now.isoformat(timespec='minutes')
            print('FINAL 4 PM Top 5:',[x['n'] for x in keep])
        except Exception as e: print('final update failed, will retry:',e)
    # injury rebuild: a new Out on today's slate re-runs the Best 5 for games that haven't tipped (role boosts change)
    if os.environ.get('REBUILD')=='1' and day and day.get('locked') and not day.get('hold') and today==now.date() and top:
        try:
            import requests
            sb=requests.get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates='+today.strftime('%Y%m%d'),timeout=20).json()
            T={'NO':'NOP','SA':'SAS','UTAH':'UTA','GS':'GSW','NY':'NYK','WSH':'WAS'}; gone=set()
            for e in sb.get('events',[]):
                tip_=dt.datetime.fromisoformat(e['date'].replace('Z','+00:00'))
                if e['status']['type']['state']!='pre' or tip_<=now+dt.timedelta(minutes=5): gone|={T.get(c['team']['abbreviation'],c['team']['abbreviation']) for c in e['competitions'][0]['competitors']}
            gi={}
            for i,g in enumerate(odds['games']): gi[g[0]]=i; gi[g[1]]=i
            keep=[x for x in day['picks'] if x['t'] in gone or x.get('result')]; per={}
            for x in keep: per[gi.get(x['t'])]=per.get(gi.get(x['t']),0)+1
            for x in top:
                if len(keep)>=5: break
                if x['t'] in gone or any(y['n']==x['n'] for y in keep) or per.get(gi.get(x['t']),0)>=2: continue
                keep.append(x); per[gi.get(x['t'])]=per.get(gi.get(x['t']),0)+1
            if [x['n']+x['st'] for x in keep]!=[x['n']+x['st'] for x in day['picks']]:
                day.setdefault('rebuilds',[]).append({'at':now.isoformat(timespec='minutes'),'from':[x['n'] for x in day['picks']]})
                day['picks']=keep; print('INJURY REBUILD Best 5:',[x['n'] for x in keep])
        except Exception as e: print('injury rebuild failed:',e)
    # injury re-pick: replace locked plays hurt by a late Out, using fresh numbers, only from games that haven't tipped
    drop={x for x in os.environ.get('REPICK_DROP','').split(';') if x}; skip={x for x in os.environ.get('REPICK_SKIP','').split(';') if x}
    if drop and day and day.get('locked') and not day.get('hold'):
        gi={}
        for i,g in enumerate(odds['games']): gi[g[0]]=i; gi[g[1]]=i
        keep=[x for x in day['picks'] if x['n'] not in drop]; per={}
        for x in keep: per[gi.get(x['t'])]=per.get(gi.get(x['t']),0)+1
        for x in top:
            if len(keep)>=5: break
            if x['t'] in skip or any(y['n']==x['n'] for y in keep) or per.get(gi.get(x['t']),0)>=3: continue
            keep.append(dict(x,repick='Replaced after injury news')); per[gi.get(x['t'])]=per.get(gi.get(x['t']),0)+1
        day['picks']=keep; day.setdefault('repicks',[]).append({'at':now.isoformat(timespec='minutes'),'dropped':sorted(drop)})
        print('REPICK dropped',sorted(drop),'->',[x['n'] for x in keep])
    for k,v in hist.items():
        if not v.get('locked') and (k<today.isoformat() or (k==today.isoformat() and started)): v['locked']=True
    grade(hist,d)
    json.dump(hist,open(rp,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    cur=hist.get(today.isoformat())
    fb['top5']=cur['picks'] if cur else top; fb['top5Locked']=bool(cur and cur.get('locked')); fb['top5Final']=bool(cur and cur.get('final'))
    rec=summary(hist)
    s=open(p,encoding='utf-8').read()
    for tag,obj in (('fbdata',fb),('recdata',rec)):
        blob=json.dumps(obj,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
        s,n=re.subn(r'(<script id="%s" type="application/json">).*?(</script>)'%tag,lambda m:m.group(1)+blob+m.group(2),s,count=1,flags=re.S)
        assert n==1, tag
    open(p,'w',encoding='utf-8').write(s)
    json.dump(fb,open(os.path.join(ROOT,'data','slate.json'),'w',encoding='utf-8'),ensure_ascii=False)
    print('OK', len(odds['games']),'games | Top 5:', ', '.join(f"{x['n']} {x['side']} {x['line']} {x['st']}" for x in fb['top5']), '| record', rec['w'],'-',rec['l'],'-',rec['p'])

COLS={'pts':['points'],'reb':['rebounds'],'ast':['assists'],'tpm':['three_point_field_goals_made'],'pra':['points','rebounds','assists'],
      'pr':['points','rebounds'],'pa':['points','assists'],'ra':['rebounds','assists'],
      'stl':['steals'],'blk':['blocks'],'sb':['steals','blocks']}
def grade(hist,d):
    for k,v in hist.items():
        if not v.get('locked') or v.get('graded'): continue
        day=dt.date.fromisoformat(k); rows=d[d.date==day]
        if rows.empty: continue                        # box scores not in yet
        done=True
        for x in v['picks']:
            if x.get('result'): continue
            if x.get('league')=='nfl': done=False; continue   # graded by grade_live.py from the NFL box score
            team=rows[rows.tm==x['t']]
            if team.empty: done=False; continue        # that game's box score not in yet
            me=team[(team.name==x['n'])&team.played]
            if me.empty: x['result']='V'; continue     # did not play: no action
            a=float(me[COLS[x['st']]].sum(axis=1).iloc[0]); x['actual']=int(a) if a==int(a) else a
            x['result']='P' if a==x['line'] else ('W' if (a>x['line'])==(x['side']=='OVER') else 'L')
        v['graded']=done

def summary(hist):
    days=[];W=L=P=0
    cfg=json.load(open(os.path.join(ROOT,'data','config.json'))) if os.path.exists(os.path.join(ROOT,'data','config.json')) else {}
    start=cfg.get('record_start','')
    for k in sorted(hist,reverse=True):
        if k<start: continue                     # record was reset; earlier nights stay on the results page as an archive
        v=hist[k]
        if not v.get('locked'): continue
        w=sum(x.get('result')=='W' for x in v['picks']); l=sum(x.get('result')=='L' for x in v['picks']); pu=sum(x.get('result')=='P' for x in v['picks'])
        W+=w;L+=l;P+=pu; days.append({'date':k,'label':v.get('label',k),'w':w,'l':l,'p':pu,'picks':v['picks']})
    return {'w':W,'l':L,'p':P,'days':days[:14]}

if __name__=='__main__': main(sys.argv[1])

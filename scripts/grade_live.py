"""Grades locked Top 5 plays from ESPN box scores while games are on, and saves the results.
An Over is a win once it passes the line, an Under a loss once it passes; the rest settle at the final."""
import json, os, re, sys, unicodedata, requests
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API='https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
TEAM={'NO':'NOP','SA':'SAS','UTAH':'UTA','GS':'GSW','NY':'NYK','WSH':'WAS'}
KEYS={'pts':['points'],'reb':['rebounds'],'ast':['assists'],'tpm':['threePointFieldGoalsMade-threePointFieldGoalsAttempted'],
      'pra':['points','rebounds','assists'],'pr':['points','rebounds'],'pa':['points','assists'],'ra':['rebounds','assists'],
      'stl':['steals'],'blk':['blocks'],'sb':['steals','blocks'],'fgm':['fieldGoalsMade-fieldGoalsAttempted'],'pts1q':['points'],'fs':['points','rebounds','assists','steals','blocks','turnovers']}
WT={'fs':{'rebounds':1.2,'assists':1.5,'steals':3,'blocks':3,'turnovers':-1}}   # PrizePicks NBA fantasy score
tm=lambda a:TEAM.get(a,a)
def nm(s):
    s=unicodedata.normalize('NFD',str(s)).encode('ascii','ignore').decode().lower()
    s=re.sub(r'\b(jr|sr|ii|iii|iv)\b\.?','',s); return re.sub('[^a-z]','',s)
get=lambda u:requests.get(u,timeout=20).json()

def summary(hist):   # same as update.py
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

def main():
    pj=os.path.join(ROOT,'data','picks.json'); hist=json.load(open(pj,encoding='utf-8')); changed=False
    for day,v in hist.items():
        if not v.get('locked') or v.get('graded') or all(x.get('result') for x in v['picks']): continue
        for x in v['picks']:      # NFL staff picks (e.g. longest reception): ESPN's NFL box score
            if x.get('league')!='nfl' or x.get('result'): continue
            try:
                NF='https://site.api.espn.com/apis/site/v2/sports/football/nfl/'
                ev=[e for e in get(NF+'scoreboard?dates='+day.replace('-','')).get('events',[]) if x['t'] in [c['team']['abbreviation'] for c in e['competitions'][0]['competitors']]]
                if not ev or ev[0]['status']['type']['state']=='pre': continue
                st=ev[0]['status']['type']['state']; box=get(NF+'summary?event='+ev[0]['id']).get('boxscore',{}).get('players',[])
                key={'lrec':'longReception','recyd':'receivingYards','rec':'receptions'}.get(x['st'])
                val=None
                for t in box:
                    for grp in t.get('statistics',[]):
                        if key not in grp.get('keys',[]): continue
                        for a in grp.get('athletes',[]):
                            if nm(a['athlete']['displayName'])==nm(x['n']): val=float(str(a['stats'][grp['keys'].index(key)]).replace(',','') or 0)
                over=x['side']=='OVER'
                if val is None:
                    if st=='post': x['result']='V'; changed=True
                    continue
                if st=='post': x['result']='P' if val==x['line'] else ('W' if (val>x['line'])==over else 'L')
                elif val>x['line']: x['result']='W' if over else 'L'
                else: continue
                x['actual']=int(val) if val==int(val) else val; changed=True; print(day,x['n'],'NFL',x['st'],'->',x['result'],x['actual'])
            except Exception as ex: print('NFL grading failed for',x['n'],ex)
        games=[]
        for e in get(API+'scoreboard?dates='+day.replace('-','')).get('events',[]):
            games.append({'id':e['id'],'state':e['status']['type']['state'],'teams':[tm(c['team']['abbreviation']) for c in e['competitions'][0]['competitors']]})
        box={}; plays={}
        for x in v['picks']:
            if x.get('result') or x['st'] not in KEYS: continue
            g=next((g for g in games if x['t'] in g['teams']),None)
            if not g or g['state']=='pre': continue
            if g['id'] not in box: sm=get(API+'summary?event='+g['id']); box[g['id']]=sm.get('boxscore',{}).get('players',[]); plays[g['id']]=sm.get('plays',[])
            ath=keys=None
            for t in box[g['id']]:
                if tm(t['team']['abbreviation'])!=x['t'] or not t.get('statistics'): continue
                keys=t['statistics'][0]['keys']
                ath=next((a for a in t['statistics'][0]['athletes'] if nm(a['athlete']['displayName'])==nm(x['n'])),None)
            if not ath or ath.get('didNotPlay') or not ath.get('stats'):
                if g['state']=='post': x['result']='V'; changed=True
                continue
            if x['st']=='pts1q':   # first-quarter points, from the play-by-play
                pl=plays[g['id']]; aid=str(ath['athlete']['id'])
                a=sum(int(p.get('scoreValue') or 0) for p in pl if p.get('scoringPlay') and (p.get('period') or {}).get('number')==1
                      and str((((p.get('participants') or [{}])[0]).get('athlete') or {}).get('id'))==aid)
                q1done=g['state']=='post' or any((p.get('period') or {}).get('number',1)>=2 for p in pl)
                over=x['side']=='OVER'
                if q1done: x['result']='P' if a==x['line'] else ('W' if (a>x['line'])==over else 'L')
                elif a>x['line']: x['result']='W' if over else 'L'
                else: continue
                x['actual']=a; changed=True; print(day,x['n'],'1Q pts ->',x['result'],a); continue
            a=round(sum(float(str(ath['stats'][keys.index(k)]).split('-')[0] or 0)*WT.get(x['st'],{}).get(k,1) for k in KEYS[x['st']] if k in keys),1)
            over=x['side']=='OVER'
            if g['state']=='post': x['result']='P' if a==x['line'] else ('W' if (a>x['line'])==over else 'L')
            elif a>x['line'] and x['st']!='fs': x['result']='W' if over else 'L'
            else: continue
            x['actual']=int(a) if a==int(a) else a; changed=True
            print(day,x['n'],x['side'],x['line'],x['st'],'->',x['result'],x['actual'])
        if all(x.get('result') for x in v['picks']): v['graded']=True; changed=True
    if not changed: print('nothing new'); return
    json.dump(hist,open(pj,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    p=os.path.join(ROOT,'index.html'); s=open(p,encoding='utf-8').read()
    blob=json.dumps(summary(hist),ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
    s,n=re.subn(r'(<script id="recdata" type="application/json">).*?(</script>)',lambda m:m.group(1)+blob+m.group(2),s,count=1,flags=re.S); assert n==1
    open(p,'w',encoding='utf-8').write(s)

def grade_ev():
    """Final-score grading for the +EV tracker (data/ev/*.json), last 4 days."""
    import datetime as dt, ev_track
    d=os.path.join(ROOT,'data','ev')
    if not os.path.isdir(d): return
    cut=(dt.date.today()-dt.timedelta(days=4)).isoformat(); changed=False
    for f in sorted(os.listdir(d)):
        day=f[:-5]
        if not f.endswith('.json') or day<cut: continue
        fp=os.path.join(d,f); D=json.load(open(fp,encoding='utf-8')); P=D['plays']
        if all(x.get('result') for x in P.values()): continue
        try: evs=get(API+'scoreboard?dates='+day.replace('-','')).get('events',[])
        except Exception as ex: print('+EV grading: scoreboard failed',ex); continue
        games=[{'id':e['id'],'state':e['status']['type']['state'],'teams':[tm(c['team']['abbreviation']) for c in e['competitions'][0]['competitors']]} for e in evs]
        box={}; n=0
        for x in P.values():
            if x.get('result') or x['st'] not in KEYS: continue
            g=next((g for g in games if x['t'] in g['teams']),None)
            if not g or g['state']=='pre': continue
            if g['id'] not in box:
                try: box[g['id']]=get(API+'summary?event='+g['id']).get('boxscore',{}).get('players',[])
                except Exception: continue
            ath=keys=None
            for t in box[g['id']]:
                if tm(t['team']['abbreviation'])!=x['t'] or not t.get('statistics'): continue
                keys=t['statistics'][0]['keys']
                ath=next((a for a in t['statistics'][0]['athletes'] if nm(a['athlete']['displayName'])==nm(x['n'])),None)
            if not ath or ath.get('didNotPlay') or not ath.get('stats'):
                if g['state']=='post': x['result']='V'; n+=1
                continue
            a=round(sum(float(str(ath['stats'][keys.index(k)]).split('-')[0] or 0) for k in KEYS[x['st']] if k in keys),1)
            if g['state']!='post' and not (x['side']=='OVER' and a>x['line']): continue   # mid-game: only an Over that got there is decided; Unders wait for the final
            x['actual']=int(a) if a==int(a) else a
            x['result']='P' if a==x['line'] else ('W' if (a>x['line'])==(x['side']=='OVER') else 'L'); n+=1
        if n:
            json.dump(D,open(fp,'w',encoding='utf-8'),ensure_ascii=False,separators=(',',':')); changed=True
            print('+EV tracker:',day,n,'plays graded')
    if changed: ev_track.summarize(ROOT)

if __name__=='__main__':
    main()
    try: grade_ev()
    except Exception as ex: print('+EV grading skipped:',ex)

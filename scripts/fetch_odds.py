"""Tonight's NBA games, spreads, totals and player props from SportsGameOdds (free tier: DraftKings, FanDuel, Caesars, ESPN BET).
The main book (DraftKings) drives the board and Top 5; the others show beside it in each player's price table."""
import os, json, time, unicodedata, re, datetime as dt, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
API='https://api.sportsgameodds.com/v2/events'
CT=ZoneInfo('America/Chicago')
MAIN='draftkings'; OTHERS=['fanduel','caesars','espnbet']
NAMES={'draftkings':'DraftKings','fanduel':'FanDuel','caesars':'Caesars','espnbet':'ESPN BET'}
STATS={'points':'pts','rebounds':'reb','assists':'ast','threePointersMade':'tpm','points+rebounds+assists':'pra',
       'points+rebounds':'pr','points+assists':'pa','rebounds+assists':'ra',
       'steals':'stl','blocks':'blk','steals+blocks':'sb','blocks+steals':'sb'}
FIX={'GS':'GSW','NO':'NOP','NY':'NYK','SA':'SAS','UTAH':'UTA','WSH':'WAS','PHO':'PHX','BRK':'BKN','CHO':'CHA'}

def key(n):
    n=unicodedata.normalize('NFD',str(n)); n=''.join(c for c in n if unicodedata.category(c)!='Mn').lower()
    n=re.sub(r'[^a-z ]','',n); n=re.sub(r'\b(jr|sr|ii|iii|iv)\b','',n); return re.sub(r'\s+',' ',n).strip()
ALIAS={'herb jones':'herbert jones','deuce mcbride':'miles mcbride','cam johnson':'cameron johnson','ronald holland':'ron holland'}

def get(params):
    out=[]; cursor=None
    for _ in range(10):
        q=dict(params); 
        if cursor: q['cursor']=cursor
        req=urllib.request.Request(API+'?'+urllib.parse.urlencode(q),headers={'x-api-key':os.environ['ODDS_API_KEY']})
        with urllib.request.urlopen(req,timeout=60) as r: j=json.load(r)
        if not j.get('success',True): raise RuntimeError(j)
        out+=j.get('data',[]); cursor=j.get('nextCursor')
        if not cursor: break
        time.sleep(7)   # free tier: 10 requests a minute
    return out

def dec(american):
    a=float(american); return round(1+a/100,3) if a>0 else round(1+100/abs(a),3)

def slate(day, known_players):
    start=dt.datetime.combine(day,dt.time(6),CT); end=start+dt.timedelta(hours=24)
    evs=get({'leagueID':'NBA','oddsAvailable':'true','limit':50,
             'startsAfter':start.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
             'startsBefore':end.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
    try:   # yesterday's teams from ESPN's free scoreboard (doesn't count against the odds plan)
        import urllib.request
        T={'NO':'NOP','SA':'SAS','UTAH':'UTA','GS':'GSW','NY':'NYK','WSH':'WAS'}
        u='https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates='+(day-dt.timedelta(days=1)).strftime('%Y%m%d')
        y=json.load(urllib.request.urlopen(u,timeout=20)).get('events',[])
        yday={T.get(c['team']['abbreviation'],c['team']['abbreviation']) for e in y for c in e['competitions'][0]['competitors']}
    except Exception as ex:
        print('yesterday lookup failed, back-to-backs from box scores only:',ex); yday=set()
    kn={key(n):n for n in known_players}
    games=[]; books={b:{} for b in [MAIN]+OTHERS}; unmatched=set(); other=set()
    for e in sorted(evs,key=lambda x:x['status']['startsAt']):
        if e['status'].get('cancelled'): continue
        H=FIX.get(e['teams']['home']['names']['short'],e['teams']['home']['names']['short'])
        A=FIX.get(e['teams']['away']['names']['short'],e['teams']['away']['names']['short'])
        tid={e['teams']['home']['teamID']:H,e['teams']['away']['teamID']:A}
        o=e.get('odds',{})
        def pick(oid,field):
            x=o.get(oid) or {}; bk=(x.get('byBookmaker') or {}).get(MAIN) or {}
            v=bk.get(field) if bk.get('available',True) else None
            if v in (None,''): v=x.get('book'+field[0].upper()+field[1:])
            return float(v) if v not in (None,'') else None
        spread=pick('points-home-game-sp-home','spread'); total=pick('points-all-game-ou-over','overUnder')
        t=dt.datetime.fromisoformat(e['status']['startsAt'].replace('Z','+00:00')).astimezone(CT)
        games.append([A,H,t.strftime('%a %-I:%M%p CT').replace('AM','am').replace('PM','pm'),spread,total,''])
        for oid,x in o.items():
            pid=x.get('playerID')
            if not pid or x.get('periodID')!='game' or x.get('betTypeID')!='ou' or x.get('sideID')!='over': continue
            st=STATS.get(x.get('statID'))
            if not st: other.add(x.get('statID')); continue
            under=o.get(x.get('opposingOddID') or '') or {}
            pl=(e.get('players') or {}).get(pid) or {}
            k=key(pl.get('name','')); k=ALIAS.get(k,k); name=kn.get(k)
            if not name: unmatched.add(pl.get('name',pid)); continue
            for b in books:
                ob=(x.get('byBookmaker') or {}).get(b) or {}; ub=(under.get('byBookmaker') or {}).get(b) or {}
                if not (ob.get('available',True) and ub.get('available',True)): continue
                if not (ob.get('odds') and ub.get('odds') and ob.get('overUnder')) or ob.get('overUnder')!=ub.get('overUnder'): continue
                books[b].setdefault(st,[]).append(f"{name}|{float(ob['overUnder']):g}|{dec(ob['odds'])}|{dec(ub['odds'])}")
    # DraftKings is the main book, unless it has barely posted yet (late-night slates): then the book with the most props leads
    cnt={b:sum(len(v) for v in books[b].values()) for b in books}; top=max(cnt,key=cnt.get)
    lead=MAIN if cnt[MAIN]>=0.6*cnt[top] else top
    if lead!=MAIN: print(f'{NAMES[MAIN]} has {cnt[MAIN]} props vs {NAMES[top]} {cnt[top]}: using {NAMES[top]} as the main book')
    main={st:';'.join(v) for st,v in books[lead].items()}; main['book']=NAMES[lead]
    others={NAMES[b]:{st:';'.join(v) for st,v in books[b].items()} for b in books if b!=lead and books[b]}
    if other: print('player stats offered but not used:',', '.join(sorted(map(str,other))))
    if unmatched: print('names not matched to stats (skipped):',', '.join(sorted(unmatched)))
    tips=[e['status']['startsAt'] for e in evs if not e['status'].get('cancelled')]
    return {'first_tip':min(tips).replace('Z','+00:00') if tips else None,'games':games,'underdog':main,'books':others,'out':[],'yesterday':sorted(yday)}

# ---------------------------------------------------------------------------------------------------------------
# Free DraftKings player props from ESPN's public API (no monthly cap). In each prop pair ESPN lists the Over first,
# which matches DraftKings' "milestone" Over prices exactly (checked Dec 4, 2026).
ESPN_TYPES={'Total Points':'pts','Total Rebounds':'reb','Total Assists':'ast','Total 3-Point Field Goals':'tpm',
            'Total Points, Rebounds, and Assists':'pra','Total Points and Rebounds':'pr','Total Points and Assists':'pa',
            'Total Assists and Rebounds':'ra','Total Steals':'stl','Total Blocks':'blk'}
def _j(u):
    with urllib.request.urlopen(u.replace('http://','https://'),timeout=30) as r: return json.load(r)

def espn_slate(day, known_players):
    T=FIX; T.update({'UTAH':'UTA','WSH':'WAS','NO':'NOP','SA':'SAS','GS':'GSW','NY':'NYK'})
    sb=_j('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates='+day.strftime('%Y%m%d'))
    kn={key(n):n for n in known_players}
    games=[]; main={}; tips=[]; unmatched=set(); names={}
    for e in sorted(sb.get('events',[]),key=lambda x:x['date']):
        c=e['competitions'][0]
        if e['status']['type'].get('name')=='STATUS_POSTPONED': continue
        side={x['homeAway']:x for x in c['competitors']}
        H=T.get(side['home']['team']['abbreviation'],side['home']['team']['abbreviation']); A=T.get(side['away']['team']['abbreviation'],side['away']['team']['abbreviation'])
        spread=total=None
        try:
            od=(c.get('odds') or [{}])[0]; total=float(od['overUnder']) if od.get('overUnder') is not None else None
            m=re.match(r'([A-Z]+)\s+([-+]?\d+(?:\.\d+)?)',od.get('details','') or '')
            if m: ab=T.get(m.group(1),m.group(1)); v=float(m.group(2)); spread=v if ab==H else -v
            elif (od.get('details') or '').upper()=='EVEN': spread=0.0
        except Exception: pass
        t=dt.datetime.fromisoformat(e['date'].replace('Z','+00:00')).astimezone(CT); tips.append(e['date'])
        games.append([A,H,t.strftime('%a %-I:%M%p CT').replace('AM','am').replace('PM','pm'),spread,total,''])
        for s in c['competitors']:   # athlete id -> name, from the team rosters
            try:
                for a in _j(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{s['team']['id']}/roster").get('athletes',[]): names[str(a['id'])]=a.get('displayName','')
            except Exception as ex: print('roster failed',s['team']['abbreviation'],ex)
        base=f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{e['id']}/competitions/{e['id']}/odds/100/propBets"
        items=[]; p=1
        try:
            while True:
                pb=_j(base+f'?limit=1000&page={p}'); items+=pb.get('items',[])
                if p>=pb.get('pageCount',1): break
                p+=1
        except Exception as ex: print('no props yet for',A,'@',H,ex); continue
        pairs={}
        for i in items:
            st=ESPN_TYPES.get((i.get('type') or {}).get('name'))
            if not st or 'athlete' not in i: continue
            aid=re.search(r'athletes/(\d+)',i['athlete']['$ref']).group(1)
            tv=((i.get('current') or {}).get('target') or {}).get('value')
            if tv is None: continue
            pairs.setdefault((aid,st,float(tv)),[]).append(i['odds']['american']['value'])
        for (aid,st,line),pr in pairs.items():
            if len(pr)<2: continue
            nm0=names.get(aid,''); k=key(nm0); k=ALIAS.get(k,k); name=kn.get(k)
            if not name: unmatched.add(nm0 or aid); continue
            try: main.setdefault(st,[]).append(f"{name}|{line:g}|{dec(pr[0])}|{dec(pr[1])}")
            except Exception: pass
    if unmatched: print('ESPN props for players not in the box scores:',', '.join(sorted(unmatched))[:400])
    m={st:';'.join(v) for st,v in main.items()}; m['book']='DraftKings'
    print('ESPN DraftKings props:',sum(len(v) for v in main.values()),'across',len(games),'games')
    return {'first_tip':min(tips).replace('Z','+00:00') if tips else None,'games':games,'underdog':m,'books':{},'out':[],'yesterday':[]}

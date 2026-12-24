"""Season stats from hoopR box scores: players, team defense, back-to-backs, teammate logs, defense by position.
Replaces the Basketball-Reference copy-paste. Output matches the formats the page already reads."""
import pandas as pd, json, unicodedata, re, sys, os, datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__))
FIX={'GS':'GSW','NO':'NOP','NY':'NYK','SA':'SAS','UTAH':'UTA','WSH':'WAS','PHO':'PHX','BRK':'BKN','CHO':'CHA'}
POSL={1:'PG',2:'SG',3:'SF',4:'PF',5:'C'}
def key(n):
    n=unicodedata.normalize('NFD',str(n)); n=''.join(c for c in n if unicodedata.category(c)!='Mn').lower()
    n=re.sub(r'[^a-z ]','',n); n=re.sub(r'\b(jr|sr|ii|iii|iv)\b','',n); return re.sub(r'\s+',' ',n).strip()

def load(box_path):
    d=pd.read_parquet(box_path)
    d=d[d.season_type.astype(str).isin(['2','regular','Regular Season'])].copy()
    d['tm']=d.team_abbreviation.replace(FIX); d['op']=d.opponent_team_abbreviation.replace(FIX)
    pos=json.load(open(os.path.join(HERE,'pos_bbref.json'),encoding='utf-8'))
    bb={key(n):n for n in pos}; bb['ronald holland']='Ron Holland'
    d['name']=[bb.get(key(n),n) for n in d.athlete_display_name]
    d['pos']=[pos.get(bb.get(key(n),''),None) for n in d.athlete_display_name]
    fb={'G':2,'F':3,'C':5,'PG':1,'SG':2,'SF':3,'PF':4}
    d['pos']=[int(p) if p==p and p else fb.get(str(a),3) for p,a in zip(d.pos,d.athlete_position_abbreviation)]
    d['played']=(~d.did_not_play.fillna(False).astype(bool))&(d.minutes.fillna(0)>0)
    for c in ['minutes','points','rebounds','assists','three_point_field_goals_made','steals','blocks']: d[c]=d[c].fillna(0)
    d['date']=pd.to_datetime(d.game_date).dt.date
    return d

def players_str(d):
    P=d[d.played]; last=P.sort_values('date').groupby('name').tail(1).set_index('name')
    g=P.groupby('name').agg(g=('game_id','nunique'),mn=('minutes','mean'),pts=('points','mean'),reb=('rebounds','mean'),ast=('assists','mean'),tpm=('three_point_field_goals_made','mean'),stl=('steals','mean'),blk=('blocks','mean'),pos=('pos','first'))
    g=g.sort_values('pts',ascending=False); out=[]
    for n,r in g.iterrows():
        out.append(f"{n}|{last.loc[n,'tm']}|{POSL.get(int(r.pos),'SF')}|{int(r.g)}|{r.mn:.1f}|{r.pts:.1f}|{r.reb:.1f}|{r.ast:.1f}|{r.tpm:.1f}|{r.stl:.2f}|{r.blk:.2f}")
    return ';'.join(out)

def teams_str(d, slate_date):
    gm=d.drop_duplicates(['game_id','tm'])[['game_id','tm','team_score','opponent_team_score','date']]
    pg=d.groupby(['game_id','tm'])[['rebounds','assists','steals','blocks']].sum().reset_index()
    opp=pg.rename(columns={'tm':'op','rebounds':'oreb','assists':'oast','steals':'ostl','blocks':'oblk'})
    gm=gm.merge(d.drop_duplicates(['game_id','tm'])[['game_id','tm','op']],on=['game_id','tm']).merge(opp,on=['game_id','op'])
    t=gm.groupby('tm').agg(ppg=('team_score','mean'),opp=('opponent_team_score','mean'),oreb=('oreb','mean'),oast=('oast','mean'),ostl=('ostl','mean'),oblk=('oblk','mean'),last=('date','max'))
    rk=lambda c:t[c].rank(method='min').astype(int)
    t['r1'],t['r2'],t['r3'],t['r4'],t['r5']=rk('opp'),rk('oreb'),rk('oast'),rk('ostl'),rk('oblk')
    y=slate_date-dt.timedelta(days=1)
    return ';'.join(f"{k}|{r.ppg:.1f}|{r.opp:.1f}|{r.r1}|{r.r2}|{r.r3}|{1 if r['last']==y else 0}|{r.r4}|{r.r5}" for k,r in t.sort_values('ppg',ascending=False).iterrows())

def splits(d):
    P=d[d.played]; logs={}
    for t,g in d.groupby('tm'):
        gm=g[['game_id','date','op','home_away']].drop_duplicates('game_id').sort_values('date'); gi={x:i for i,x in enumerate(gm.game_id)}; pl={}
        for _,r in g[g.played].iterrows():
            a=pl.setdefault(r['name'],[0]*len(gm)); a[gi[r.game_id]]=[int(round(r.minutes)),int(r.points),int(r.rebounds),int(r.assists),int(r.three_point_field_goals_made),int(r.steals),int(r.blocks)]
        logs[t]={'g':[[x.strftime('%m-%d'),o,'@' if h=='away' else 'v'] for x,o,h in zip(gm.date,gm.op,gm.home_away)],'p':pl}
    cols=['points','rebounds','assists','three_point_field_goals_made','steals','blocks']
    # defense vs position group: guards (PG/SG), forwards (SF/PF), centers. Bigger samples than five slots, and
    # it matches how teams actually defend (switching guards, swapping forwards).
    P=P.assign(grp=P.pos.map({1:'G',2:'G',3:'F',4:'F',5:'C'}).fillna('F'))
    gp=P.groupby(['op','game_id','grp'])[cols].sum().reset_index(); ng=d.groupby('tm').game_id.nunique(); dvp={}
    for t in ng.index:
        x=gp[gp.op==t]; dvp[t]={g:[round(float(v),2) for v in x[x.grp==g][cols].sum()/ng[t]] for g in ('G','F','C')}
        dvp[t]['n']=int(ng[t])
    return {'asof':str(d.date.max()),'games':int(d.game_id.nunique()),'logs':logs,'dvp':dvp}

if __name__=='__main__':
    d=load(sys.argv[1]); sd=dt.date.fromisoformat(sys.argv[2])
    ps=players_str(d); ts=teams_str(d,sd)
    print(len(ps.split(';')),'players |',ts[:300])
    for n in ['Tyrese Maxey','Scottie Barnes','Alperen Şengün','Kyle Kuzma']:
        print([x for x in ps.split(';') if x.startswith(n)])

H2HCOLS=['points','rebounds','assists','steals','blocks','three_point_field_goals_made']
def boost_adjusted(hist):
    """Takes the role boost back out of every game a player played while a key teammate sat.
    Key teammate: 15+ points, or 28+ minutes and 10+ points, a game for that team that season (5+ games). The missing production is
    shared out the same way the engine's role boost does it: about half goes to the players who did play, in
    proportion to their share of the team's output, so a game with a star out counts for what it would have been."""
    P=hist[hist.played].copy()
    if 'season' not in P: P['season']=0
    av=P.groupby(['season','tm','name']).agg(gp=('game_id','nunique'),pts=('points','mean'),mn=('minutes','mean'),
        **{c:(c,'mean') for c in H2HCOLS if c!='points'}).reset_index()
    key=av[(av.gp>=5)&((av.pts>=15)|((av.mn>=28)&(av.pts>=10)))]
    team=P.groupby(['season','tm','game_id'])[H2HCOLS].sum().reset_index().groupby(['season','tm'])[H2HCOLS].mean()
    games=P[['season','tm','game_id','date']].drop_duplicates(['tm','game_id'])
    played=P.groupby(['tm','game_id']).name.apply(set)
    rows=[]
    for (se,tm),k in key.groupby(['season','tm']):
        if (se,tm) not in team.index: continue
        tt=team.loc[(se,tm)]; kk=k.set_index('name')
        gs=games[(games.season==se)&(games.tm==tm)]
        # a key player who had not joined yet / had left is not "missing": only count games between his first and last for this team
        span=P[(P.season==se)&(P.tm==tm)&(P.name.isin(kk.index))].groupby('name').date.agg(['min','max'])
        for _,g in gs.iterrows():
            on=played.get((tm,g.game_id),set())
            miss=[n for n in kk.index if n not in on and n in span.index and span.loc[n,'min']<=g.date<=span.loc[n,'max']]
            if not miss: continue
            r={'tm':tm,'game_id':g.game_id,'nmiss':len(miss)}
            for c in H2HCOLS:
                m=float(kk.loc[miss,'pts' if c=='points' else c].sum()); base=float(tt[c])
                r['b_'+c]=min(.3,.5*m/max(base-m,1e-6)) if base>m else .3
            rows.append(r)
    if not rows:
        for c in H2HCOLS: P['a_'+c]=P[c]
        P['boosted']=False; return P
    B=pd.DataFrame(rows)
    P=P.merge(B,on=['tm','game_id'],how='left')
    for c in H2HCOLS: P['a_'+c]=P[c]/(1+P['b_'+c].fillna(0))
    P['boosted']=P.nmiss.fillna(0)>0
    return P

def _h2hrow(m):
    return f"{len(m)}|{m.a_points.mean():.1f}|{m.a_rebounds.mean():.1f}|{m.a_assists.mean():.1f}|{m.a_steals.mean():.2f}|{m.a_blocks.mean():.2f}|{m.a_three_point_field_goals_made.mean():.2f}|{int(m.boosted.sum())}"

def h2h(hist, games):
    """Each player's last 10 regular-season games against tonight's opponent (any team he played for).
    hist: load() frames for this season and earlier ones, concatenated. Returns 'name|g|pts|reb|ast;...'"""
    opp={}
    for g in games: opp[g[0]]=g[1]; opp[g[1]]=g[0]
    P=(hist if 'a_points' in hist else boost_adjusted(hist)).sort_values('date')
    cur=P.groupby('name').tail(1).set_index('name')['tm']          # each player's current team
    out=[]
    for n,t in cur.items():
        if t not in opp: continue
        m=P[(P.name==n)&(P.op==opp[t])].tail(10)
        if m.empty: out.append(f'{n}|0'); continue
        raw='/'.join(f"{int(r.points)},{int(r.rebounds)},{int(r.assists)},{int(r.steals)},{int(r.blocks)}" for r in m.itertuples())   # each meeting, for hit rates vs tonight's line
        out.append(f"{n}|{_h2hrow(m)}|{raw}")
    return ';'.join(out)

def h2h_all(hist):
    """Every player's last 10 regular-season games against each opponent (any team he played for), for the any-game engine.
    {name: {OPP: 'g|pts|reb|ast|stl|blk'}}"""
    P=(hist if 'a_points' in hist else boost_adjusted(hist)).sort_values('date')
    cur=set(P[P.season==P.season.max()].name)
    P=P[P.name.isin(cur)].groupby(['name','op']).tail(10)
    out={}
    for (n,o),m in P.groupby(['name','op']): out.setdefault(n,{})[o]=_h2hrow(m)
    return out

def looks(d):
    """Jersey numbers (latest game) and team colors, for the Top 10 player badges."""
    last=d.sort_values('date').groupby('name').tail(1)
    jersey={r['name']:str(r.athlete_jersey) for _,r in last.iterrows() if r.athlete_jersey==r.athlete_jersey and str(r.athlete_jersey) not in ('','None','nan')}
    t=d.sort_values('date').groupby('tm').tail(1)
    colors={r.tm:[str(r.team_color or '6d28d9'),str(r.team_alternate_color or 'ffffff')] for _,r in t.iterrows()}
    return jersey,colors

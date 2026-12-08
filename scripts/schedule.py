"""Full NBA regular-season schedule from ESPN's public team schedules -> data/schedule.json.
{"season":2027,"updated":"2026-12-07","days":{"2026-12-08":[["BOS","NYK","6:30pm CT","401..."],...]}} (away, home, tip in Central time, ESPN id)."""
import json, os, datetime as dt, urllib.request
from zoneinfo import ZoneInfo
CT = ZoneInfo('America/Chicago')
FIX = {'GS': 'GSW', 'NY': 'NYK', 'NO': 'NOP', 'SA': 'SAS', 'UTAH': 'UTA', 'WSH': 'WAS', 'PHO': 'PHX', 'BRK': 'BKN'}
def get(u):
    with urllib.request.urlopen(u, timeout=30) as r: return json.load(r)
def build(season):
    teams = get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams')['sports'][0]['leagues'][0]['teams']
    seen, days = set(), {}
    for t in teams:
        tid = t['team']['id']
        for st in (2,):
            try: ev = get(f'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/schedule?season={season}&seasontype={st}').get('events', [])
            except Exception as ex: print('schedule failed for', t['team']['abbreviation'], ex); continue
            for e in ev:
                if e['id'] in seen: continue
                c = e['competitions'][0]; side = {x['homeAway']: x for x in c['competitors']}
                if 'home' not in side or 'away' not in side: continue
                ab = lambda s: FIX.get(s['team']['abbreviation'], s['team']['abbreviation'])
                when = dt.datetime.fromisoformat(e['date'].replace('Z', '+00:00')).astimezone(CT)
                tbd = (c.get('timeValid') is False)
                seen.add(e['id'])
                days.setdefault(when.date().isoformat(), []).append([ab(side['away']), ab(side['home']), 'TBD' if tbd else when.strftime('%-I:%M%p CT').replace('AM', 'am').replace('PM', 'pm'), e['id'], when.strftime('%H%M')])
    for d in days: days[d] = [g[:4] for g in sorted(days[d], key=lambda g: (g[4], g[1]))]
    return {'season': season, 'updated': dt.datetime.now(CT).date().isoformat(), 'games': len(seen), 'days': dict(sorted(days.items()))}
def refresh(root, today):
    p = os.path.join(root, 'data', 'schedule.json')
    old = json.load(open(p)) if os.path.exists(p) else {}
    if old.get('updated') == today.isoformat(): return
    season = today.year + 1 if today.month >= 8 else today.year
    new = build(season)
    if new['games'] >= 1000 or new['games'] >= old.get('games', 0):   # never replace a full schedule with a partial pull
        json.dump(new, open(p, 'w'), separators=(',', ':')); print('schedule:', new['games'], 'games over', len(new['days']), 'days')
    else: print('schedule pull looked partial (', new['games'], 'games); kept the saved one')
if __name__ == '__main__':
    refresh(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), dt.datetime.now(CT).date())

"""Private top 25 for the owner (never published on the site).
Standing rules: one play per player, no steals/blocks/steals+blocks, prices between -220 and +100 only.
Run: NODE_PATH=/tmp/jsd/node_modules python3 scripts/top25.py"""
import json, subprocess, os, sys
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
s = open(os.path.join(R, 'index.html')).read()
for a, b in [("if(pb<.62)return;", "if(pb<.5)return;"), ("if(pModel<.55)return;", "if(pModel<.52)return;"),
             ("cand.forEach(function(c){if(out.length>=5||seen[c.r.n]||(pg[c.gi]||0)>=3)return;seen[c.r.n]=1;",
              "cand.forEach(function(c){if(out.length>=40||seen[c.r.n]||/^(stl|blk|sb)$/.test(c.r.st)||c.r.mult<1.4545||c.r.mult>2.0)return;seen[c.r.n]=1;")]:
    assert a in s, a; s = s.replace(a, b, 1)
s = s.replace("(STAFF||[]).forEach(function(sp){", "([]).forEach(function(sp){", 1)
open('/tmp/i25.html', 'w').write(s)
out = subprocess.run(['node', os.path.join(R, 'scripts/top5.js'), '/tmp/i25.html', '--model'], cwd=R, capture_output=True, text=True, env=dict(os.environ, NODE_PATH=os.environ.get('NODE_PATH', '/tmp/jsd/node_modules')))
if not out.stdout.strip(): sys.exit(out.stderr[-800:])
T = json.loads(out.stdout)
am = lambda d: round(-100 / (d - 1)) if d < 2 else '+' + str(round((d - 1) * 100))
for i, x in enumerate(T[:int(sys.argv[1]) if len(sys.argv) > 1 else 30], 1):
    print(i, x['n'], x['t'], x['side'], x['line'], x['st'], am(x['mult']), round(x['p'] * 100), round(x.get('pm', 0) * 100), x.get('m'), x['proj'])

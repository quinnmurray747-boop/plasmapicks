// Loads the built page in a headless DOM and prints every +EV line on tonight's board (the same numbers the +EV tab shows).
const {JSDOM,VirtualConsole}=require('jsdom');const fs=require('fs');
const vc=new VirtualConsole();
const dom=new JSDOM(fs.readFileSync(process.argv[2],'utf8'),{runScripts:'dangerously',pretendToBeVisual:true,virtualConsole:vc,url:'https://plasmapicks.com/'});
let tries=0;(function wait(){const f=dom.window.__udRows,r=f&&f();
  if(r&&r.length){process.stdout.write(JSON.stringify(r.filter(x=>x.ev>0).map(x=>({n:x.n,t:x.t,st:x.st,side:x.side,line:x.line,mult:+x.mult.toFixed(3),p:+x.p.toFixed(4),fair:+x.fair.toFixed(4),ev:+x.ev.toFixed(2),proj:+x.proj.toFixed(2)}))));process.exit(0)}
  if(++tries>60){process.stdout.write('[]');process.exit(0)}
  setTimeout(wait,500)})();

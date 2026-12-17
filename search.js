{
const $=id=>document.getElementById(id),q=$('q'),hits=$('hits'),card=$('card'),quick=$('quick');
let db=null,wait=null,found=[],on=-1;
const norm=s=>String(s||'').toUpperCase().replace(/臺/g,'台').replace(/[\s.,\-／/’'＊*]/g,'');
const load=()=>wait||(wait=fetch('data/stocks.json').then(r=>{if(!r.ok)throw r.status;return r.json()}).then(d=>{
  d.rows.forEach(r=>{r.K=norm(r.c);r.N=norm(r.n);r.Z=norm(r.z);r.W=(r.n+' '+(r.z||'').replace(/、/g,' ')).split(/\s+/).map(norm)});db=d;return d}).catch(e=>{wait=null;throw e}));
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const dir=g=>g>0?'up':g<0?'down':'flat';
const pct=g=>(g>0?'▲ ':g<0?'▼ ':'— ')+Math.abs(g).toFixed(2)+'%';
const isTW=r=>r.m==='上市'||r.m==='上櫃';
const money=v=>v.toLocaleString('en-US',{maximumFractionDigits:0});
const price=v=>v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:Math.abs(v)<1?4:2});
const label=r=>r.z?r.z.split('、')[0]:r.n;
const score=(r,k)=>r.K===k?0:r.Z===k||r.N===k?1:r.K.startsWith(k)?2:r.N.startsWith(k)||r.Z.startsWith(k)?3:(/^[A-Z0-9]+$/.test(k)&&!/^\d/.test(k)?r.W.some(w=>w.startsWith(k)):r.Z.includes(k)||r.N.includes(k))?4:9;
const search=t=>{const k=norm(t);if(!k)return[];return db.rows.map((r,i)=>[score(r,k),i,r]).filter(x=>x[0]<9).sort((a,b)=>a[0]-b[0]||a[1]-b[1]).slice(0,8).map(x=>x[2])};
const close=()=>{hits.hidden=true;on=-1;q.setAttribute('aria-expanded','false');q.removeAttribute('aria-activedescendant')};
const mark=i=>{on=i;[...hits.children].forEach((e,j)=>e.setAttribute('aria-selected',j===i));if(i>=0){q.setAttribute('aria-activedescendant','h'+i);hits.children[i].scrollIntoView({block:'nearest'})}};
const list=()=>{hits.textContent='';if(!q.value.trim()){close();return}
  if(!found.length){const li=el('li','none','找不到「'+q.value.trim()+'」。試試股票代號，或換成公司簡稱。');hits.append(li)}
  found.forEach((r,i)=>{const li=el('li');li.id='h'+i;li.setAttribute('role','option');const b=el('b',null,label(r));b.append(el('small',null,r.c+'，'+r.m));li.append(b);
    if(r.g!=null)li.append(el('span','p '+dir(r.g),pct(r.g)));li.addEventListener('pointerdown',e=>e.preventDefault());li.addEventListener('click',()=>pick(r));hits.append(li)});
  hits.hidden=false;q.setAttribute('aria-expanded','true')};
const when=r=>{const tw=isTW(r),o={timeZone:tw?'Asia/Taipei':'America/New_York',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'};
  const p=Object.fromEntries(new Intl.DateTimeFormat('en-US',o).formatToParts(new Date(r.t*1000)).map(x=>[x.type,x.value]));
  const day=t=>new Date(t*1000).toLocaleDateString('en-US',{timeZone:o.timeZone});const open=(tw?db.tw:db.us)&&day(r.t)===day(Math.max(...db.rows.filter(x=>x.m===r.m&&x.t).map(x=>x.t)));
  return[(tw?'':'美東時間 ')+p.month+'/'+p.day+(open?' 盤中 '+p.hour+':'+p.minute:' 收盤'),open]};
const fact=(dl,t,v,note)=>{const d=el('div');d.append(el('dt',null,t),el('dd',null,v),el('small',null,note));dl.append(d)};
const show=r=>{card.textContent='';const a=el('article'),h=el('h3',null,label(r));h.append(el('small',null,r.c+'，'+r.m+(r.s?'，'+r.s:'')));a.append(h);
  if(r.z&&norm(r.z)!==r.N)a.append(el('p','note',r.n));
  if(r.p==null)a.append(el('p','say','這檔目前沒有可信的報價，可能是成交很少，或資料還在核對。可以點下面的連結看最新資訊。'));
  else{const[t,open]=when(r),v=el('p','big');v.append(el('strong',null,(isTW(r)?'':'$')+price(r.p)),el('span',dir(r.g),pct(r.g)));a.append(v,el('p','note',t+(isTW(r)?'，單位：新台幣':'，單位：美元')));
    const now=100000*(1+r.g/100),d=Math.round(now-100000);
    a.append(el('p','say',d===0?'和前一個交易日相比幾乎沒有變化。':'如果前一個交易日持有 10 萬元的這檔'+(/ETF/.test(r.m)||/^00/.test(r.c)?' ETF':'股票')+'，'+(open?'到現在':'到收盤')+'帳面大約'+(d>0?'多':'少')+' '+money(Math.abs(d))+' 元'+(r.x?'（已排除配息影響）。':isTW(r)?'。':'，還沒算匯率變化。')));
    if(r.x)a.append(el('p','tip','今天除息，每股配 '+r.x+' 元。股價會先扣掉這筆配息再開始交易，所以價格看起來比昨天低，不全是下跌。'))}
  const dl=el('dl');
  if(r.pe)fact(dl,'本益比',r.pe.toFixed(1)+' 倍','股價大約是每股一年獲利的幾倍');
  if(r.dy)fact(dl,'殖利率',r.dy.toFixed(2)+'%','最近公布的股利占股價多少，以後不一定一樣');
  if(r.pb)fact(dl,'股價淨值比',r.pb.toFixed(2)+' 倍','股價大約是每股帳面價值的幾倍');
  if(r.cap)fact(dl,'公司市值',r.cap>=10000?(r.cap/10000).toFixed(2)+' 兆美元':money(r.cap)+' 億美元','買下整間公司大約要多少錢');
  if(dl.children.length){a.append(dl);if(r.xd){const[,m,d]=r.xd.split('-');a.append(el('p','note','以上比率由證交所以 '+ +m+'/'+ +d+' 收盤價計算。'))}}
  const l=el('a','more','到 Yahoo 看最新報價和新聞');l.href=isTW(r)?'https://tw.stock.yahoo.com/quote/'+encodeURIComponent(r.y):'https://finance.yahoo.com/quote/'+encodeURIComponent(r.y);l.target='_blank';l.rel='noopener';a.append(l);
  a.append(el('p','note','只整理公開資料，不代表推薦買賣。'));card.append(a)};
const pick=r=>{q.value=label(r);close();q.blur();show(r);try{history.replaceState(null,'','#'+(isTW(r)?'tw-':'us-')+r.c.toLowerCase())}catch(e){}};
const fail=()=>{card.textContent='';card.append(el('p','say','股票資料沒有載入成功，請檢查網路後再試一次。'))};
const go=()=>{if(!q.value.trim()){close();return}const v=q.value;load().then(()=>{if(v===q.value){found=search(v);list()}}).catch(fail)};
q.addEventListener('focus',()=>{load().catch(()=>{});q.select();if(innerWidth<700)setTimeout(()=>$('find').scrollIntoView({block:'start'}),250)});q.addEventListener('input',go);q.addEventListener('blur',()=>setTimeout(close,120));
q.addEventListener('keydown',e=>{const n=found.length;
  if(e.key==='ArrowDown'&&n){e.preventDefault();mark((on+1)%n)}else if(e.key==='ArrowUp'&&n){e.preventDefault();mark((on-1+n)%n)}
  else if(e.key==='Enter'&&!e.isComposing){e.preventDefault();load().then(()=>{found=search(q.value);const r=found[Math.max(on,0)];r?pick(r):list()}).catch(fail)}else if(e.key==='Escape')close()});
[['tw','2330','台積電'],['tw','0050','0050'],['tw','2317','鴻海'],['us','NVDA','輝達'],['us','AAPL','蘋果'],['us','VOO','VOO']].forEach(([m,c,n])=>{const b=el('button',null,n);b.type='button';
  b.addEventListener('click',()=>load().then(()=>{const r=db.rows.find(r=>r.c===c&&isTW(r)===(m==='tw'));r&&pick(r)}).catch(fail));quick.append(b)});
const fromHash=()=>{const m=/^#(tw|us)-([a-z0-9-]+)$/.exec(location.hash);if(m)load().then(()=>{const r=db.rows.find(r=>r.c.toLowerCase()===m[2]&&isTW(r)===(m[1]==='tw'));if(r){q.value=label(r);show(r);$('find').scrollIntoView()}}).catch(fail)};
addEventListener('hashchange',fromHash);fromHash();
}

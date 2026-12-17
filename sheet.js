{
const D=JSON.parse(document.getElementById('mdata').textContent),dlg=document.getElementById('sheet'),T=document.getElementById('st'),B=document.getElementById('sb');
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const n0=v=>Math.round(v).toLocaleString('en-US'),day=n=>new Date(Math.floor(n/1e4),Math.floor(n/100)%100-1,n%100);
const md=(n,m)=>m?Math.floor(n/1e4)+'/'+Math.floor(n/100)%100:(Math.floor(n/100)%100)+'/'+n%100;
const F={usd:v=>v.toFixed(2),jpy:v=>v.toFixed(4),aud:v=>v.toFixed(2),gold:n0,oil:v=>v.toFixed(2),vix:v=>v.toFixed(1)};
const FX={usd:['美元',1000],jpy:['日圓',100000],aud:['澳幣',1000]};
const item=k=>{const m=D.macro.find(x=>x.k===k);if(m)return{k,n:m.n,g:m.g,s:{'':m.s},f:F[k]};const b=D.bonds.find(x=>x.k===k);return b&&{k,n:b.n+'公債殖利率',bond:b,s:b.s,f:v=>v.toFixed(2)+'%',m:b.m}};
const cut=(s,days)=>{const from=new Date(day(s.d[s.d.length-1]));from.setDate(from.getDate()-days);let i=s.d.findIndex(d=>day(d)>=from);return{d:s.d.slice(i),v:s.v.slice(i)}};
const ago=(s,days)=>{const t=new Date(day(s.d[s.d.length-1]));t.setDate(t.getDate()-days);let r=null;s.d.forEach((d,i)=>{if(day(d)<=t)r=s.v[i]});return r};
const chart=(s,it)=>{const n=s.v.length,hi=Math.max(...s.v),lo=Math.min(...s.v),sp=hi-lo||1,x=i=>i/(n-1)*100,y=v=>4+(hi-v)/sp*92;
  const f=el('figure','chart'),pl=el('div','plot');f.tabIndex=0;f.setAttribute('aria-label','走勢圖，最高 '+it.f(hi)+'，最低 '+it.f(lo)+'，目前 '+it.f(s.v[n-1])+'。可用左右鍵逐日查看');
  const mk=(i,v)=>{const p=x(i),e=el('span','mk '+(p<15?'l':p>85?'r':'c'),it.f(v));e.style.left=p+'%';return e};
  const pts=s.v.map((v,i)=>x(i).toFixed(2)+','+y(v).toFixed(2)).join(' ');
  pl.innerHTML='<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polygon points="0,100 '+pts+' 100,100"/><polyline points="'+pts+'"/></svg>';
  const dot=el('i','dot');dot.style.cssText='left:100%;top:'+y(s.v[n-1])+'%';const cu=el('i','cur'),o=el('output');cu.hidden=o.hidden=true;pl.append(dot,cu,o);
  let k=n-1;const show=i=>{k=Math.max(0,Math.min(n-1,i));cu.hidden=o.hidden=false;cu.style.left=x(k)+'%';cu.style.setProperty('--y',y(s.v[k])+'%');o.textContent=md(s.d[k],it.m)+'　'+it.f(s.v[k]);o.style.left=Math.max(18,Math.min(82,x(k)))+'%'},hide=()=>{cu.hidden=o.hidden=true};
  const at=e=>{const r=pl.getBoundingClientRect();show(Math.round((e.clientX-r.left)/r.width*(n-1)))};
  pl.addEventListener('pointermove',at);pl.addEventListener('pointerdown',at);pl.addEventListener('pointerleave',hide);f.addEventListener('blur',hide);
  f.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();show(k+(e.key==='ArrowLeft'?-1:1))}});
  const c=el('figcaption');c.append(el('span',null,md(s.d[0],it.m)),el('span',null,md(s.d[n-1],it.m)));f.append(mk(s.v.indexOf(hi),hi),pl,mk(s.v.indexOf(lo),lo),c);return f};
const tabs=(names,cur,fn,label)=>{const w=el('div','tabs');w.setAttribute('role','group');w.setAttribute('aria-label',label);names.forEach(t=>{const b=el('button',null,t);b.type='button';b.setAttribute('aria-pressed',t===cur);b.addEventListener('click',()=>fn(t));w.append(b)});return w};
const where=(s,it,label)=>{const now=s.v[s.v.length-1],hi=Math.max(...s.v),lo=Math.min(...s.v),p=hi===lo?50:(now-lo)/(hi-lo)*100,w=el('div','pos');
  const bar=el('div','bar'),i=el('i');i.style.left=p+'%';bar.append(i);const l=el('p','ends');l.append(el('span',null,'最低 '+it.f(lo)+'（'+md(s.d[s.v.indexOf(lo)],it.m)+'）'),el('span',null,'最高 '+it.f(hi)+'（'+md(s.d[s.v.indexOf(hi)],it.m)+'）'));
  const lower=s.v.filter(v=>v<now).length/(s.v.length-1)*100;
  w.append(bar,l,el('p','say',now===lo?'現在是近 '+label+'最低。':now===hi?'現在是近 '+label+'最高。':'近 '+label+(it.m?'的月份':'的交易日')+'裡，有 '+Math.round(lower)+'% 比現在低。'));return w};
const field=(id,label,v)=>{const l=el('label',null,label),i=el('input');i.id=id;i.inputMode='decimal';i.autocomplete='off';i.value=v;l.htmlFor=id;const d=el('div','f');d.append(l,i);return[d,i]};
const read=i=>{const v=parseFloat(i.value.replace(/[,\s]/g,''));return isFinite(v)&&v>=0?v:null};
const convert=(box,unit,start,rate,note)=>{const[a,x]=field('ca',unit,n0(start)),[b,y]=field('cb','台幣',n0(start*rate));const w=el('div','conv');w.append(a,el('span','eq','＝'),b);
  x.addEventListener('input',()=>{const v=read(x);y.value=v==null?'':n0(v*rate);note(v)});y.addEventListener('input',()=>{const v=read(y);x.value=v==null?'':(v/rate).toLocaleString('en-US',{maximumFractionDigits:2});note(v==null?null:v/rate)});box.append(w)};
const useful=(it,s)=>{const x=el('section','use'),now=s.v[s.v.length-1],h=t=>x.append(el('h3',null,t)),p=(t,c)=>{const e=el('p',c,t);x.append(e);return e};
  if(FX[it.k]){const[u,start]=FX[it.k],m=ago(s,30);h('換算看看');const say=el('p','say');const note=v=>{if(!v||m==null){say.textContent='';return}const d=Math.round(v*(now-m));say.textContent='同樣換 '+v.toLocaleString('en-US',{maximumFractionDigits:2})+' '+u+'，'+(d===0?'和一個月前差不多。':'比一個月前'+(d>0?'多':'少')+'付約 '+n0(Math.abs(d))+' 元台幣。')};
    convert(x,u,start,now,note);note(start);x.append(say);p('用市場中間價估算。銀行賣給你會貴一點，請以牌告匯率為準。','note')}
  else if(it.k==='gold'&&D.usd){const g=now*D.usd/31.1035*3.75;h('換成台灣的單位');p('每台錢約 '+n0(g)+' 元台幣','num');const m=ago(s,30),say=el('p','say');convert(x,'台錢',1,g,()=>{});
    if(m!=null){const c=(now/m-1)*100;say.textContent='國際金價比一個月前'+(c>0?'高':'低')+' '+Math.abs(c).toFixed(1)+'%。'}x.append(say);p('用國際期貨價和匯率換算的純金價格。銀樓賣價會再加工錢和利潤，賣回時也會打折。','note')}
  else if(it.k==='oil'&&D.usd){const l=now*D.usd/158.987,m=ago(s,30);h('換成一公升');p('每公升原油約 '+l.toFixed(1)+' 元台幣','num');
    if(m!=null){const c=(now/m-1)*100;p('油價比一個月前'+(c>0?'高':'低')+' '+Math.abs(c).toFixed(1)+'%。油價上漲，通常會慢慢反映在加油、運費和物價上。','say')}p('這只是原油本身，加油站的價格還包含煉製、運輸和稅。','note')}
  else if(it.k==='vix'){h('這個數字怎麼看');p('上下約 '+(now/Math.sqrt(12)).toFixed(1)+'%','num');p('選擇權價格反映，市場預期美國標普 500 指數未來一個月大約在這個範圍內波動，實際落在範圍內的機會約三分之二。','say');p('它只反映波動大小，不代表會漲還是會跌。','note')}
  else if(it.bond){const ten=it.s['10 年'],y=ten.v[ten.v.length-1];
    if(it.k==='us'&&it.s['2 年']){const a=it.s['2 年'],d=y-a.v[a.v.length-1];h('長短天期的差距');p((d>=0?'10 年比 2 年高 ':'10 年比 2 年低 ')+Math.abs(d).toFixed(2)+' 個百分點','num');p(d>=0?'借越久、利息越高，是一般的排列。':'短天期利息反而比較高，叫做「殖利率倒掛」，過去常被當成景氣轉弱的觀察訊號，但不是每次都準。','say')}
    h('殖利率變動，債券價格會怎樣');const price=(c,r,n)=>{let t=0;for(let i=1;i<=n*2;i++)t+=c/2/Math.pow(1+r/200,i);return t+100/Math.pow(1+r/200,n*2)};
    const up=100-price(y,y+1,10),dn=price(y,y-1,10)-100;const t=el('dl','two2');[['殖利率上升 1 個百分點','價格約跌 '+up.toFixed(1)+'%','down'],['殖利率下降 1 個百分點','價格約漲 '+dn.toFixed(1)+'%','up']].forEach(([a,b,c])=>{const d=el('div');d.append(el('dt',null,a),el('dd',c,b));t.append(d)});x.append(t);
    p('以剛發行的 10 年期公債試算。兩者方向相反：新債券利息變高，舊債券就要降價才有人買。','say');p((it.m?'台灣資料每月公布一次。':'')+'資料來源：'+it.bond.src+'。'+(it.k==='us'?'':'投資外國公債還要考慮匯率。'),'note')}
  return x};
const open=(k,push=true)=>{const it=item(k);if(!it)return;const R=it.m?{'1 年':370,'3 年':1200}:{'1 個月':31,'3 個月':92,'1 年':372},ks=Object.keys(it.s);let r=it.m?'3 年':'3 個月',t=ks.includes('10 年')?'10 年':ks[0];
  const draw=()=>{const s=it.s[t],c=cut(s,R[r]),n=s.v.length,now=s.v[n-1],first=c.v[0];B.textContent='';
    if(ks.length>1)B.append(tabs(ks,t,v=>{t=v;draw()},'天期'));
    const h=el('p','big'),d=it.bond?Math.round((now-s.v[n-2])*100)/100:it.g;h.append(el('strong',null,it.f(now)),el('span',d>0?'up':d<0?'down':'flat',it.bond?(d?(d>0?'▲ ':'▼ ')+Math.abs(d).toFixed(2)+' 個百分點':'和前次相同'):(d>0?'▲ ':d<0?'▼ ':'— ')+Math.abs(d).toFixed(2)+'%'));
    B.append(h,el('p','note',md(s.d[n-1],it.m)+(it.bond?(it.m?'（每月資料）':' 收盤')+(ks.length>1?'，'+t+'期':'，10 年期'):'')));B.append(tabs(Object.keys(R),r,v=>{r=v;draw()},'期間'),chart(c,it));
    const diff=it.bond||it.k==='vix'?Math.abs(now-first).toFixed(it.bond?2:1)+(it.bond?' 個百分點':' 點'):Math.abs((now/first-1)*100).toFixed(1)+'%';
    B.append(el('p','say',now===first?'和期間開始時相同。':'近 '+r+(now>first?'上升':'下降')+'了 '+diff+'。'),where(c,it,r),useful(it,s),el('p','note','只整理公開資料，不預測走勢，也不代表推薦買賣。'))};
  T.textContent=it.n;draw();if(!dlg.open){dlg.showModal();document.documentElement.classList.add('lock')}dlg.querySelector('.in').scrollTop=0;if(push)try{history.replaceState(null,'','#'+k)}catch(e){}};
document.querySelectorAll('[data-m]').forEach(b=>b.addEventListener('click',()=>open(b.dataset.m)));
document.getElementById('sx').addEventListener('click',()=>dlg.close());dlg.addEventListener('click',e=>{if(e.target===dlg)dlg.close()});
dlg.addEventListener('close',()=>{document.documentElement.classList.remove('lock');try{history.replaceState(null,'',location.pathname+location.search)}catch(e){}});
const hash=()=>{const m=/^#([a-z]{2,4})$/.exec(location.hash);if(m)open(m[1],false)};addEventListener('hashchange',hash);hash();
}

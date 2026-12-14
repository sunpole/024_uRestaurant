'use strict';
const $=id=>document.getElementById(id),esc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),rub=x=>Number(x).toFixed(2)+' ₽';
let sound=localStorage.getItem('ur-sound')!=='off',layoutSelected=null;
const soundLevels={ui_click:.32,order_new:.45,order_claim:.65,ingredient_add:.48,liquid_pour:.36,refill:.42,heat_start:.46,heat_ready:.65,warning:.65,order_success:.55,error:.65,shift_complete:.62};
const sounds={},buffers={},soundKeys=Object.keys(soundLevels),lastPlayed={};let audioContext=null,loadingSounds=false;
const soundURL=k=>'/audio/pack_'+k+'.wav';
for(const key of soundKeys){sounds[key]=new Audio(soundURL(key));sounds[key].preload='auto';sounds[key].volume=soundLevels[key];}
function unlockAudio(){if(!sound)return;try{const AC=window.AudioContext||window.webkitAudioContext;if(!AC)return;if(!audioContext)audioContext=new AC();if(audioContext.state==='suspended')audioContext.resume().catch(()=>{});if(!loadingSounds){loadingSounds=true;for(const key of soundKeys)fetch(soundURL(key)).then(r=>{if(!r.ok)throw Error('audio');return r.arrayBuffer();}).then(b=>audioContext.decodeAudioData(b)).then(b=>buffers[key]=b).catch(()=>{});}}catch(e){}}
for(const event of ['pointerdown','touchstart','click'])document.addEventListener(event,unlockAudio,{passive:true});
function playSound(k){if(!sound||!sounds[k])return;const now=Date.now(),gap=k==='order_new'?1000:k==='shift_complete'?2000:k==='warning'||k==='heat_ready'?350:70;if(now-(lastPlayed[k]||0)<gap)return;lastPlayed[k]=now;try{if(audioContext&&audioContext.state==='running'&&buffers[k]){const src=audioContext.createBufferSource(),g=audioContext.createGain();src.buffer=buffers[k];g.gain.value=soundLevels[k];src.connect(g);g.connect(audioContext.destination);src.start();}else{sounds[k].currentTime=0;sounds[k].play().catch(()=>{});}}catch(e){}}
function beep(){playSound('ui_click');}
function actionSound(d,a){if(d.action==='claim')return 'order_claim';if(d.action==='refill')return 'refill';if(d.action==='add')return ['water','lemon','tea'].includes(d.ingredient)?'liquid_pour':'ingredient_add';if(d.action==='submit'){const m=a.message||'';if(m.includes('Неверный'))return 'error';if(m.startsWith('Заказ выдан:'))return 'order_success';if(m.startsWith('Повторный нагрев')||(!m&&a.state.orders.some(o=>o.id===d.id&&o.status==='heating')))return 'heat_start';return 'ui_click';}return 'ui_click';}
function toggleSound(){sound=!sound;localStorage.setItem('ur-sound',sound?'on':'off');$('sound').textContent=sound?'Звук: вкл.':'Звук: выкл.';$('menuSound').textContent=$('sound').textContent;if(sound){unlockAudio();beep();}}
$('sound').onclick=toggleSound;$('menuSound').onclick=toggleSound;$('sound').textContent=sound?'Звук: вкл.':'Звук: выкл.';$('menuSound').textContent=$('sound').textContent;
let token=localStorage.getItem('ur-token-v4')||'',state=null,queue=[],sending=false,polling=false,selected=null,pointer=false,dirty=false,joined=false,leaving=false;
let switchingProfile=false,joining=false;
function profileUI(){
    const saved=!!token&&!switchingProfile;
    $('name').required=!saved;$('name').hidden=saved;$('nameLabel').hidden=saved;
    $('savedProfile').hidden=!saved;$('newProfile').hidden=!saved;
    $('cancelProfile').hidden=!switchingProfile;
    $('joinForm').querySelector('[type=submit]').textContent=saved?'Продолжить игру':'Играть';
}
$('newProfile').onclick=()=>{if(joining)return;switchingProfile=true;$('name').value='';$('joinError').textContent='';profileUI();$('name').focus();refreshRanking();};
$('cancelProfile').onclick=()=>{if(joining)return;switchingProfile=false;$('joinError').textContent='';profileUI();refreshRanking();};profileUI();
let requestCounter=0;
const requestPrefix=Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16).padStart(8,'0')).join('');
function requestId(){return requestPrefix+'-'+(++requestCounter);}
async function req(path,body){
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),3500);
    try{
        const r=await fetch(path,{...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{headers:{'X-Player-Token':token},cache:'no-store'}),signal:controller.signal});
        const d=await r.json();if(!r.ok){const e=Error(d.error||'Ошибка');e.permanent=r.status>=400&&r.status<500;e.status=r.status;throw e;}return d;
    }finally{clearTimeout(timer);}
}
async function sendAction(d){
    for(let i=0;;i++){
        try{return await req('/api/action',d);}
        catch(e){if(e.permanent||i>=2)throw e;tell('Повтор команды · восстановление связи…');await new Promise(r=>setTimeout(r,300*(i+1)));}
    }
}
function tell(s){$('status').textContent=s;}
const iconMap={'🍞':'bun','🥩':'patty','🧀':'cheese','🥬':'lettuce','🥫':'sauce','🥤':'cup','💧':'water','🍋':'lemon','🍵':'tea','🍔':'burger','🥗':'salad','🧋':'icedtea','♨️':'heat','♨':'heat','👤':'guest','📖':'book','⏳':'clock'};
function art(k){return `<img class="food-icon" src="/icons/${k}.svg" alt="" draggable="false">`;}
function icons(s){return s.replace(/🍞|🥩|🧀|🥬|🥫|🥤|💧|🍋|🍵|🍔|🥗|🧋|♨️?|👤|📖|⏳/gu,m=>art(iconMap[m]));}
$('startArt').innerHTML=['burger','lemonade','salad'].map(art).join('');
// Preserve actual controls across timer, inventory and hint updates.
// Only move keyed siblings when their logical order changes.
const stablePanels=new Set(['orders','ingredients','tables','burners','actions']);
function patchNode(oldNode,newNode){
    if(oldNode.nodeType!==newNode.nodeType||oldNode.nodeName!==newNode.nodeName){
        const replacement=newNode.cloneNode(true);oldNode.replaceWith(replacement);return replacement;
    }
    if(oldNode.nodeType!==1){
        if(oldNode.nodeValue!==newNode.nodeValue)oldNode.nodeValue=newNode.nodeValue;
        return oldNode;
    }
    for(const attr of Array.from(oldNode.attributes))if(!newNode.hasAttribute(attr.name))oldNode.removeAttribute(attr.name);
    for(const attr of Array.from(newNode.attributes))if(oldNode.getAttribute(attr.name)!==attr.value)oldNode.setAttribute(attr.name,attr.value);
    patchChildren(oldNode,newNode);
    return oldNode;
}
function patchChildren(parent,source){
    const original=Array.from(parent.childNodes),desired=Array.from(source.childNodes);
    const key=n=>n.nodeType===1?n.getAttribute('data-render-key'):null;
    const keyed=new Map(original.filter(n=>key(n)!==null).map(n=>[key(n),n]));
    const unkeyed=original.filter(n=>key(n)===null);
    const wanted=new Set(desired.map(key).filter(k=>k!==null));
    for(const [k,n] of keyed)if(!wanted.has(k))n.remove();
    let index=0,unkeyedIndex=0;
    const keep=new Set();
    for(const incoming of desired){
        const k=key(incoming),candidate=k===null?unkeyed[unkeyedIndex++]:keyed.get(k);
        const node=candidate?patchNode(candidate,incoming):incoming.cloneNode(true);
        if(parent.childNodes[index]!==node)parent.insertBefore(node,parent.childNodes[index]||null);
        keep.add(node);index++;
    }
    for(const node of Array.from(parent.childNodes))if(!keep.has(node))node.remove();
}
function html(id,s){
    s=icons(s);const e=$(id);if(e.dataset.mark===s)return;
    if(stablePanels.has(id)){const template=document.createElement('template');template.innerHTML=s;patchChildren(e,template.content);}
    else e.innerHTML=s;
    e.dataset.mark=s;
}
function rankingTable(data,ownRank=null){
    const rows=data?.players||[];
    if(!rows.length)return '<p class="rank-empty">Пока нет игроков. Станьте первым!</p>';
    return '<table class="ranking-table"><thead><tr><th>№</th><th>Игрок</th><th>Заказы</th><th>Достижения</th><th>Баланс</th></tr></thead><tbody>'+rows.map(p=>`<tr class="${p.rank===ownRank?'rank-self':''}"><td class="rank-place"><span class="rank-badge rank-${Math.min(Number(p.rank),4)}">${Number(p.rank)}</span></td><td class="rank-name"><span class="rank-dot ${p.online?'online':''}" title="${p.online?'В игре':'Не в игре'}"></span><b>${esc(p.name)}</b>${p.rank===ownRank?'<small>Ваш профиль</small>':''}</td><td>${Number(p.completed)}<small>Блюд: ${Number(p.items)}</small></td><td class="rank-achievements">${p.achievements.length?p.achievements.map(a=>'<span>'+esc(a)+'</span>').join(''):'—'}</td><td class="rank-money">${rub(p.cash)}</td></tr>`).join('')+'</tbody></table><small class="rank-total">Всего профилей: '+Number(data.total)+'</small>';
}
function profileCard(p){
    if(!p)return '<p class="profile-note">Не удалось загрузить сохранённый профиль.</p>';
    const next=p.next_milestone;
    return `<div class="profile-title"><span class="profile-avatar" aria-hidden="true">${esc(Array.from(p.name.trim())[0]?.toUpperCase()||'•')}</span><div><small>ВАШ ПРОФИЛЬ</small><strong>${esc(p.name)}</strong></div><span class="profile-rank">#${Number(p.rank)}</span></div><div class="profile-stats"><div><small>Заказы</small><b>${Number(p.completed)}</b></div><div><small>Блюда</small><b>${Number(p.items)}</b></div><div><small>Баланс</small><b>${rub(p.cash)}</b></div></div><div class="profile-achievements">${p.achievements.length?p.achievements.map(a=>'<span>'+esc(a)+'</span>').join(''):'Первое достижение ждёт вас'}</div>${next===null?'<small class="profile-note">Все текущие достижения получены</small>':`<div class="profile-progress"><small>Следующее достижение: ${Number(p.completed)} / ${Number(next)} заказов</small><progress max="${Number(next)}" value="${Number(p.completed)}" aria-label="Прогресс следующего достижения"></progress></div>`}`;
}
let rankingBusy=false;
async function refreshRanking(){
    if(joined||rankingBusy)return;
    rankingBusy=true;
    const savedToken=token, wantsProfile=!!token&&!switchingProfile;
    try{
        const [ranking,profile]=await Promise.allSettled([req('/api/leaderboard'),wantsProfile?req('/api/profile'):Promise.resolve(null)]);
        if(joined||token!==savedToken||wantsProfile!== (!!token&&!switchingProfile))return;
        if(ranking.status==='fulfilled'){
            $('lobbyConnection').textContent='Сервер доступен';
            $('lobbyConnection').classList.add('connected');
            html('startRanking',rankingTable(ranking.value,profile.status==='fulfilled'?profile.value?.rank:null));
        }else{
            $('lobbyConnection').textContent='Нет связи';
            $('lobbyConnection').classList.remove('connected');
            html('startRanking','<p class="rank-empty">Рейтинг временно недоступен. Повторяем подключение…</p>');
        }
        if(wantsProfile){
            if(profile.status==='fulfilled')html('savedProfile',profileCard(profile.value));
            else html('savedProfile','<p class="profile-note">'+(profile.reason?.status===401?'Сохранённый профиль не найден на этом сервере.':'Профиль временно недоступен.')+'</p>');
        }
    }finally{rankingBusy=false;}
}
refreshRanking();
setInterval(refreshRanking,3000);
function sync(s){const prev=state;if(prev){const old=new Map(prev.orders.map(o=>[o.id,o]));if(s.orders.some(o=>!old.has(o.id)))playSound('order_new');for(const o of s.orders){const p=old.get(o.id);if(o.owner===s.me&&p&&p.owner===s.me&&p.status!==o.status){if(o.status==='ready')playSound('heat_ready');else if(o.status==='overdue')playSound('warning');}}if(s.result==='pass'&&prev.result!=='pass')playSound('shift_complete');else if(s.result==='retry'&&prev.result!=='retry')playSound('warning');else if(s.expired>prev.expired&&s.shift===prev.shift&&!prev.result)playSound('warning');}state=s;if(pointer){dirty=true;return;}render();}
async function join(name){
    if(joining)return;
    joining=true;const button=$('joinForm').querySelector('[type=submit]');button.disabled=true;button.textContent='Подключение…';$('joinError').textContent='';
    try{const d=await req('/api/join',{name,token:switchingProfile?'':token});token=d.token;localStorage.setItem('ur-token-v4',token);switchingProfile=false;joined=true;$('join').hidden=true;sync(d.state);tell('Общая кухня · подключено');}
    catch(e){$('joinError').textContent=e.message;}
    finally{joining=false;button.disabled=false;profileUI();}
}
$('joinForm').addEventListener('submit',e=>{e.preventDefault();join($('name').value)});
async function leave(change=false,exit=false){if(leaving)return;leaving=true;$('menuError').textContent='';try{while(sending||polling)await new Promise(r=>setTimeout(r,20));if(joined)await sendAction({token,action:'leave',request_id:requestId()});joined=false;queue=[];if(change){token='';localStorage.removeItem('ur-token-v4');}state=null;selected=null;layoutSelected=null;$('menu').hidden=true;$('join').hidden=false;$('result').hidden=true;profileUI();refreshRanking();if(exit){$('joinError').textContent='Сеанс завершён. Теперь можно закрыть вкладку.';}else $('joinError').textContent='';}catch(e){$('menuError').textContent=e.message;tell(e.message);}finally{leaving=false;}}
$('menuBtn').onclick=()=>{if(!joined)return;$('menu').hidden=false;$('menuNote').textContent=state?.result?'Лобби команды':'Пауза для всей команды';if(state&&!state.result&&!state.paused)act('pause');};
$('continueGame').onclick=()=>{$('menu').hidden=true;if(state?.paused&&!state.result)act('resume');};
$('leaveGame').onclick=()=>leave(false);$('exitGame').onclick=()=>leave(false,true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&joined){if($('menu').hidden)$('menuBtn').click();else $('continueGame').click();}});
function act(action,data={}){if(!joined||leaving)return;queue.push({action,...data,request_id:requestId()});drain();}
async function drain(){if(sending)return;sending=true;try{while(polling)await new Promise(r=>setTimeout(r,10));while(queue.length&&joined&&!leaving){const d=queue[0];try{const a=await sendAction({token,...d});queue.shift();if(d.action==='claim')selected=d.id;sync(a.state);if(a.message)tell(a.message);playSound(actionSound(d,a));}catch(e){if(e.permanent){queue.shift();tell(e.message);playSound('error');}else{tell('Связь потеряна · команда сохранена, повтор после восстановления');break;}}}}finally{sending=false;}}
async function poll(){if(!joined||leaving||sending||polling||queue.length)return;polling=true;try{const d=await req('/api/state');if(joined)sync(d);}catch(e){tell('Связь: '+e.message);}finally{polling=false;}}
// Keep pointer target alive until click dispatch; action queue never drops a click merely because a request is running.
$('game').addEventListener('pointerdown',()=>{pointer=true});window.addEventListener('pointerup',()=>{setTimeout(()=>{pointer=false;if(dirty){dirty=false;render();}},0)});window.addEventListener('pointercancel',()=>{pointer=false;if(dirty){dirty=false;render();}});window.addEventListener('blur',()=>{pointer=false;if(dirty){dirty=false;render();}});
const faces=[['#e5a66e','#573d32','#ce6b55'],['#ae7653','#292c2c','#4d8298'],['#f0c0a2','#a45c38','#d6a750'],['#865940','#2b2529','#747ab4'],['#e7b095','#75523e','#62936d'],['#bc8562','#383e43','#a85f7f'],['#f2c8ae','#7f746c','#4d7881'],['#d5a080','#4d3028','#bb8851']];
function portrait(n){const [skin,hair,shirt]=faces[n%faces.length];return `<svg viewBox="0 0 100 92" aria-hidden="true"><path d="M7 92V79Q9 65 35 61H65Q91 65 93 79V92" fill="${shirt}"/><path d="M39 54H61V69Q50 78 39 69Z" fill="${skin}"/><ellipse cx="50" cy="31" rx="28" ry="31" fill="${hair}"/><ellipse cx="50" cy="36" rx="23" ry="28" fill="${skin}"/><path d="M26 29Q20 1 50 3Q81 4 74 29Q62 24 53 12Q42 23 26 29" fill="${hair}"/><ellipse cx="27" cy="40" rx="4" ry="6" fill="${skin}"/><ellipse cx="73" cy="40" rx="4" ry="6" fill="${skin}"/><path d="M34 30q6 -3 11 0M55 30q6 -3 11 0" fill="none" stroke="${hair}" stroke-width="2" stroke-linecap="round"/><ellipse cx="39" cy="37" rx="5" ry="4" fill="#fff"/><ellipse cx="61" cy="37" rx="5" ry="4" fill="#fff"/><circle cx="40" cy="37" r="2.7" fill="#303b3b"/><circle cx="60" cy="37" r="2.7" fill="#303b3b"/><path d="M50 39l-2 7h4M42 52q8 6 16 0" fill="none" stroke="#8e5548" stroke-width="1.8" stroke-linecap="round"/></svg>`;}
function render(){if(!state)return;const s=state,c=s.content,r=c.recipes,own=s.orders.filter(o=>o.owner===s.me);if(!own.some(o=>o.id===selected))selected=own[0]?.id??null;const o=own.find(x=>x.id===selected),dish=o?r[o.items[o.index]]:null;
const hints=s.config.hints, prefix=!!dish&&o.stack.every((k,i)=>k===dish.ingredients[i]), next=hints&&prefix&&o.status==='assembling'&&o.op_index===0?dish.ingredients[o.stack.length]:null, hintOrder=hints&&!o?s.orders.find(x=>!x.owner)?.id:null;
$('pause').disabled=!!s.result||s.paused;
$('game').classList.toggle('has-stock',s.config.stock);$('game').classList.toggle('has-heat',s.config.heat);$('stage').textContent=`Смена ${s.shift} · ${s.config.name}`;$('summary').textContent=`${rub(s.money)} · ✓ ${s.completed} · ✕ ${s.expired} · ${Math.floor(s.clock/60)}:${String(Math.floor(s.clock%60)).padStart(2,'0')}`;
// Customer cards are preserved during pointer gestures; timer changes do not rebuild other controls.
html('orders',s.orders.map(x=>{const left=Math.max(0,Math.ceil(x.deadline-s.clock)),pct=Math.max(0,Math.min(100,(x.deadline-s.clock)/(x.deadline-x.arrival)*100)),owner=s.players.find(p=>p.id===x.owner),mine=x.owner===s.me;return `<button data-render-key="order-${x.id}" class="customer ${mine?'me':x.owner?'other':''} ${x.id===hintOrder?'hint':''}" data-action="${mine?'select':'claim'}" data-id="${x.id}" ${x.owner&&!mine||!x.owner&&own.filter(x=>x.table!==null).length>=s.config.tables?'disabled':''} aria-label="Заказ ${x.id}"><div class="bubble"><div class="dishicons">${x.items.map((k,i)=>`<span style="opacity:${i<x.index?.35:1}">${art(k==='cheese'?'cheeseburger':k==='hotburger'?'cheeseburger':k==='tea'?'icedtea':k)}</span>`).join('')}</div><div class="dishnames">${x.items.map(k=>esc(r[k].name)).join(' + ')}</div></div>${portrait(x.customer)}<div class="meter"><i style="width:${pct}%;background:${pct<25?'var(--meter-bad)':pct<55?'var(--meter-warn)':'var(--meter-ok)'}"></i></div><div class="time"><span>${left}с</span><span>${rub(x.price)}</span><span>${mine?'●':owner?'◉':'#'+x.id}</span></div></button>`}).join('')+Array.from({length:Math.max(0,6-s.orders.length)},(_,i)=>'<div data-render-key="empty-'+i+'" class="empty-customer">Ожидаем гостя</div>').join(''));
html('tables',Array.from({length:s.config.tables},(_,i)=>{const a=own.find(x=>x.table===i);return `<button class="table ${a?.id===selected&&a?'selected':''}" data-action="select" data-id="${a?.id||0}" ${!a?'disabled':''}><b>Стол ${i+1} ${a?'· #'+a.id:''}</b><div class="stack">${a?a.stack.map(k=>c.ingredients[k].icon).join(' '):'◯'}</div><span class="small">${a?esc(r[a.items[a.index]].name):'Свободен'}</span></button>`}).join(''));
html('burners',s.config.heat?Array.from({length:s.workplace.burners},(_,i)=>{const a=own.find(x=>x.burner===i&&['heating','ready','overdue'].includes(x.status));return `<button class="burner ${a?.id===selected?'selected':''} ${a?.status||''}" data-action="select" data-id="${a?.id||0}" ${a?'':'disabled'}>♨ ${i+1} ${a?r[a.items[a.index]].icon:''}<small>${!a?'Свободна':a.status==='heating'?'Греется '+Math.ceil(a.ready_at-s.clock)+'с':a.status==='ready'?'Снять '+Math.ceil(a.burn_at-s.clock)+'с':'Повторить!'}</small></button>`}).join(''):'');
html('recipe',dish?`<div class="recipe-title">${art(o.items[o.index]==='cheese'?'cheeseburger':o.items[o.index]==='hotburger'?'cheeseburger':o.items[o.index]==='tea'?'icedtea':o.items[o.index])} ${esc(dish.name)}</div><div class="info">Собирайте сверху вниз:</div>${dish.ingredients.map((k,i)=>`<div class="step ${o.stack[i]===k?'done':o.stack[i]?'wrong':prefix&&i===o.stack.length&&next?'hint-step':''}">${i+1}. <span>${c.ingredients[k].icon}</span>${esc(c.ingredients[k].name)}</div>`).join('')}<div class="info">Блюдо ${o.index+1} из ${o.items.length}</div>`:'<div class="info">Нажмите на посетителя, чтобы взять заказ. Рецепт появится здесь.</div>');
const [rows,cols]=c.workplace.grids[s.workplace.grid];$('ingredients').style.gridTemplateColumns=`repeat(${cols},1fr)`;$('ingredients').style.gridTemplateRows=`repeat(${rows},1fr)`;$('ingredients').classList.toggle('dense',rows>=4);$('ingredients').style.setProperty('--mobile-rows',`repeat(${rows},minmax(44px,1fr))`);$('ingredients').style.setProperty('--mobile-stock-rows',`repeat(${rows},minmax(68px,1fr))`);
html('ingredients',Object.entries(c.ingredients).sort(([a],[b])=>s.workplace.layout[a].row-s.workplace.layout[b].row||s.workplace.layout[a].col-s.workplace.layout[b].col).map(([k,i])=>{const b=s.bins[k],stock=s.config.stock,empty=stock&&!b.qty,refilling=stock&&!!b.ready,missing=b.capacity-b.qty,refillTime=c.rules.refill_seconds*(c.rules.refill_min_fraction+(1-c.rules.refill_min_fraction)*(Math.max(1,missing)-1)/Math.max(1,b.capacity-1)),canAdd=!!o&&o.status==='assembling'&&o.op_index===0;const l=s.workplace.layout[k];return `<div data-render-key="bin-${k}" style="grid-row:${l.row+1};grid-column:${l.col+1}/span ${l.width}" class="bin ${next===k?'hint':''}"><button data-render-key="ingredient" class="ingredient ${empty?'empty':''}" data-action="${empty?'refill':'add'}" data-ingredient="${k}" aria-label="${esc(i.name)}" ${refilling||!empty&&!canAdd?'disabled':''}><span>${i.icon}</span><b class="ingredient-name">${esc(({bun:"Булочка",patty:"Котлета",lemon:"Лимон",tea:"Чай"})[k]||i.name)}</b><small>${refilling?'Пополнение '+Math.max(0,Math.ceil(b.ready-s.clock))+'с':empty?'Пополнить':stock?b.qty+'/'+b.capacity:'∞'}</small></button>${stock?`<button data-render-key="topup" class="topup" aria-label="Пополнить: ${esc(i.name)}" data-action="refill" data-ingredient="${k}" ${refilling||missing<=0?'disabled':''}>${refilling?'⏳':missing<=0?'Полная':'↻ +'+missing+' · '+refillTime.toFixed(1)+'с'}</button>`:''}</div>`}).join(''));
const waiting=o?.status==='heating',ready=o?.status==='ready',overdue=o?.status==='overdue',need=dish&&o.op_index<dish.operations.length;html('actions',`<button aria-label="Вернуть заказ" data-action="release" ${!o||waiting||ready||overdue?'disabled':''}>Вернуть</button><button aria-label="Убрать последний ингредиент" data-action="undo" class="${hints&&o&&!prefix?'hint':''}" ${!o||o.status!=='assembling'||o.op_index>0?'disabled':''}>↶</button><button aria-label="Очистить состав блюда" data-action="clear" ${!o||o.status!=='assembling'||o.op_index>0?'disabled':''}>Сброс</button><button data-action="submit" class="${hints&&o&&!waiting&&(ready||overdue||prefix&&o.stack.length===dish.ingredients.length)?'hint':''}" ${!o||waiting?'disabled':''}>${waiting?'Нагрев '+Math.ceil(o.ready_at-s.clock)+'с':ready?'Снять! '+Math.ceil(o.burn_at-s.clock)+'с':overdue?'Повторить нагрев':need?'На плиту':o&&o.index+1<o.items.length?'Готово · далее':'Выдать заказ'}</button>`);
html('team',s.players.map(p=>`<div class="person">${p.online?'●':'○'} ${p.id===s.me?'(Вы) ':''}${esc(p.name)} · ✓ ${p.shift_completed}${p.id===s.me?' · ошибки '+p.errors:''}</div>`).join(''));
html('equipment',`<div class="heat">Ваши средства: ${rub(s.cash)}<br>Участников на старте: ${s.shift_players}</div>`);html('goal',`<div class="goal"><b>${s.shift===1?'Обучение':'Финансовая цель'}</b><br>${s.shift===1?s.completed+' / 15 заказов':rub(s.money)+' / '+s.config.min+' ₽<br>Отлично: '+s.config.bonus+' ₽<br>Гостей: '+s.generated+'/'+s.config.target}<br>Пропущено: ${s.expired} · штраф 5 ₽</div>`);
$('result').hidden=!s.result&&!s.paused;
if(s.result){const w=s.workplace,[rr,cc]=c.workplace.grids[w.grid];const setup=s.result==='setup';const cells=Array.from({length:rr*cc},(_,i)=>{const row=Math.floor(i/cc),col=i%cc,entry=Object.entries(w.layout).find(([k,l])=>l.row===row&&col>=l.col&&col<l.col+l.width);if(entry&&entry[1].col!==col)return '';const k=entry?.[0],l=entry?.[1];return `<button style="grid-row:${row+1};grid-column:${col+1}/span ${l?.width||1}" class="layoutcell ${layoutSelected===k&&k?'chosen':''}" data-action="layout_cell" data-row="${row}" data-col="${col}" data-key="${k||''}">${k?c.ingredients[k].icon+' '+esc(c.ingredients[k].name):'＋'}<small>${k?c.workplace.bin_sizes[l.width][l.depth]+' '+c.ingredients[k].unit:''}</small></button>`}).join('');const k=layoutSelected&&w.layout[layoutSelected]?layoutSelected:null;const options=k?Object.entries(c.workplace.bin_sizes).flatMap(([width,arr])=>arr.map((v,depth)=>`<button data-action="buy_bin" data-key="${k}" data-width="${width}" data-depth="${depth}" ${v<=c.workplace.bin_sizes[w.layout[k].width][w.layout[k].depth]?'disabled':''}>${width}×1 · ${v}</button>`)).join(''):'';html('result',`<div class="result-box lobby workshop"><div class="lobby-left"><small>ЛОББИ · РАБОЧЕЕ МЕСТО</small><h1>${setup?'Первый рабочий день':s.result==='pass'?'Смена пройдена!':'Повторим смену'}</h1>${setup?'':`<p>Заказы: ${s.completed} · пропущено: ${s.expired}<br>Потенциал: ${rub(s.maximum)}<br>Фактически: ${rub(s.money)} · ${s.maximum?Math.round(s.money/s.maximum*100):0}%<br>Личная выручка: ${rub(s.players.find(p=>p.id===s.me)?.shift_earned||0)}</p>`}<div class="lobby-team"><b>Команда</b><br>${s.players.map(p=>(p.online?'● ':'○ ')+esc(p.name)).join(' · ')}</div><p>Ваши средства: ${rub(s.cash)}<br>Далее: ${esc(s.next_config.name)}</p>${s.result==='retry'&&s.shift===1?'<div class="tutorial">👤 → 📖 → 🍞 🥫 🥩 🍞 → ✓</div>':''}<button data-action="next_shift">${setup?'Начать стажировку':'Начать смену'}</button><button data-action="leave_lobby">В главное меню</button></div><div class="lobby-right"><b>Конструктор · ${rr}×${cc}</b><small>Выберите ёмкость, затем свободную клетку или другую ёмкость для обмена.</small><div class="layoutgrid" style="grid-template-columns:repeat(${cc},1fr);grid-template-rows:repeat(${rr},1fr)">${cells}</div><div class="buyrow"><button data-action="upgrade" data-kind="grid">Стол ${w.grid<3?c.workplace.grids[w.grid+1].join('×')+' · '+c.workplace.grid_prices[w.grid+1]+' ₽':'MAX'}</button><button data-action="upgrade" data-kind="tables">+ Место сборки ${w.tables<3?c.workplace.table_prices[w.tables]+' ₽':'MAX'}</button><button data-action="upgrade" data-kind="burners">+ Конфорка ${w.burners<3?c.workplace.burner_prices[w.burners]+' ₽':'MAX'}</button></div><small>${k?'Увеличить: '+esc(c.ingredients[k].name)+' · '+c.workplace.bin_upgrade_price+' ₽':'Выберите ёмкость для изменения размера.'}</small><div class="sizeoptions">${options}</div></div><section class="ranking-panel lobby-ranking" aria-label="Рейтинг игроков"><h2>Топ-10 игроков</h2><div class="rank-scroll">${rankingTable(s.leaderboard,s.profile?.rank)}</div></section></div>`);}
else if(s.paused)html('result',`<div class="result-box lobby"><small>ОБЩАЯ ПАУЗА</small><h1>Смена приостановлена</h1><p>Все игровые таймеры остановлены: посетители, цены, нагрев и пополнение запасов.</p><div class="lobby-team">${s.players.map(p=>esc(p.name)).join(' · ')}</div><button data-action="resume">Продолжить смену всей командой</button></div>`);
}
$('game').addEventListener('click',e=>{const b=e.target.closest('[data-action]');if(!b||b.disabled)return;const a=b.dataset.action;if(a==='leave_lobby'){leave(false);return;}if(a==='layout_cell'){const k=b.dataset.key,old=layoutSelected;if(!old||old===k){layoutSelected=old===k?null:k||null;playSound('ui_click');render();return;}const l=JSON.parse(JSON.stringify(state.workplace.layout)),first=l[old],pos={row:first.row,col:first.col};first.row=Number(b.dataset.row);first.col=Number(b.dataset.col);if(k){l[k].row=pos.row;l[k].col=pos.col;}layoutSelected=null;act('layout',{layout:l});return;}if(a==='upgrade'){act('upgrade',{kind:b.dataset.kind});return;}if(a==='buy_bin'){act('upgrade',{kind:'bin',ingredient:b.dataset.key,width:Number(b.dataset.width),depth:Number(b.dataset.depth)});return;}if(a==='select'){playSound('ui_click');selected=Number(b.dataset.id);render();return;}const d={};if(b.dataset.id)d.id=Number(b.dataset.id);else if(selected!==null)d.id=selected;if(b.dataset.ingredient)d.ingredient=b.dataset.ingredient;act(a,d);});
setInterval(()=>{if(joined&&!leaving&&queue.length&&!sending)drain();else poll();},250);

let drag=null,suppressClickUntil=0;const game=$('game');
game.addEventListener('pointerdown',e=>{suppressClickUntil=0;const b=e.target.closest('.ingredient[data-action="add"]');if(!b||b.disabled||e.button!==0)return;drag={x:e.clientX,y:e.clientY,k:b.dataset.ingredient,b,active:false,scroll:$('ingredients').scrollTop};});
window.addEventListener('pointermove',e=>{if(!drag)return;if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>12){drag.active=true;drag.b.classList.add('dragging');$('tables').classList.add('drop-target');}},{passive:true});
window.addEventListener('pointerup',e=>{if(!drag)return;const d=drag;drag=null;d.b.classList.remove('dragging');$('tables').classList.remove('drop-target');if(!d.active)return;suppressClickUntil=Date.now()+350;const t=document.elementFromPoint(e.clientX,e.clientY)?.closest('.table[data-id]');if(t&&!t.disabled&&Number(t.dataset.id)>0){selected=Number(t.dataset.id);act('add',{id:selected,ingredient:d.k});}else if(!matchMedia('(orientation:landscape) and (max-height:560px)').matches&&document.elementFromPoint(e.clientX,e.clientY)?.closest('#ingredients')&&Math.abs(e.clientY-d.y)>20){$('ingredients').scrollTop=d.scroll+d.y-e.clientY;}else tell('Перетащите продукт на занятый стол.');});
window.addEventListener('pointercancel',()=>{if(drag)drag.b.classList.remove('dragging');drag=null;$('tables').classList.remove('drop-target');});
game.addEventListener('click',e=>{if(Date.now()<suppressClickUntil){e.preventDefault();e.stopImmediatePropagation();}},true);

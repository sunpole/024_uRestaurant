import json, sqlite3, time, secrets, threading, argparse, socket, hashlib, math
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
from uAudioPack import KEYS as AUDIO_KEYS, FALLBACK as AUDIO_FALLBACK, active_pack
ROOT=Path(__file__).resolve().parent
LOCAL_AUDIO=active_pack(ROOT)
RELEASE=json.loads((ROOT/'version.json').read_text(encoding='utf-8'))
VERSION=RELEASE['version']
C=json.loads((ROOT/'content/game.json').read_text(encoding='utf-8')); R=C['recipes']; E=C['equipment']; RULE=C['rules']; SH=C['shifts']
for r in R.values():
    assert r['ingredients'] and all(i in C['ingredients'] for i in r['ingredients'])
    assert all(i in E for i in r['operations']) and r['price']>0
LOCK=threading.RLock(); DB=None; S=None; W=C['workplace']

def clock(): return S['clock']
def basecfg(): return SH[min(S['shift'],len(SH)-1)]
def cfg():
    c=dict(basecfg()); n=S.get('shift_players',1)
    if S['shift']>0:
        c.update(target=c['target']*n,min=c['min']*n,bonus=c['bonus']*n,limit=min(6,c['limit']+n-1),interval=c['interval']/n,wave=min(6,c['wave']*n))
    return c
def workplace(p):
    if 'workplace' not in p:
        p['workplace']={'grid':0,'tables':1,'burners':1,'layout':{k:{'row':i//4,'col':i%4,'width':1,'depth':1 if k!='water' else 2} for i,k in enumerate(C['ingredients'])}}
    p.setdefault('cash',0); p.setdefault('shift_earned',0); p.setdefault('shift_completed',0)
    return p['workplace']
def capacity(k,l): return max(1,W['bin_sizes'][str(l['width'])][l['depth']]//C['ingredients'][k]['portion'])
def player_bins(p):
    w=workplace(p)
    if 'bins' not in p: p['bins']={k:{'qty':capacity(k,l),'ready':0,'capacity':capacity(k,l)} for k,l in w['layout'].items()}
    return p['bins']
def table_count(p): return max(basecfg()['tables'],workplace(p)['tables']) if S['shift'] else 1
def free_table(t):
    used={o['table'] for o in S['orders'] if o['owner']==t and o['table'] is not None}
    return next((i for i in range(table_count(S['players'][t])) if i not in used),None)
def valid_layout(layout,w):
    if not isinstance(layout,dict) or set(layout)!=set(C['ingredients']): return False
    rows,cols=W['grids'][w['grid']]; cells=set()
    for l in layout.values():
        if not isinstance(l,dict) or set(l)!= {'row','col','width','depth'} or any(type(x)!=int for x in l.values()): return False
        r,c,width,depth=l['row'],l['col'],l['width'],l['depth']
        if not (0<=r<rows and 1<=width<=3 and 0<=c<=cols-width and 0<=depth<3): return False
        for x in range(c,c+width):
            if (r,x) in cells:return False
            cells.add((r,x))
    return True

def active(p): return time.time()-p['seen']<15
def event(t,kind,**data): DB.execute('INSERT INTO events(ts,player,kind,data) VALUES(?,?,?,?)',(time.time(),t,kind,json.dumps({'shift':S['shift']+1,'game_time':round(clock(),3),**data},ensure_ascii=False)))
def save():
    DB.execute('INSERT OR REPLACE INTO state VALUES(1,?)',(json.dumps(S,ensure_ascii=False),)); DB.commit()
def start_shift(index):
    S.update(shift=index,shift_players=max(1,sum(active(p) for p in S['players'].values())),maximum=0,orders=[],generated=0,completed=0,expired=0,money=0,shift_start=clock(),next_arrival=clock(),result=None,paused=False,outcomes=[])
    for p in S['players'].values():
        workplace(p); p.pop('bins',None); player_bins(p); p.update(shift_earned=0,shift_completed=0)
        if index>0: p['workplace']['tables']=max(p['workplace']['tables'],basecfg()['tables'])
def init(path):
    global DB,S
    DB=sqlite3.connect(path,check_same_thread=False); DB.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY,data TEXT NOT NULL)'); DB.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY,ts REAL,player TEXT,kind TEXT,data TEXT)')
    row=DB.execute('SELECT data FROM state WHERE id=1').fetchone(); S=json.loads(row[0]) if row else {'players':{},'next':1,'clock':0,'last_tick':time.time()}
    if not row: start_shift(0); S['result']='setup'
    S.setdefault('paused',False)
    for p in S['players'].values(): p['seen']=0; workplace(p); player_bins(p)
    S.setdefault('maximum',sum(base_price(o) for o in S['orders'])); S.setdefault('shift_players',1)
    S['last_tick']=time.time(); save()
def base_price(o): return sum(round(R[k]['price']*100) for k in o['items'])
def price(o):
    f=max(0,min(1,(clock()-o['ideal'])/(o['deadline']-o['ideal'])))
    return round(base_price(o)*(1-(1-RULE['min_price_fraction'])*f))
def fill():
    if S['result'] or S['paused'] or clock()<S['next_arrival']: return
    c=cfg(); nactive=max(1,sum(active(p) for p in S['players'].values())); pool=[k for k,r in R.items() if not r['operations'] or c['heat']]
    limit=c['limit']; target=c['target']; training=S['shift']==0
    for _ in range(min(c['wave'],max(1,basecfg()['wave']*nactive))):
        if len(S['orders'])>=limit or (not training and S['generated']>=target) or (training and S['completed']+len(S['orders'])>=target): break
        n=S['next']; S['next']+=1; k=pool[(S['generated'])%len(pool)]; items=[k]
        if c['heat'] and S['generated']%3==2: items=['hotburger']
        elif c['combo'] and S['generated']%4==3: items=[['burger','cheese','salad'][(n//4)%3],['water','lemonade','tea'][n%3]]
        work=sum((len(R[k]['ingredients'])+2)*RULE['click_seconds']+sum(E[x]['duration'] for x in R[k]['operations']) for k in items)
        queue=math.ceil(len(S['orders'])/max(1,nactive*c['tables']))*RULE['queue_seconds']; ideal=clock()+work+RULE['human_seconds']+queue+(RULE['training_extra'] if training else 0)
        S['orders'].append({'id':n,'items':items,'index':0,'stack':[],'owner':None,'table':None,'status':'open','op_index':0,'ready_at':0,'burn_at':0,'arrival':clock(),'ideal':ideal,'deadline':ideal+RULE['patience_seconds'],'customer':n%8,'paid':0})
        S['maximum']+=base_price(S['orders'][-1]); S['generated']+=1; event(None,'arrival',order=n,items=items,ideal=ideal,deadline=ideal+RULE['patience_seconds'])
    S['next_arrival']=clock()+c['interval']*max(1,S.get('shift_players',1))/nactive if not training else clock()+c['interval']
def outcome(ok): S['outcomes'].append([clock(),ok])
def check_end():
    if S['result']: return
    c=cfg(); training=S['shift']==0
    if training and clock()-S['shift_start']>=RULE['training_window']:
        recent=[x for x in S['outcomes'] if x[0]>=clock()-RULE['training_window']]
        # An entirely idle player can produce fewer than ten expiries per window.
        # Catch this separately without lowering the sample threshold for normal play.
        idle=bool(recent) and not any(x[1] for x in recent)
        if idle or (len(recent)>=RULE['training_min_sample'] and sum(x[1] for x in recent)/len(recent)<RULE['training_efficiency']):
            S['result']='retry'; event(None,'training_retry',sample=len(recent),reason='no_success' if idle else 'low_efficiency'); return
    if (training and S['completed']>=c['target']) or (not training and S['generated']>=c['target'] and not S['orders']):
        S['result']='pass' if training or S['money']>=c['min']*100 else 'retry'
        if training:
            for p in S['players'].values(): workplace(p)['tables']=max(2,workplace(p)['tables'])
        event(None,'shift_end',result=S['result'],money=S['money'],completed=S['completed'],expired=S['expired'])
def release_player(t):
    for o in S['orders']:
        if o['owner']==t: o.update(owner=None,table=None,burner=None,status='open',stack=[],op_index=0,ready_at=0,burn_at=0)
def tick():
    now=time.time(); delta=max(0,min(2,now-S['last_tick'])); S['last_tick']=now
    if any(active(p) for p in S['players'].values()) and not S['result'] and not S['paused']: S['clock']+=delta
    for t,p in S['players'].items():
        if not active(p): release_player(t)
    if S['result'] or S['paused']: return
    for p in S['players'].values():
        for b in player_bins(p).values():
            if b['ready'] and clock()>=b['ready']: b.update(qty=b['capacity'],ready=0)
    for o in list(S['orders']):
        if clock()>=o['deadline']:
            S['expired']+=1; S['money']-=RULE['penalty_cents']; outcome(False); event(o['owner'],'order_expired',order=o['id'],penalty=RULE['penalty_cents']); S['orders'].remove(o)
            if o['owner']: S['players'][o['owner']]['expired']+=1
            continue
        if o['status'] in ('heating','ready') and clock()>=o['burn_at']:
            o.update(status='overdue',ready_at=0,burn_at=0); event(o['owner'],'operation_overdue',order=o['id'])
            if o['owner']: S['players'][o['owner']]['errors']+=1
        elif o['status']=='heating' and clock()>=o['ready_at']: o['status']='ready'; event(o['owner'],'operation_ready',order=o['id'])
        if o['owner'] and not active(S['players'][o['owner']]): release_player(o['owner'])
    check_end(); fill()
def refill_duration(missing,cap=None):
    cap=cap or RULE['bin_capacity']; low=RULE['refill_min_fraction']; return RULE['refill_seconds']*(low+(1-low)*(max(1,min(cap,missing))-1)/max(1,cap-1)) if cap>1 else RULE['refill_seconds']*low
def err(msg): raise ValueError(msg)
def action(t,a,d):
    if t not in S['players']: err('Сначала войдите в игру.')
    p=S['players'][t]; p['seen']=time.time(); w=workplace(p)
    if a=='leave':
        release_player(t); p['seen']=0; event(t,'leave'); return 'Вы вышли из смены.'
    if a in ('layout','upgrade'):
        if not S['result']: err('Настройки доступны только в лобби.')
        if a=='layout':
            layout=d.get('layout')
            if not valid_layout(layout,w): err('Ёмкости пересекаются или выходят за границы.')
            if any((l['width'],l['depth'])!=(w['layout'][k]['width'],w['layout'][k]['depth']) for k,l in layout.items()):err('Размер меняется через улучшение.')
            w['layout']=layout; event(t,'layout'); return 'Раскладка сохранена.'
        if S['shift']==0 and S['result']!='pass':err('Улучшения после стажировки.')
        kind=d.get('kind'); new=json.loads(json.dumps(w)); cost=0
        if kind in ('grid','tables','burners'):
            value=w[kind]+1; costs=W[{'grid':'grid_prices','tables':'table_prices','burners':'burner_prices'}[kind]]; ix=value if kind=='grid' else value-1
            if ix>=len(costs):err('Максимальное улучшение.')
            cost=costs[ix]; new[kind]=value
        elif kind=='bin':
            k=d.get('ingredient'); l=new['layout'].get(k)
            if l is None:err('Нет ёмкости.')
            width=d.get('width'); depth=d.get('depth')
            if type(width)!=int or type(depth)!=int or not 1<=width<=3 or not 0<=depth<=2:err('Неверный размер.')
            old=capacity(k,l); l.update(width=width,depth=depth)
            if capacity(k,l)<=old:err('Выберите большую ёмкость.')
            cost=W['bin_upgrade_price']
        else:err('Неизвестное улучшение.')
        if not valid_layout(new['layout'],new):err('Сначала освободите соседние клетки.')
        if p['cash']<cost*100:err('Не хватает личных средств.')
        p['cash']-=cost*100; p['workplace']=new; p.pop('bins',None); player_bins(p); event(t,'upgrade',upgrade_kind=kind,cost=cost);return 'Улучшение приобретено.'
    if a=='next_shift':
        if not S['result']: err('Смена ещё продолжается.')
        start_shift(S['shift']+(S['result']=='pass')); fill(); event(t,'shift_start'); return 'Новая смена началась.'
    if S['result']: err('Смена завершена. Вы в лобби.')
    if a in ('pause','resume'):
        desired=a=='pause'
        if S['paused']!=desired:
            S['paused']=desired; S['last_tick']=time.time(); event(t,a)
        return 'Общая пауза.' if desired else 'Смена продолжена.'
    if S['paused']: err('Смена на паузе.')
    if a=='refill':
        k=d.get('ingredient'); b=player_bins(p).get(k)
        if not cfg()['stock'] or b is None or b['qty']>=b['capacity'] or b['ready']: err('Пополнение недоступно.')
        missing=b['capacity']-b['qty']; duration=refill_duration(missing,b['capacity'])
        b['ready']=clock()+duration; event(t,'refill',ingredient=k,missing=missing,duration=duration); return f'Пополняем гастроёмкость: {duration:.1f} с.'
    if a=='claim':
        table=free_table(t)
        if table is None: err('Все ваши столы заняты.')
        o=next((o for o in S['orders'] if o['id']==d.get('id')),None)
        if not o or o['owner']: err('Заказ уже занят или завершён.')
        o.update(owner=t,table=table,status='assembling'); event(t,'claim',order=o['id'],table=table); return
    o=next((o for o in S['orders'] if o['owner']==t and o['id']==d.get('id')),None)
    if not o: err('Выберите свой заказ.')
    r=R[o['items'][o['index']]]
    if a=='release':
        if o['status'] in ('heating','ready','overdue'): err('Сначала снимите блюдо с оборудования.')
        o.update(owner=None,table=None,status='open',stack=[],op_index=0); event(t,'release',order=o['id']); return
    if a in ('add','undo','clear'):
        if o['status']!='assembling' or o['op_index']>0: err('Состав после нагрева менять нельзя.')
        if a=='add':
            k=d.get('ingredient'); b=player_bins(p).get(k)
            if b is None or len(o['stack'])>=12: err('Нельзя добавить ингредиент.')
            if cfg()['stock']:
                if b['ready']: err('Ёмкость пополняется. Выберите другую.')
                if not b['qty']: err('Ёмкость пуста. Нажмите на неё для пополнения.')
                b['qty']-=1
            o['stack'].append(k); event(t,'ingredient',order=o['id'],ingredient=k)
        elif a=='undo':
            if o['stack']: o['stack'].pop(); event(t,'undo',order=o['id'])
        else: o['stack']=[]; event(t,'clear',order=o['id'])
        return
    if a=='submit':
        if o['status']=='overdue':
            spec=E[r['operations'][o['op_index']]]; o.update(status='heating',ready_at=clock()+spec['duration'],burn_at=clock()+spec['duration']+spec['grace']);event(t,'operation_restart',order=o['id']);return 'Повторный нагрев.'
        if o['status']=='heating': err('Рано снимать: дождитесь таймера.')
        if o['stack']!=r['ingredients']:
            p['errors']+=1; event(t,'recipe_error',order=o['id'],actual=o['stack'],expected=r['ingredients']); return 'Неверный состав или порядок укладки.'
        if o['status']=='ready':
            table=free_table(t)
            if table is None:err('Освободите стол для снятия блюда.')
            o.update(status='assembling',table=table,burner=None,op_index=o['op_index']+1,ready_at=0,burn_at=0); event(t,'operation_collect',order=o['id']); return 'Снято вовремя. Теперь можно выдать.'
        if o['op_index']<len(r['operations']):
            op=r['operations'][o['op_index']]; spec=E[op]
            used={x.get('burner') for x in S['orders'] if x['owner']==t and x['status'] in ('heating','ready','overdue')}; burner=next((i for i in range(w['burners']) if i not in used),None)
            if burner is None:err('Все ваши конфорки заняты.')
            o.update(status='heating',table=None,burner=burner,ready_at=clock()+spec['duration'],burn_at=clock()+spec['duration']+spec['grace']); event(t,'operation_start',order=o['id']); return
        p['items']+=1; event(t,'item_complete',order=o['id'],recipe=o['items'][o['index']]); o['index']+=1
        if o['index']<len(o['items']): o.update(status='assembling',stack=[],op_index=0); return 'Следующее блюдо заказа.'
        value=price(o); S['money']+=value; S['completed']+=1; p['completed']+=1; p['shift_completed']+=1; p['shift_earned']+=value; p['cash']+=value; outcome(True); event(t,'order_complete',order=o['id'],paid=value,maximum=base_price(o)); S['orders'].remove(o); check_end(); fill(); return f'Заказ выдан: +{value/100:.2f} руб.'
    err('Неизвестное действие.')
LEADERBOARD_LIMIT=10
MILESTONES=((1,'Первый заказ'),(15,'15 заказов'),(50,'50 заказов'),(100,'100 заказов'),(250,'250 заказов'))
def ranked_profiles():
    return sorted(S['players'].items(),key=lambda kv:(-kv[1].get('completed',0),-kv[1].get('cash',0),kv[1]['name'].casefold()))
def profile_summary(t):
    p=S['players'][t]
    completed=p.get('completed',0)
    return {'name':p['name'],'rank':next(i for i,(k,_) in enumerate(ranked_profiles(),1) if k==t),
            'completed':completed,'items':p.get('items',0),'cash':p.get('cash',0)/100,
            'achievements':[label for count,label in MILESTONES if completed>=count],
            'next_milestone':next((count for count,_ in MILESTONES if count>completed),None)}
def leaderboard():
    """Saved local profiles, including offline players; never expose tokens or private fields."""
    ordered=[p for _,p in ranked_profiles()]
    rows=[]
    for rank,p in enumerate(ordered[:LEADERBOARD_LIMIT],1):
        completed=p.get('completed',0)
        rows.append({'rank':rank,'name':p['name'],'completed':completed,'items':p.get('items',0),
                     'cash':p.get('cash',0)/100,'online':active(p),
                     'achievements':[label for count,label in MILESTONES if completed>=count]})
    return {'players':rows,'total':len(ordered),'limit':LEADERBOARD_LIMIT}
def public_id(t): return hashlib.sha256(t.encode()).hexdigest()[:16] if t else None
def view(t):
    c=cfg(); return {'version':VERSION,'me':public_id(t),'content':C,'shift':S['shift']+1,'config':{**c,'tables':table_count(S['players'][t])},'workplace':workplace(S['players'][t]),'cash':S['players'][t]['cash']/100,'maximum':S['maximum']/100,'shift_players':S['shift_players'],'money':S['money']/100,'completed':S['completed'],'expired':S['expired'],'generated':S['generated'],'clock':clock(),'result':S['result'],'paused':S['paused'],'phase':'lobby' if S['result'] else 'paused' if S['paused'] else 'playing','next_config':SH[min(S['shift']+int(S['result']=='pass'),len(SH)-1)],'leaderboard':leaderboard() if S['result'] else None,'profile':profile_summary(t) if S['result'] else None,'bins':player_bins(S['players'][t]),'players':[{'id':public_id(k),'name':v['name'],'completed':v['completed'],'errors':v['errors'] if k==t else None,'items':v['items'],'shift_completed':v.get('shift_completed',0),'shift_earned':v.get('shift_earned',0)/100,'online':active(v)} for k,v in S['players'].items() if active(v) or k==t or v.get('shift_completed',0)],'orders':[{**o,'owner':public_id(o['owner']),'price':price(o)/100,'max_price':base_price(o)/100} for o in S['orders']]}
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def sendj(self,d,status=200):
        b=json.dumps(d,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u=urlparse(self.path)
        if u.path=='/api/version': return self.sendj({'version':VERSION,'database_schema':RELEASE['database_schema']})
        if u.path=='/api/profile':
            with LOCK:
                t=self.headers.get('X-Player-Token','')
                if t not in S['players']: return self.sendj({'error':'Сохранённый профиль не найден.'},401)
                return self.sendj(profile_summary(t))
        if u.path=='/api/leaderboard':
            with LOCK: return self.sendj(leaderboard())
        if u.path=='/api/state':
            with LOCK:
                t=self.headers.get('X-Player-Token','')
                if t not in S['players']: return self.sendj({'error':'Войдите в игру.'},401)
                tick(); S['players'][t]['seen']=time.time(); save(); return self.sendj(view(t))
        if u.path.startswith('/audio/pack_') and u.path.endswith('.wav'):
            key=u.path[len('/audio/pack_'):-4]
            if key not in AUDIO_KEYS:return self.send_error(404)
            b=LOCAL_AUDIO.get(key)
            if b is None:b=(ROOT/'web'/'audio'/(AUDIO_FALLBACK[key]+'.wav')).read_bytes()
            self.send_response(200); self.send_header('Content-Type','audio/wav'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b); return
        paths={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
        if u.path not in paths:
            for folder,ext in [('icons','.svg'),('audio','.wav')]:
                prefix='/'+folder+'/'
                if u.path.startswith(prefix):
                    name=u.path[len(prefix):]
                    if name and name.endswith(ext) and name[:-len(ext)].replace('_','').isalnum() and (ROOT/'web'/folder/name).is_file():paths[u.path]=folder+'/'+name
            if u.path not in paths:return self.send_error(404)
        f=ROOT/'web'/paths[u.path]; b=f.read_bytes();
        if f.suffix=='.html': b=b.replace(b'{{VERSION}}',VERSION.encode('ascii'))
        self.send_response(200); self.send_header('Content-Type',{'html':'text/html; charset=utf-8','js':'application/javascript; charset=utf-8','css':'text/css; charset=utf-8','svg':'image/svg+xml','wav':'audio/wav'}[f.suffix[1:]]); self.send_header('Cache-Control','no-cache'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=8192: return self.sendj({'error':'Неверный запрос'},400)
            d=json.loads(self.rfile.read(length)); assert isinstance(d,dict)
            with LOCK:
                tick(); t=d.get('token','')
                if self.path=='/api/join':
                    if t not in S['players']:
                        if sum(active(p) for p in S['players'].values())>=C['max_players']: err('Смена заполнена.')
                        name=str(d.get('name','')).strip()[:24]
                        if not name: err('Введите имя игрока.')
                        t=secrets.token_urlsafe(24); S['players'][t]={'name':name,'seen':time.time(),'completed':0,'items':0,'errors':0,'expired':0}; event(t,'join')
                    elif not active(S['players'][t]) and sum(active(p) for p in S['players'].values())>=C['max_players']: err('Смена заполнена.')
                    S['players'][t]['seen']=time.time(); save(); return self.sendj({'token':t,'state':view(t)})
                if self.path=='/api/action':
                    if t not in S['players']: err('Сначала войдите в игру.')
                    rid=d.get('request_id')
                    if rid is None:
                        msg=action(t,d.get('action'),d); save(); return self.sendj({'state':view(t),'message':msg or ''})
                    if not isinstance(rid,str) or not 1<=len(rid)<=96: err('Неверный ID команды.')
                    history=S['players'][t].setdefault('requests',{})
                    fingerprint=hashlib.sha256(json.dumps({k:v for k,v in d.items() if k not in ('token','request_id')},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                    if rid in history:
                        previous=history[rid]
                        if previous['fingerprint']!=fingerprint: err('ID команды уже использован.')
                        return self.sendj({'error':previous['message']} if previous['status']==400 else {'state':view(t),'message':previous['message']},previous['status'])
                    status=200
                    try: msg=action(t,d.get('action'),d) or ''
                    except (ValueError,TypeError,KeyError) as e: status=400; msg=str(e) or 'Неверный запрос'
                    history[rid]={'fingerprint':fingerprint,'status':status,'message':msg}
                    while len(history)>256: del history[next(iter(history))]
                    save()
                    return self.sendj({'error':msg} if status==400 else {'state':view(t),'message':msg},status)
                return self.sendj({'error':'Не найдено'},404)
        except (ValueError,AssertionError,TypeError,KeyError) as e:
            with LOCK: save()
            return self.sendj({'error':str(e) or 'Неверный запрос'},400)
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--port',type=int,default=8766); ap.add_argument('--host',default='0.0.0.0'); ap.add_argument('--db',default=str(ROOT/RELEASE['database_file'])); args=ap.parse_args(); init(args.db)
    print(f'uRestaurant {VERSION}',flush=True)
    print(f'uRestaurant: http://127.0.0.1:{args.port}',flush=True)
    try:
        for ip in sorted(set(socket.gethostbyname_ex(socket.gethostname())[2])): print(f'LAN: http://{ip}:{args.port}',flush=True)
    except OSError: pass
    ThreadingHTTPServer((args.host,args.port),Handler).serve_forever()

import concurrent.futures,json,socket,subprocess,sys,tempfile,time,urllib.request,urllib.error
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from uAudioPack import KEYS, import_pack, load_local, find_local_pack, load_bundled, active_pack
from unittest.mock import patch
import hashlib,uAudioPack
import io,wave,zipfile
with tempfile.TemporaryDirectory() as td:
 root=Path(td); data=io.BytesIO()
 with wave.open(data,'wb') as w:
  w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000);w.writeframes(b'\x00\x00'*480)
 archive=root/'test.zip'
 with zipfile.ZipFile(archive,'w') as z:
  for key in KEYS:z.writestr('game_48k_16bit/'+key+'.wav',data.getvalue())
 with tempfile.TemporaryDirectory() as source:
  source=Path(source); approved=source/'uRestaurant_Audio_1.0.zip'
  approved.write_bytes(archive.read_bytes())
  with patch.object(uAudioPack,'ASSET_SHA256',hashlib.sha256(approved.read_bytes()).hexdigest()):
   assert find_local_pack(root,[source])=='IMPORTED' and len(load_local(root))==12
   assert find_local_pack(root,[source])=='LOCAL'
 with tempfile.TemporaryDirectory() as empty:
  assert find_local_pack(empty,[source])=='NOT_FOUND'
 assert import_pack(root,archive)==12 and len(load_local(root))==12
 with zipfile.ZipFile(archive,'w') as z:z.writestr('invalid.wav',b'bad')
 try:import_pack(root,archive)
 except ValueError:pass
 else:raise AssertionError('Invalid pack accepted')
 assert len(load_local(root))==12
 folder=root/'web'/'audio'/'original';folder.mkdir(parents=True)
 for key in KEYS:
  (folder/(key+'.wav')).write_bytes(data.getvalue())
 assert len(load_bundled(root))==12
 assert active_pack(root)==load_bundled(root)
 (folder/(KEYS[0]+'.wav')).unlink()
 assert not load_bundled(root) and active_pack(root)==load_local(root)
 print('PASS audio pack import, rejection, preservation and bundle priority')
bundle=load_bundled(ROOT)
assert len(bundle)==12, 'Missing bundled original Master 1.2 WAV files'
with tempfile.TemporaryDirectory() as td:
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 p=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--host','127.0.0.1','--port',str(port),'--db',str(Path(td)/'db')],stdout=subprocess.DEVNULL)
 url=f'http://127.0.0.1:{port}'
 version=json.loads((ROOT/'version.json').read_text())['version']
 def req(path,body=None,t=''):
  r=urllib.request.Request(url+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json','X-Player-Token':t})
  try:
   with urllib.request.urlopen(r,timeout=2) as res:return res.status,json.load(res)
  except urllib.error.HTTPError as e:return e.code,json.load(e)
 def act(t,a,**d):return req('/api/action',{'token':t,'action':a,**d})
 try:
  for _ in range(50):
   try:
    with urllib.request.urlopen(url,timeout=2) as r:
     html=r.read().decode();assert 'Посетители' in html and f'<title>uRestaurant {version}</title>' in html and '{{VERSION}}' not in html;assert f'/app.js?v={version}' in html;break
   except OSError:time.sleep(.1)
  assert req('/api/version')[1]['version']==version
  assert req('/api/leaderboard')[1]=={'players':[],'total':0,'limit':10}
  assert req('/api/state')[0]==401
  assert req('/api/profile')[0]==401
  for path,typ,magic in [('/icons/bun.svg','image/svg+xml',b'<svg'),('/audio/tap.wav','audio/wav',b'RIFF')]:
   with urllib.request.urlopen(url+path,timeout=2) as res:assert res.headers['Content-Type']==typ and res.read().startswith(magic)
  for key in KEYS:
   with urllib.request.urlopen(url+'/audio/pack_'+key+'.wav',timeout=2) as res:assert res.headers['Content-Type']=='audio/wav' and res.read()==bundle[key]
  print('PASS audio HTTP 12/12')
  a=req('/api/join',{'name':'A'})[1];b=req('/api/join',{'name':'B'})[1];ta,tb=a['token'],b['token'];assert a['state']['version']==version;assert a['state']['phase']=='lobby';oid=act(ta,'next_shift')[1]['state']['orders'][0]['id']
  with concurrent.futures.ThreadPoolExecutor() as ex: codes=list(ex.map(lambda t:act(t,'claim',id=oid)[0],[ta,tb]))
  assert sorted(codes)==[200,400];winner=ta if codes[0]==200 else tb
  for i,k in enumerate(['bun','sauce','patty','bun']):
   args={'id':oid,'ingredient':k,'request_id':f'add-{i}'}
   assert act(winner,'add',**args)[0]==200
   assert act(winner,'add',**args)[0]==200
   assert len(next(o for o in req('/api/state',t=winner)[1]['orders'] if o['id']==oid)['stack'])==i+1
  assert act(winner,'add',id=oid,ingredient='sauce',request_id='add-0')[0]==400
  with concurrent.futures.ThreadPoolExecutor() as ex:
   assert list(ex.map(lambda _:act(winner,'submit',id=oid,request_id='submit-1')[0],range(2)))==[200,200]
  assert act(winner,'submit',id=oid,request_id='submit-1')[0]==200
  assert req('/api/state',t=ta)[1]['completed']==req('/api/state',t=tb)[1]['completed']==1
  rank=req('/api/leaderboard')[1];assert rank['total']==2
  first=rank['players'][0];assert first['completed']==1 and first['cash']>0 and first['achievements']==['Первый заказ']
  assert first['name']==('A' if winner==ta else 'B')
  personal=req('/api/profile',t=winner)[1]
  assert personal['rank']==1 and personal['cash']==first['cash'] and personal['completed']==1 and personal['next_milestone']==15
  assert set(personal)=={'name','rank','completed','items','cash','achievements','next_milestone'}
  assert winner not in json.dumps(personal)
  assert ta not in json.dumps(rank) and tb not in json.dumps(rank)
  assert act(winner,'leave')[0]==200
  assert req('/api/leaderboard')[1]['players'][0]['online']==False
  assert req('/api/profile',t=winner)[1]==personal
  assert req('/api/leaderboard')[1]['players'][0]['online']==False
  assert req('/api/join',{'token':winner})[0]==200
  print('PASS leaderboard: anonymous read, saved balance, achievements, offline and no tokens')
  assert act(ta,'pause')[1]['state']['phase']=='paused'
  sa=req('/api/state',t=ta)[1];time.sleep(.5);sb=req('/api/state',t=tb)[1];assert sa['clock']==sb['clock'] and sa['orders']==sb['orders']
  assert act(tb,'resume')[1]['state']['phase']=='playing'
  print('PASS HTTP: two independent sessions, atomic claim, shared completion, visible customer markup, duplicate add/submit and conflicting IDs')
 finally:p.terminate();p.wait()

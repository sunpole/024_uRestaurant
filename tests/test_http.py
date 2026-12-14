import concurrent.futures,json,socket,subprocess,sys,tempfile,time,urllib.request,urllib.error
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from uAudioPack import KEYS, import_pack, load_local, sync_github
from unittest.mock import patch
import uAudioPack
import io,wave,zipfile
with tempfile.TemporaryDirectory() as td:
 root=Path(td); data=io.BytesIO()
 with wave.open(data,'wb') as w:
  w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000);w.writeframes(b'\x00\x00'*480)
 archive=root/'test.zip'
 with zipfile.ZipFile(archive,'w') as z:
  for key in KEYS:z.writestr('game_48k_16bit/'+key+'.wav',data.getvalue())
 assert import_pack(root,archive)==12 and len(load_local(root))==12
 with zipfile.ZipFile(archive,'w') as z:z.writestr('invalid.wav',b'bad')
 try:import_pack(root,archive)
 except ValueError:pass
 else:raise AssertionError('Invalid pack accepted')
 assert len(load_local(root))==12
 with patch.object(uAudioPack.shutil,'which',side_effect=AssertionError('Local audio should not use network')):
  assert sync_github(root)=='LOCAL'
 with tempfile.TemporaryDirectory() as empty:
  with patch.object(uAudioPack.shutil,'which',return_value=None):
   assert sync_github(empty)=='GH_NOT_INSTALLED'
  with patch.object(uAudioPack.shutil,'which',return_value='gh'), patch.object(uAudioPack.subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'false',b'')) as cli:
   assert sync_github(empty)=='PRIVATE_REPO_UNAVAILABLE' and cli.call_count==1
 print('PASS audio pack import, rejection, preservation and private sync guards')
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
  for path,typ,magic in [('/icons/bun.svg','image/svg+xml',b'<svg'),('/audio/tap.wav','audio/wav',b'RIFF')]:
   with urllib.request.urlopen(url+path,timeout=2) as res:assert res.headers['Content-Type']==typ and res.read().startswith(magic)
  for key in KEYS:
   with urllib.request.urlopen(url+'/audio/pack_'+key+'.wav',timeout=2) as res:assert res.headers['Content-Type']=='audio/wav' and res.read().startswith(b'RIFF')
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
  assert act(ta,'pause')[1]['state']['phase']=='paused'
  sa=req('/api/state',t=ta)[1];time.sleep(.5);sb=req('/api/state',t=tb)[1];assert sa['clock']==sb['clock'] and sa['orders']==sb['orders']
  assert act(tb,'resume')[1]['state']['phase']=='playing'
  print('PASS HTTP: two independent sessions, atomic claim, shared completion, visible customer markup, duplicate add/submit and conflicting IDs')
 finally:p.terminate();p.wait()

import unittest,tempfile,sys,time,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1])); import server as g
class Game(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); g.init(str(Path(self.tmp.name)/'test.sqlite')); self.a='a';self.b='b'
  for t in (self.a,self.b):g.S['players'][t]={'name':t,'seen':time.time(),'completed':0,'items':0,'errors':0,'expired':0}
  g.action('a','next_shift',{})
 def tearDown(self):g.DB.close();self.tmp.cleanup()
 def advance(self,s):
  g.S['clock']+=s;g.tick()
 def claim(self,t='a'):
  g.fill(); o=next(o for o in g.S['orders'] if not o['owner']);g.action(t,'claim',{'id':o['id']});return o
 def act(self,o,a,t='a',**kw):return g.action(t,a,{'id':o['id'],**kw})
 def assemble(self,o,t='a'):
  for k in g.R[o['items'][o['index']]]['ingredients']:self.act(o,'add',t,ingredient=k)
 def complete(self,o,t='a'):
  while o in g.S['orders']:
   self.assemble(o,t);self.act(o,'submit',t)
 def test_training_order_and_multiplayer(self):
  o=self.claim();self.act(o,'add',ingredient='patty');self.assertIn('Неверный',self.act(o,'submit'));self.act(o,'clear')
  with self.assertRaises(ValueError):g.action('b','claim',{'id':o['id']})
  self.complete(o)
  for i in range(14):self.advance(3);t='a' if i%2 else 'b';self.complete(self.claim(t),t)
  self.assertEqual(g.S['completed'],15);self.assertEqual(g.S['result'],'pass');g.action('a','next_shift',{});self.assertEqual(g.cfg()['tables'],2)
  o=self.claim();self.advance(3);p=self.claim();self.assertNotEqual(o['table'],p['table']);self.assertEqual(g.view('b')['orders'][0]['owner'],g.public_id('a'))
 def test_heat_and_refill(self):
  g.start_shift(2);g.fill();o=self.claim();o['items']=['hotburger'];self.assemble(o);self.act(o,'submit');self.assertEqual(o['status'],'heating')
  with self.assertRaises(ValueError):self.act(o,'submit')
  self.advance(5.1);self.assertEqual(o['status'],'ready');self.advance(6.1);self.assertEqual(o['status'],'overdue');self.assertEqual(o['op_index'],0)
  self.act(o,'submit');self.advance(5.1);self.act(o,'submit');self.assertEqual(o['op_index'],1);self.act(o,'submit');self.assertNotIn(o,g.S['orders'])
  g.player_bins(g.S['players']['a'])['bun']['qty']=0;g.action('a','refill',{'ingredient':'bun'});self.advance(3);self.assertEqual(g.player_bins(g.S['players']['a'])['bun']['qty'],0);self.advance(1.1);self.assertEqual(g.player_bins(g.S['players']['a'])['bun']['qty'],g.player_bins(g.S['players']['a'])['bun']['capacity'])
 def test_price_and_expiry(self):
  o=self.claim();full=g.price(o);g.S['clock']=o['ideal']+10;self.assertLess(g.price(o),full);g.S['clock']=o['deadline']+.1;g.tick();self.assertEqual(g.S['money'],-500);self.assertEqual(g.S['expired'],1)
 def test_training_retry(self):
  g.S['clock']=181;g.S['outcomes']=[[20+i*10,i<3] for i in range(10)];g.check_end();self.assertEqual(g.S['result'],'retry');g.action('a','next_shift',{});self.assertEqual(g.S['shift'],0);self.assertEqual(g.S['completed'],0)
 def test_idle_training_restarts(self):
  # Reproduce a full idle session with the actual arrival/deadline rules.
  for i in range(1,181):
   g.S['clock']=i;g.tick()
  self.assertEqual(g.S['result'],'retry')
  self.assertLess(len(g.S['outcomes']),g.RULE['training_min_sample'])
  g.action('a','next_shift',{});self.assertEqual(g.S['completed'],0);self.assertEqual(g.S['shift'],0)
 def test_leaderboard_saved_offline_profiles_and_milestones(self):
  a,b=g.S['players']['a'],g.S['players']['b']
  a.update(name='Cook <A>',completed=50,cash=1200,items=55,seen=0)
  b.update(name='Cook B',completed=50,cash=1400,items=70,seen=0)
  for i in range(12):
   g.S['players']['secret-'+str(i)]={'name':'Other '+str(i),'seen':0,'completed':0,'cash':99999,'items':0,'errors':0,'expired':0}
  g.save();g.DB.close();g.init(str(Path(self.tmp.name)/'test.sqlite'))
  result=g.leaderboard();self.assertEqual(result['total'],14);self.assertEqual(len(result['players']),10)
  first,second=result['players'][:2]
  self.assertEqual((first['name'],first['rank'],first['cash']),('Cook B',1,14.0))
  self.assertEqual((second['name'],second['rank'],second['items']),('Cook <A>',2,55))
  self.assertEqual(first['achievements'],['Первый заказ','15 заказов','50 заказов'])
  self.assertFalse(first['online'])
  self.assertEqual(set(first),{'rank','name','completed','items','cash','online','achievements'})
  self.assertNotIn('secret-',str(result))
 def test_release_version(self):
  import json
  release=json.loads((g.ROOT/'version.json').read_text())
  self.assertEqual(g.view('a')['version'],release['version'])
  self.assertEqual(g.VERSION,release['version'])
 def test_persistence(self):
  o=self.claim();self.complete(o);g.save();g.DB.close();g.init(str(Path(self.tmp.name)/'test.sqlite'));self.assertEqual(g.S['completed'],1);self.assertEqual(g.S['players']['a']['completed'],1)
 def test_wave_and_financial_goal(self):
  g.start_shift(3);g.fill();self.assertEqual(len(g.S['orders']),6);self.assertTrue(all(o['deadline']>g.clock() for o in g.S['orders']));g.S.update(generated=g.cfg()['target'],orders=[],money=4999);g.check_end();self.assertEqual(g.S['result'],'retry')
 def test_shared_pause_and_lobby(self):
  g.start_shift(2);g.fill();o=self.claim();o['items']=['hotburger'];self.assemble(o);self.act(o,'submit');g.player_bins(g.S['players']['a'])['bun']['qty']=6;g.action('a','refill',{'ingredient':'bun'})
  g.action('a','pause',{});before=g.clock();p=g.price(o);g.S['last_tick']=time.time()-10;g.tick()
  self.assertEqual(g.clock(),before);self.assertEqual(g.price(o),p);self.assertEqual(g.view('b')['phase'],'paused');self.assertEqual(o['status'],'heating');self.assertGreater(g.player_bins(g.S['players']['a'])['bun']['ready'],before)
  with self.assertRaises(ValueError):g.action('b','submit',{'id':o['id']})
  g.save();g.DB.close();g.init(str(Path(self.tmp.name)/'test.sqlite'));self.assertTrue(g.S['paused']);g.action('b','resume',{});self.assertEqual(g.view('a')['phase'],'playing');self.assertAlmostEqual(g.clock(),before)
  g.S.update(result='pass');g.S['last_tick']=time.time()-10;g.tick();self.assertEqual(g.clock(),before);self.assertEqual(g.view('b')['phase'],'lobby');g.action('b','next_shift',{});self.assertEqual(g.S['shift'],3);self.assertFalse(g.S['paused']);self.assertEqual(g.view('a')['phase'],'playing')
 def test_early_refill(self):
  g.start_shift(2);g.fill();o=self.claim();b=g.player_bins(g.S['players']['a'])['bun'];b['qty']=b['capacity']-1;now=g.clock();g.action('a','refill',{'ingredient':'bun'});self.assertAlmostEqual(b['ready']-now,2)
  with self.assertRaises(ValueError):g.action('a','refill',{'ingredient':'bun'})
  with self.assertRaises(ValueError):self.act(o,'add',ingredient='bun')
  self.advance(2.01);self.assertEqual(b['qty'],g.player_bins(g.S['players']['a'])['bun']['capacity']);self.assertEqual(b['ready'],0)
  with self.assertRaises(ValueError):g.action('a','refill',{'ingredient':'bun'})
  b['qty']=b['capacity']-4;self.assertAlmostEqual(g.refill_duration(4),2+6/7);g.action('a','refill',{'ingredient':'bun'});self.advance(3);self.assertEqual(b['qty'],g.player_bins(g.S['players']['a'])['bun']['capacity']);self.assertEqual(g.refill_duration(8),4)
 def test_workplace_and_upgrades(self):
  import copy
  g.S['result']='pass';a=g.S['players']['a'];b=g.S['players']['b'];w=g.workplace(a);g.workplace(b);a['cash']=100000
  l=copy.deepcopy(w['layout']);l['bun']['col'],l['patty']['col']=l['patty']['col'],l['bun']['col'];g.action('a','layout',{'layout':l});self.assertNotEqual(g.workplace(a)['layout'],g.workplace(b)['layout'])
  invalid=copy.deepcopy(l);invalid['bun']['col']=invalid['patty']['col']
  with self.assertRaises(ValueError):g.action('a','layout',{'layout':invalid})
  g.action('a','upgrade',{'kind':'grid'});self.assertEqual(g.workplace(a)['grid'],1);self.assertEqual(g.workplace(b)['grid'],0)
  g.action('a','upgrade',{'kind':'burners'});self.assertEqual(g.workplace(a)['burners'],2)
  g.action('a','upgrade',{'kind':'bin','ingredient':'bun','width':1,'depth':2});self.assertEqual(g.player_bins(a)['bun']['capacity'],20)
  g.action('a','next_shift',{});self.assertEqual(g.cfg()['target'],70);self.assertEqual(g.cfg()['min'],100);self.assertEqual(g.S['shift_players'],2)
 def test_independent_stations_and_leave(self):
  g.start_shift(2);g.fill();o=self.claim();o['items']=['hotburger'];self.assemble(o);self.act(o,'submit');self.assertIsNone(o['table']);self.assertEqual(o['burner'],0)
  self.advance(4);b=self.claim('b');b['items']=['hotburger'];self.assemble(b,'b');self.act(b,'submit','b');self.assertEqual(b['burner'],0);self.assertIsNone(b['table']);self.assertNotEqual(g.player_bins(g.S['players']['a']),{})
  g.action('a','leave',{});self.assertIsNone(o['owner']);self.assertIsNone(o['burner']);self.assertEqual(b['owner'],'b');self.assertFalse(g.active(g.S['players']['a']))
 def test_maximum_and_personal_cash(self):
  o=self.claim();maximum=g.S['maximum'];self.complete(o);self.assertGreater(g.S['players']['a']['cash'],0);self.assertEqual(g.S['players']['b']['cash'],0);self.assertGreaterEqual(g.S['maximum'],maximum);self.assertEqual(g.S['players']['a']['shift_earned'],g.S['money'])
if __name__=='__main__':unittest.main(verbosity=2)

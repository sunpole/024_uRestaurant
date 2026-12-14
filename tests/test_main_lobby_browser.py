"""Main lobby: real saved profile, rating and safe cancellation, desktop/mobile."""
import subprocess,sys,tempfile,time,socket,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as td:
 with socket.socket() as sock:
  sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 server=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--host','127.0.0.1','--port',str(port),'--db',str(Path(td)/'test.sqlite')],stdout=subprocess.DEVNULL)
 url=f'http://127.0.0.1:{port}'
 try:
  for i in range(50):
   try:
    with urllib.request.urlopen(url+'/api/version',timeout=1):break
   except OSError:time.sleep(.1)
  else:raise RuntimeError('Server did not start')
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True)
   for i,(width,height) in enumerate([(1200,675),(844,390)]):
    page=browser.new_page(viewport={'width':width,'height':height},has_touch=i==1,is_mobile=i==1)
    page.goto(url)
    page.wait_for_function("document.querySelector('#lobbyConnection').textContent==='Сервер доступен'")
    name='QA <Cook> '+str(i)
    page.locator('#name').fill(name)
    page.locator('#joinForm [type=submit]').click()
    page.wait_for_selector('#join',state='hidden')
    saved=page.evaluate("localStorage.getItem('ur-token-v4')")
    assert saved
    page.locator('[data-action=leave_lobby]').click()
    page.wait_for_selector('#join:visible')
    page.wait_for_function("document.querySelector('#savedProfile .profile-title strong')!==null")
    assert page.locator('#savedProfile .profile-title strong').inner_text()==name
    assert page.locator('#savedProfile .profile-stats b').count()==3
    assert page.locator('#savedProfile progress').get_attribute('max')=='1'
    page.wait_for_selector('#startRanking tr.rank-self')
    assert name in page.locator('#startRanking tr.rank-self').inner_text()
    assert page.locator('#name').is_hidden()
    play=page.locator('#joinForm [type=submit]')
    play.scroll_into_view_if_needed()
    box=play.bounding_box();assert box and box['height']>=44
    assert box['x']>=0 and box['x']+box['width']<=width+1
    assert box['y']>=-1 and box['y']+box['height']<=height+1
    page.locator('#newProfile').click()
    assert page.evaluate("localStorage.getItem('ur-token-v4')")==saved
    assert page.locator('#name').is_visible()
    page.locator('#cancelProfile').click()
    assert page.evaluate("localStorage.getItem('ur-token-v4')")==saved
    assert page.locator('#name').is_hidden()
    play.click()
    page.wait_for_selector('#join',state='hidden')
    assert page.evaluate("localStorage.getItem('ur-token-v4')")==saved
    print(f'PASS lobby {width}x{height}: saved identity, real rank, balance, progress, cancel and rejoin')
    page.close()
   browser.close()
 finally:server.terminate();server.wait(timeout=10)

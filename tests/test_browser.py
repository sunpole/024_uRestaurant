import subprocess,tempfile,sys,time,socket,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as td:
 with socket.socket() as s:s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
 p=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--host','127.0.0.1','--port',str(port),'--db',str(Path(td)/'test.db')],stdout=subprocess.DEVNULL)
 url=f'http://127.0.0.1:{port}'
 try:
  for _ in range(50):
   try:urllib.request.urlopen(url,timeout=1);break
   except OSError:time.sleep(.1)
  with sync_playwright() as pw:
   b=pw.chromium.launch(**({'executable_path':'/usr/bin/chromium'} if Path('/usr/bin/chromium').exists() else {}),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
   a=b.new_context(viewport={'width':1200,'height':675}).new_page(); m=b.new_context(viewport={'width':844,'height':390},has_touch=True,is_mobile=True).new_page()
   for page,name in [(a,'Анна'),(m,'Борис')]:
    page.goto(url);page.locator('#name').fill(name);page.locator('#joinForm button[type=submit]').click();page.wait_for_selector('#join',state='hidden')
   a.locator('[data-action=next_shift]').click();a.wait_for_selector('.customer.hint');m.wait_for_selector('.customer svg')
   a.locator('.customer:not([disabled])').first.click();a.wait_for_selector('.table.selected');a.wait_for_selector('.bin.hint .ingredient[data-ingredient="bun"]')
   # Record real button identities and positions before starting the rapid sequence.
   a.evaluate("""() => {window.qaIngredientNodes = Array.from(document.querySelectorAll('#ingredients .ingredient'));}""")
   a.wait_for_timeout(600)
   assert a.evaluate("window.qaIngredientNodes.every(n => n.isConnected)"), 'Ingredient nodes replaced during polling'
   points={}
   for k in ['bun','sauce','patty']:
    button=a.locator(f'#ingredients .ingredient[data-ingredient="{k}"]')
    button.wait_for(state='visible')
    assert button.is_enabled(), f'Ingredient {k} disabled before sequence'
    box=button.bounding_box()
    assert box is not None, f'Ingredient {k} has no visible bounding box'
    points[k]=(box['x']+box['width']/2,box['y']+box['height']/2)
   # No locator retries between these physical pointer clicks.
   for k in ['bun','sauce','patty','bun']:
    a.mouse.click(*points[k])
   a.wait_for_function("document.querySelectorAll('#recipe .step.done').length===4")
   assert a.evaluate("window.qaIngredientNodes.every(n => n.isConnected)"), 'Ingredient nodes replaced during recipe updates'
   print('PASS rapid clicks: 4/4; ingredient DOM identity preserved',flush=True)
   a.locator('[data-action="submit"]').click();a.wait_for_function("document.querySelector('#summary').textContent.includes('✓ 1')")
   m.wait_for_function("document.querySelector('#summary').textContent.includes('✓ 1')")
   a.locator('#pause').click();m.wait_for_selector('#result:visible');assert 'Пауза' in m.locator('#result').inner_text() or 'приостановлена' in m.locator('#result').inner_text();m.locator('[data-action=resume]').click();a.wait_for_selector('#result',state='hidden')
   # The same responsive DOM, but no global scale on mobile.
   assert m.locator('#game').evaluate("e=>getComputedStyle(e).transform")=='none'
   submit=m.locator('[data-action=submit]').bounding_box();assert submit['height']>=52 and submit['x']>600
   assert m.locator('.ingredient img').count()==9
   assert m.locator('.ingredient').first.bounding_box()['width']>=44
   a.locator('#menuBtn').click();a.wait_for_selector('#menu:visible');m.wait_for_selector('#result:visible')
   a.locator('#continueGame').click();a.wait_for_selector('#menu',state='hidden');m.wait_for_selector('#result',state='hidden')
   a.locator('#menuBtn').click();a.locator('#leaveGame').click();a.wait_for_selector('#join:visible')
   a.locator('#joinForm button[type=submit]').click();a.wait_for_selector('#join',state='hidden')
   print('PASS Chromium: layout, icons, rapid clicks, pause, menu, rejoin');b.close()
 finally:p.terminate();p.wait()

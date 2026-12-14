"""Start-screen and shift-lobby leaderboard desktop/mobile acceptance."""
import json, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as td:
 with socket.socket() as sock:
  sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 process=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--host','127.0.0.1','--port',str(port),'--db',str(Path(td)/'test.sqlite')],stdout=subprocess.DEVNULL)
 url=f'http://127.0.0.1:{port}'
 try:
  for _ in range(50):
   try:
    with urllib.request.urlopen(url+'/api/version',timeout=1):break
   except OSError:time.sleep(.1)
  else:raise RuntimeError('Server did not start')
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True)
   desktop=browser.new_page(viewport={'width':1200,'height':675})
   mobile=browser.new_page(viewport={'width':844,'height':390},has_touch=True,is_mobile=True)
   for page in (desktop,mobile):
    page.goto(url)
    page.wait_for_function("document.querySelector('#startRanking').textContent.includes('Пока нет игроков')")
   desktop.locator('#name').fill('<b>Cook</b>')
   desktop.locator('#joinForm [type=submit]').click()
   desktop.wait_for_selector('#join',state='hidden')
   desktop.wait_for_selector('#result .lobby-ranking')
   assert '<b>Cook</b>' in desktop.locator('.lobby-ranking .rank-name').inner_text()
   assert desktop.locator('.lobby-ranking .rank-name b b').count()==0
   mobile.wait_for_function("document.querySelector('#startRanking').textContent.includes('<b>Cook</b>')")
   assert mobile.locator('#startRanking .rank-name b b').count()==0
   mobile.locator('#name').fill('Observer')
   assert mobile.locator('#joinForm [type=submit]').is_visible()
   mobile.locator('#joinForm [type=submit]').click()
   mobile.wait_for_selector('#join',state='hidden')
   mobile.wait_for_selector('#result .lobby-ranking')
   assert 'Observer' in mobile.locator('.lobby-ranking').inner_text()
   desktop.locator('[data-action=next_shift]').click()
   desktop.wait_for_selector('.customer.hint')
   desktop.locator('.customer:not([disabled])').first.click()
   desktop.wait_for_selector('.table.selected')
   for k in ['bun','sauce','patty','bun']:
    desktop.locator(f'#ingredients .ingredient[data-ingredient="{k}"]').click()
   desktop.wait_for_function("document.querySelectorAll('#recipe .step.done').length===4")
   desktop.locator('[data-action=submit]').click()
   desktop.wait_for_function("document.querySelector('#summary').textContent.includes('✓ 1')")
   guest=browser.new_page(viewport={'width':844,'height':390},has_touch=True,is_mobile=True)
   guest.goto(url)
   guest.wait_for_function("document.querySelector('#startRanking').textContent.includes('Первый заказ')")
   assert guest.locator('#startRanking tbody tr').first.locator('.rank-name').inner_text().strip()=='<b>Cook</b>'
   assert '0.00' not in guest.locator('#startRanking tbody tr').first.locator('.rank-money').inner_text()
   browser.close()
   print('PASS leaderboard browser: desktop, mobile, live refresh, escaped nickname, real achievement and balance')
 finally:process.terminate();process.wait(timeout=10)

"""Verify mobile kitchen geometry with all equipment and all six guests, no scrolling."""
import subprocess,sys,tempfile,time,socket,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import server as game
def seed(path,stock):
    game.init(str(path))
    t='mobile-qa'
    p={'name':'Mobile QA','seen':time.time(),'completed':100,'items':100,'cash':100000,'errors':0,'expired':0}
    game.S['players'][t]=p
    w=game.workplace(p)
    w.update(grid=3,tables=3,burners=3)
    # spread across five physical rows, including a wide bin
    for i,k in enumerate(w['layout']):
        w['layout'][k].update(row=i%5,col=(i//5)*3,width=2 if i==0 else 1)
    assert game.valid_layout(w['layout'],w)
    game.start_shift(3 if stock else 0)
    # Six real orders in the seeded peak-hour case
    game.fill()
    if stock:
        game.S['next_arrival']=game.clock()
        game.fill()
        assert len(game.S['orders'])==6
    game.save();game.DB.close()
    return t
with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    for stock,width,height in [(s,w,h) for s in (False,True) for w,h in [(844,390),(740,360),(640,320)]]:
        db=Path(td)/f'{stock}-{width}.db'
        token=seed(db,stock)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        server=subprocess.Popen([sys.executable,str(ROOT/'server.py'),'--host','127.0.0.1','--port',str(port),'--db',str(db)],stdout=subprocess.DEVNULL)
        url=f'http://127.0.0.1:{port}'
        try:
            for i in range(50):
                try:
                    with urllib.request.urlopen(url+'/api/version',timeout=1):break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Server did not start')
            for _ in range(1):
                page=browser.new_page(viewport={'width':width,'height':height},has_touch=True,is_mobile=True)
                page.add_init_script("localStorage.setItem('ur-token-v4','mobile-qa')")
                page.goto(url)
                page.locator('#joinForm [type=submit]').click()
                page.wait_for_selector('#join',state='hidden')
                page.wait_for_selector('.ingredient')
                assert page.locator('#ingredients .ingredient').count()==9
                assert page.locator('#orders .customer').count()+(page.locator('#orders .empty-customer').count())==6
                if stock:
                    assert page.locator('#ingredients .topup').count()==9
                    assert page.locator('#burners .burner').count()==3
                    assert page.locator('#tables .table').count()==3
                for container,items,minheight in [('#ingredients','#ingredients .ingredient',40),('#ingredients','#ingredients .topup',24),('#orders','#orders .customer',40),('#actions','#actions [data-action=submit]',52)]:
                    parent=page.locator(container).bounding_box()
                    assert parent
                    dims=page.locator(container).evaluate('e=>[e.scrollHeight,e.clientHeight,e.scrollWidth,e.clientWidth]')
                    assert dims[0]<=dims[1]+1 and dims[2]<=dims[3]+1,(width,height,stock,container,dims)
                    for item in page.locator(items).all():
                        b=item.bounding_box()
                        assert b and b['width']>=24 and b['height']>=minheight,(width,height,stock,items,b)
                        assert b['x']>=parent['x']-1 and b['y']>=parent['y']-1 and b['x']+b['width']<=parent['x']+parent['width']+1 and b['y']+b['height']<=parent['y']+parent['height']+1,(items,b,parent)
                        assert b['x']>=0 and b['y']>=0 and b['x']+b['width']<=width+1 and b['y']+b['height']<=height+1
                page.locator('.customer:not([disabled])').first.click()
                page.wait_for_selector('.table.selected')
                for k in ['bun','sauce','patty','bun']:
                    page.locator(f'#ingredients .ingredient[data-ingredient="{k}"]').tap()
                page.wait_for_function("document.querySelectorAll('#recipe .step.done').length===4")
                page.locator('[data-action=submit]').tap()
                page.wait_for_function("document.querySelector('#summary').textContent.includes('✓ 1') || document.querySelector('#summary').textContent.includes('✓ 2') || document.querySelector('#summary').textContent.includes('✓ 3')")
                print(f'PASS mobile no-scroll {width}x{height} stock={stock}: nine bins, six guest slots, touch recipe, fixed serve')
                page.close()
        finally:server.terminate();server.wait(timeout=10)
    browser.close()

"""Targeted visual-system checks, not a full accessibility certification."""
import subprocess,sys,tempfile,time,socket,urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
def luminance(rgb):
    vals=[int(v,16)/255 for v in (rgb[1:3],rgb[3:5],rgb[5:7])]
    vals=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in vals]
    return sum(a*b for a,b in zip(vals,(.2126,.7152,.0722)))
def contrast(a,b):
    x,y=sorted((luminance(a),luminance(b)))
    return (y+.05)/(x+.05)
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
        else:raise RuntimeError('Test server not ready')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            for i,(width,height) in enumerate([(1200,675),(844,390)]):
                page=browser.new_page(viewport={'width':width,'height':height},has_touch=i==1,is_mobile=i==1,reduced_motion='reduce')
                page.goto(url)
                page.wait_for_selector('#startRanking')
                tokens=page.evaluate("""() => Object.fromEntries(['ink','paper','muted','on-dark','primary','brand','danger','success','success-fill','gold-dark','focus'].map(k=>[k,getComputedStyle(document.documentElement).getPropertyValue('--'+k).trim()]))""")
                for fg,bg in [('ink','paper'),('muted','paper'),('on-dark','primary'),('on-dark','brand'),('danger','paper'),('success','success-fill'),('gold-dark','paper'),('focus','paper')]:
                    ratio=contrast(tokens[fg],tokens[bg])
                    assert ratio>=4.5,(fg,bg,ratio)
                    if i==0:print(f'PASS contrast {fg}/{bg}: {ratio:.2f}:1')
                label=page.get_by_label('Игровое имя',exact=True)
                assert label.count()==1
                label.focus()
                page.keyboard.press('Tab')
                play=page.locator('#joinForm [type=submit]')
                assert play.evaluate('e=>e===document.activeElement && getComputedStyle(e).outlineStyle==="solid" && parseFloat(getComputedStyle(e).outlineWidth)>=3')
                box=play.bounding_box();assert box and box['height']>=44
                assert box['x']>=0 and box['x']+box['width']<=width+1
                label.fill('Design QA '+str(i));play.click()
                page.wait_for_selector('#join',state='hidden')
                if i==0:
                    page.locator('[data-action=next_shift]').click()
                    page.wait_for_selector('.customer.hint')
                else:
                    page.wait_for_selector('.customer.hint')
                submit=page.locator('#actions [data-action=submit]')
                box=submit.bounding_box();assert box and box['height']>=52
                assert box['y']+box['height']<=height+1,(width,height,box)
                assert page.get_by_label('Убрать последний ингредиент').count()==1
                for target in ['#menuBtn','#pause','#sound']:
                    b=page.locator(target).bounding_box()
                    assert b and b['width']>=24 and b['height']>=24,(target,b)
                assert page.evaluate('matchMedia("(prefers-reduced-motion: reduce)").matches')
                print(f'PASS design browser {width}x{height}: contrast, label, focus, play, serve and menu targets')
                page.close()
            browser.close()
    finally:server.terminate();server.wait(timeout=10)

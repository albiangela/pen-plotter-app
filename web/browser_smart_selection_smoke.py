"""Exercise brush, marquee, undo, zoom and touch; never open real USB."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" viewBox="0 0 297 210"><g transform="translate(5 6)" fill="none" stroke="black" stroke-width="0.3">'+''.join(f'<polyline points="10,{20+i*20} 270,{20+i*20}"/>' for i in range(5))+'<circle cx="160" cy="150" r="3"/><path d="M170 150 L175 150 M205 150 L210 150"/></g></svg>'


async def main():
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-smart-selection-'))
    errors=[]
    with tempfile.TemporaryDirectory() as state_dir:
        factory=DriverFactory();studio=Studio(state_dir,factory,fake_devices)
        studio.prepare(dict(title='Group selection test',machine=dict(model='A3',distance_scale=1.25,pen_pos_up=30,pen_pos_down=60),passes=[dict(name='Original',color='#000000',svg=SVG)]))
        studio.run_pass(studio.current['id'],pass_index=0);studio.worker.join(3)
        original=studio.artwork(studio.current['id']);before=len(factory.drivers)
        with StudioServer(0,studio) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                async with async_playwright() as playwright:
                    browser=await playwright.chromium.launch(headless=True,**({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
                    page=await browser.new_page(viewport={'width':1440,'height':1000},has_touch=True)
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    await page.route('https://cdn.jsdelivr.net/**',lambda route:route.abort())
                    await page.goto(f'http://127.0.0.1:{server.server_port}/')
                    await page.wait_for_function("document.querySelector('#local-status').textContent.includes('USB device detected')")
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-saved-open').click()
                    await page.locator('#selection-preview [data-line="0"]').wait_for(state='attached')
                    async def point(x,y):
                        return await page.locator('#selection-preview svg').evaluate('(node,p)=>{const q=new DOMPoint(...p).matrixTransform(node.getScreenCTM());return {x:q.x,y:q.y}}',[x,y])
                    async def drag(start,end,screenshot=None):
                        a=await point(*start);b=await point(*end)
                        await page.mouse.move(a['x'],a['y']);await page.mouse.down()
                        await page.mouse.move(b['x'],b['y'])  # One fast event must catch all crossings.
                        if screenshot:await page.screenshot(path=str(artifacts/screenshot))
                        await page.mouse.up()
                    async def chosen():
                        return await page.locator('#selection-preview .selection-mark').evaluate_all('(nodes)=>nodes.flatMap((n,i)=>n.classList.contains("is-selected")?[i]:[])')
                    await page.locator('#selection-tool').select_option('box')
                    await drag((100,30),(105,100),'box-select.png')
                    assert await chosen()==[1,2,3]
                    await page.locator('#selection-undo').click();assert await chosen()==[]
                    await drag((105,100),(100,30))
                    assert await chosen()==[1,2,3]
                    await page.locator('#selection-undo').click()
                    await page.locator('#selection-tool').select_option('brush')
                    await page.locator('#selection-brush-size').fill('4')
                    await drag((100,25),(100,108),'brush-select.png')
                    assert await chosen()==[0,1,2,3,4]
                    await page.locator('#selection-action').select_option('remove')
                    await drag((100,45),(100,47))
                    assert await chosen()==[0,2,3,4]
                    await page.locator('#selection-undo').click();assert await chosen()==[0,1,2,3,4]
                    await page.locator('#selection-undo').click();assert await chosen()==[]
                    await page.locator('#selection-action').select_option('add')
                    a=await point(100,26);b=await point(100,80)
                    await page.mouse.move(a['x'],a['y']);await page.mouse.down();await page.mouse.move(b['x'],b['y'])
                    assert len(await chosen())>=3
                    await page.keyboard.press('Escape');await page.mouse.up()
                    assert await chosen()==[] and await page.locator('#selection-dialog').is_visible()
                    # Sampling an imported multi-subpath path must not invent a connecting stroke.
                    await drag((195,155),(195,157));assert await chosen()==[]
                    await page.locator('#selection-tool').select_option('box')
                    await drag((190,153),(200,159));assert await chosen()==[]
                    await drag((160,151),(170,161));assert await chosen()==[5]
                    await page.locator('#selection-undo').click()
                    await page.locator('#selection-zoom').select_option('4')
                    await page.locator('#selection-tool').select_option('pan')
                    rect=await page.locator('#selection-viewport').bounding_box()
                    await page.mouse.move(rect['x']+300,rect['y']+200);await page.mouse.down()
                    await page.mouse.move(rect['x']+100,rect['y']+100);await page.mouse.up()
                    assert await page.locator('#selection-viewport').evaluate('n=>n.scrollLeft>100')
                    assert await chosen()==[] and await page.locator('#selection-undo').is_disabled()
                    # Position the target in view, then brush in a zoomed and scrolled viewport.
                    p=await point(100,66)
                    await page.locator('#selection-viewport').evaluate('(n,p)=>{const r=n.getBoundingClientRect();n.scrollBy(p.x-r.x-r.width/2,p.y-r.y-r.height/2)}',p)
                    await page.locator('#selection-tool').select_option('brush')
                    await drag((100,66),(104,66));assert await chosen()==[2]
                    async with page.expect_download() as downloaded:await page.locator('#selection-download').click()
                    file=artifacts/'group-selected.svg';await (await downloaded.value).save_as(str(file))
                    root=ET.fromstring(file.read_text());ns={'s':'http://www.w3.org/2000/svg'}
                    assert root.attrib==dict(width='297mm',height='210mm',viewBox='0 0 297 210')
                    assert root.find('s:g',ns).get('transform')=='translate(5 6)'
                    assert [n.get('points') for n in root.findall('.//s:polyline',ns)]==['10,60 270,60']
                    assert not root.findall('.//s:circle',ns) and not root.findall('.//s:path',ns)
                    await page.locator('#selection-use').click()
                    assert await page.locator('#local-send').is_enabled()
                    assert await page.locator('#local-distance-scale').input_value()=='125'
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-tool').select_option('pan')
                    rect=await page.locator('#selection-viewport').bounding_box()
                    await page.mouse.move(rect['x']+200,rect['y']+100);await page.mouse.down()
                    await page.mouse.move(rect['x']+190,rect['y']+100);await page.mouse.up()
                    await page.locator('#selection-close').click()
                    assert await page.locator('#local-send').is_enabled()  # Pan cannot invalidate a prepared selection.
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-none').click()
                    await page.locator('#selection-zoom').select_option('1')
                    await page.locator('#selection-tool').select_option('brush')
                    await page.set_viewport_size({'width':390,'height':844})
                    await page.locator('#selection-viewport').scroll_into_view_if_needed()
                    assert await page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                    assert await page.locator('#selection-dialog').evaluate('n=>n.scrollWidth<=n.clientWidth')
                    # Native touch pointer capture must draw instead of scrolling the dialog.
                    cdp=await page.context.new_cdp_session(page)
                    a=await point(100,26);b=await point(100,66)
                    scroll=await page.locator('#selection-dialog').evaluate('n=>n.scrollTop')
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[a]})
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[b]})
                    await cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
                    assert await chosen()==[0,1,2]
                    assert await page.locator('#selection-dialog').evaluate('n=>n.scrollTop')==scroll
                    await page.screenshot(path=str(artifacts/'smart-selection-mobile.png'))
                    assert len(factory.drivers)==before and studio.artwork(studio.current['id'])==original
                    assert not errors,errors
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:studio.worker.join(3)
                server.shutdown();thread.join(3)
    print(f'Smart selection browser checks passed. Artifacts: {artifacts}')


if __name__=='__main__':asyncio.run(main())

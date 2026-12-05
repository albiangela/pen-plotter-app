"""Saved multi-ink drawings load in full and fit the preview. Fake USB only."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright
from axidraw_job import Machine, estimate
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices

BACKGROUND='<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297" stroke="black" fill="none" stroke-width="0.3" transform="translate(4 5)"><polyline points="10,20 80,50 160,20"/><polyline points="10,80 80,110 160,80"/></svg>'
SUBJECT='<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297" stroke="red" fill="none" stroke-width="0.3" transform="translate(10 20)"><polyline points="10,150 80,180 160,150"/><polyline points="10,220 80,250 160,220"/></svg>'


async def main():
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-saved-drawing-'));errors=[]
    with tempfile.TemporaryDirectory() as state_dir:
        factory=DriverFactory();studio=Studio(state_dir,factory,fake_devices)
        studio.prepare(dict(title='Two-ink portrait',machine=dict(model='A3',distance_scale=1.25),passes=[
            dict(name='Background',color='#000000',svg=BACKGROUND),dict(name='Subject',color='#ff0000',svg=SUBJECT)]))
        for index in range(2):studio.run_pass(studio.current['id'],pass_index=index);studio.worker.join(3)
        original=studio.artwork(studio.current['id']);before=len(factory.drivers)
        with StudioServer(0,studio) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                async with async_playwright() as playwright:
                    browser=await playwright.chromium.launch(headless=True,**({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
                    page=await browser.new_page(viewport={'width':1440,'height':1000})
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    await page.route('https://cdn.jsdelivr.net/**',lambda route:route.abort())
                    await page.goto(f'http://127.0.0.1:{server.server_port}/')
                    await page.wait_for_function("document.querySelector('#local-status').textContent.includes('USB device detected')")
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-saved-open').click()
                    await page.wait_for_function("document.querySelectorAll('#selection-preview .selection-mark').length===4")
                    assert await page.locator('#selection-pass').input_value()=='all'
                    assert 'All 2 pen passes' in await page.locator('#selection-source-name').text_content()
                    async def fits():
                        assert await page.evaluate('''()=>{
                          const area=document.querySelector('#selection-viewport'),image=document.querySelector('#selection-preview svg').getBoundingClientRect(),s=getComputedStyle(area);
                          return image.width<=area.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)+1 && image.height<=area.clientHeight-parseFloat(s.paddingTop)-parseFloat(s.paddingBottom)+1;
                        }''')
                    await fits()
                    await page.screenshot(path=str(artifacts/'all-passes-fit.png'))
                    for index in (0,2):
                        point=await page.locator(f'#selection-preview [data-line="{index}"]').evaluate('(node)=>{const p=node.getPointAtLength(node.getTotalLength()/2),q=p.matrixTransform(node.getScreenCTM());return {x:q.x,y:q.y}}')
                        await page.mouse.click(point['x'],point['y'])
                    assert await page.locator('#selection-preview .is-selected').count()==2
                    async with page.expect_download() as downloaded:await page.locator('#selection-download').click()
                    file=artifacts/'selected-across-inks.svg';await (await downloaded.value).save_as(str(file))
                    selected=file.read_text();root=ET.fromstring(selected);ns={'s':'http://www.w3.org/2000/svg'}
                    assert root.attrib==dict(width='210mm',height='297mm',viewBox='0 0 210 297')
                    assert [g.get('transform') for g in root.findall('s:g',ns)]==['translate(4 5)','translate(10 20)']
                    assert [line.get('points') for line in root.findall('.//s:polyline',ns)]==['10,20 80,50 160,20','10,150 80,180 160,150']
                    with patch('serial.Serial',side_effect=AssertionError('Hardware access forbidden')):
                        result=estimate(selected,Machine(model='A3',distance_scale=1.25))
                    assert result['simulation'] and result['draw_m']>0
                    await page.locator('#selection-pass').select_option('1')
                    assert await page.locator('#selection-preview .selection-mark').count()==2
                    assert 'Subject' in await page.locator('#selection-source-name').text_content()
                    await page.locator('#selection-load-job').click()
                    await page.locator('#selection-saved-open').click()
                    await page.wait_for_function("document.querySelector('#selection-pass').value==='all'")
                    assert await page.locator('#selection-preview .selection-mark').count()==4
                    await fits()
                    await page.evaluate('''async ([a,b])=>{
                      const {combineDrawings}=await import('./line-selector.js');
                      let rejected=false;try{combineDrawings([a,b.replace('210mm','200mm')]);}catch{rejected=true;}
                      if(!rejected)throw Error('Mismatched pages accepted');
                    }''',[BACKGROUND,SUBJECT])
                    await page.set_viewport_size({'width':390,'height':844})
                    await page.locator('#selection-viewport').scroll_into_view_if_needed()
                    await fits()
                    assert await page.locator('#selection-dialog').evaluate('n=>n.scrollWidth<=n.clientWidth')
                    await page.screenshot(path=str(artifacts/'all-passes-mobile.png'))
                    assert len(factory.drivers)==before and studio.artwork(studio.current['id'])==original
                    assert not errors,errors
                    await browser.close()
            finally:
                server.shutdown();thread.join(3)
    print(f'Saved drawing browser checks passed. Artifacts: {artifacts}')


if __name__=='__main__':asyncio.run(main())

"""Preview and plot offset selections using fake USB and official preview only."""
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

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="150mm" viewBox="0 0 400 300"><g transform="translate(20 30)" fill="none" stroke="black" stroke-width="0.6"><polyline points="40,40 120,40 140,80"/><polyline points="40,140 120,140 140,180"/></g></svg>'


async def main():
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-offset-browser-'));errors=[]
    with tempfile.TemporaryDirectory() as state_dir:
        factory=DriverFactory();studio=Studio(state_dir,factory,fake_devices)
        studio.prepare(dict(title='Offset test',machine=dict(model='A3',distance_scale=1.25,pen_pos_up=30,pen_pos_down=80),passes=[dict(name='Original',color='#000000',svg=SVG)]))
        studio.run_pass(studio.current['id'],pass_index=0);studio.worker.join(3)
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
                    await page.locator('#selection-preview [data-line="0"]').wait_for(state='attached')
                    p=await page.locator('#selection-preview [data-line="0"]').evaluate('n=>{const p=n.getPointAtLength(10).matrixTransform(n.getScreenCTM());return {x:p.x,y:p.y}}')
                    await page.mouse.click(p['x'],p['y'])
                    async def download(name):
                        async with page.expect_download() as downloaded:await page.locator('#selection-download').click()
                        file=artifacts/name;await (await downloaded.value).save_as(str(file));return file.read_text()
                    baseline=await download('no-offset.svg')
                    await page.locator('#selection-offset-x').fill('3')
                    await page.locator('#selection-offset-y').fill('-2')
                    async def delta():
                        return await page.evaluate('''()=>{
                          const a=document.querySelector('#selection-preview .selection-mark'),b=document.querySelector('#selection-preview .selection-shifted-mark');
                          const p=a.getPointAtLength(0).matrixTransform(a.getScreenCTM()),q=b.getPointAtLength(0).matrixTransform(b.getScreenCTM());
                          const scale=document.querySelector('#selection-preview').getBoundingClientRect().width/200;
                          return [(q.x-p.x)/scale,(q.y-p.y)/scale];
                        }''')
                    dx,dy=await delta();assert abs(dx-3)<1e-4 and abs(dy+2)<1e-4,(dx,dy)
                    assert await page.locator('#selection-preview').get_attribute('data-offset')=='true'
                    await page.screenshot(path=str(artifacts/'offset-preview.png'))
                    await page.locator('#selection-zoom').select_option('4')
                    dx,dy=await delta();assert abs(dx-3)<1e-4 and abs(dy+2)<1e-4
                    shifted=await download('shifted-lines.svg');root=ET.fromstring(shifted);ns={'s':'http://www.w3.org/2000/svg'}
                    assert root.attrib==dict(width='200mm',height='150mm',viewBox='0 0 400 300')
                    assert root.find('s:g',ns).get('transform')=='translate(6 -4)'
                    assert root.find('s:g/s:g',ns).get('transform')=='translate(20 30)'
                    assert [n.get('points') for n in root.findall('.//s:polyline',ns)]==['40,40 120,40 140,80']
                    assert 'selection-' not in shifted  # No ghost or brush overlays in the plotted file.
                    with patch('serial.Serial',side_effect=AssertionError('Hardware access forbidden')):
                        base=estimate(baseline,Machine(model='A3',distance_scale=1.25))
                        moved=estimate(shifted,Machine(model='A3',distance_scale=1.25))
                    assert base['draw_m']==moved['draw_m'] and moved['draw_m']>0
                    for value in ('-50','51',''):
                        await page.locator('#selection-offset-x').fill(value)
                        assert await page.locator('#selection-download').is_disabled()
                        assert await page.locator('#selection-use').is_disabled()
                    await page.locator('#selection-offset-reset').click()
                    assert await page.locator('#selection-preview').get_attribute('data-offset')=='false'
                    assert await download('reset-offset.svg')==baseline
                    await page.locator('#selection-offset-x').fill('3');await page.locator('#selection-offset-y').fill('-2')
                    await page.locator('#selection-use').click()
                    assert 'X +3 mm · Y -2 mm' in await page.locator('#local-selection-note').text_content()
                    assert await page.locator('#local-distance-scale').input_value()=='125'
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-offset-x').fill('4.2')
                    await page.locator('#selection-close').click()
                    assert await page.locator('#local-send').is_disabled()  # Editing invalidates the previously prepared copy.
                    await page.locator('#selection-open').click()
                    frozen=await download('final-offset.svg')
                    await page.locator('#selection-use').click()
                    assert studio.artwork(studio.current['id'])==original and len(factory.drivers)==before
                    await page.locator('#local-estimate').click()
                    await page.wait_for_function("document.querySelector('#local-estimation').textContent.includes('Last estimate')")
                    assert factory.drivers[-1].svg==frozen and factory.drivers[-1].options.preview
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert studio.current['passes'][0]['svg']==frozen
                    assert studio.current['machine']['distance_scale']==1.25
                    # The editor cannot mutate a queued pass.
                    await page.locator('#selection-open').click();await page.locator('#selection-offset-reset').click()
                    assert studio.current['passes'][0]['svg']==frozen
                    await page.locator('#selection-close').click();await page.locator('#local-start').click()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent==='All pen passes completed.'")
                    assert factory.drivers[-1].svg==frozen and factory.drivers[-1].params.native_res_factor==1270
                    # A different viewBox aspect ratio introduces letterboxing; mm offsets must still match.
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-file').set_input_files({'name':'letterboxed.svg','mimeType':'image/svg+xml','buffer':SVG.replace('0 0 400 300','0 0 400 400').encode()})
                    await page.wait_for_function("document.querySelector('#selection-source-name').textContent.includes('letterboxed.svg')")
                    await page.locator('#selection-zoom').select_option('1')
                    await page.locator('#selection-all').click()
                    await page.locator('#selection-offset-x').fill('3');await page.locator('#selection-offset-y').fill('-2')
                    dx,dy=await delta();assert abs(dx-3)<1e-4 and abs(dy+2)<1e-4
                    await page.set_viewport_size({'width':390,'height':844})
                    await page.locator('#selection-offset-x').scroll_into_view_if_needed()
                    assert await page.locator('#selection-dialog').evaluate('n=>n.scrollWidth<=n.clientWidth')
                    await page.screenshot(path=str(artifacts/'offset-mobile.png'))
                    assert not errors,errors
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:studio.worker.join(3)
                server.shutdown();thread.join(3)
    print(f'Offset selection browser checks passed. Artifacts: {artifacts}')


if __name__=='__main__':asyncio.run(main())

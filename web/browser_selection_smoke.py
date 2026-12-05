"""Select a second layer in a real browser; all plotting uses fake USB."""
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
from axidraw_job import Machine, estimate, validate_svg
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" viewBox="0 0 297 210"><g transform="translate(5 6)" fill="none" stroke="black" stroke-width="0.3">'+''.join(f'<polyline points="10,{20+i*25} 70,{15+i*25} 130,{30+i*25} 200,{20+i*25} 260,{28+i*25}"/>' for i in range(6))+'<circle cx="140" cy="180" r="1" fill="black" stroke="none"/></g></svg>'


async def main():
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-selection-browser-'))
    errors=[]
    with tempfile.TemporaryDirectory() as state_dir:
        factory=DriverFactory()
        studio=Studio(state_dir,factory,fake_devices)
        data=dict(title='First layer',machine=dict(model='A3',distance_scale=1.25,pen_pos_up=30,pen_pos_down=60),passes=[dict(name='Original ink',color='#000000',svg=SVG)])
        studio.prepare(data)
        studio.run_pass(studio.current['id'],pass_index=0)
        studio.worker.join(3)
        original=studio.artwork(studio.current['id'])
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
                    before=len(factory.drivers)
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-saved-open').click()
                    await page.locator('#selection-preview [data-line="0"]').wait_for()
                    assert await page.locator('#selection-download').is_disabled()
                    assert await page.locator('#selection-use').is_disabled()
                    # Click actual screen positions on transformed SVG paths, not DOM-dispatched clicks.
                    async def click_line(index,shift=False):
                        position=await page.locator(f'#selection-preview [data-line="{index}"]').evaluate('(node)=>{const p=node.getPointAtLength(node.getTotalLength()/2);const point=new DOMPoint(p.x,p.y).matrixTransform(node.getScreenCTM());return {x:point.x,y:point.y};}')
                        if shift:await page.keyboard.down('Shift')
                        await page.mouse.click(position['x'],position['y'])
                        if shift:await page.keyboard.up('Shift')
                    await click_line(1)
                    await click_line(3)
                    assert '2 of 7' in await page.locator('#selection-summary').text_content()
                    await click_line(3)
                    assert '1 of 7' in await page.locator('#selection-summary').text_content()
                    await click_line(3,True)
                    await page.locator('#selection-color').fill('#0066cc')
                    await page.screenshot(path=str(artifacts/'selected-lines.png'))
                    assert len(factory.drivers)==before
                    assert studio.artwork(studio.current['id'])==original
                    async with page.expect_download() as downloaded:
                        await page.locator('#selection-download').click()
                    svg_path=artifacts/'selected-lines.svg'
                    await (await downloaded.value).save_as(str(svg_path))
                    svg=svg_path.read_text();root=ET.fromstring(svg)
                    ns={'s':'http://www.w3.org/2000/svg'}
                    assert root.attrib==dict(width='297mm',height='210mm',viewBox='0 0 297 210')
                    assert root.find('s:g',ns).get('transform')=='translate(5 6)'
                    selected=root.findall('.//s:polyline',ns)
                    assert len(selected)==2
                    original_lines=ET.fromstring(SVG).findall('.//s:polyline',ns)
                    assert [line.get('points') for line in selected]==[original_lines[i].get('points') for i in (1,3)]
                    assert all(line.get('stroke')=='#0066cc' for line in selected)
                    assert not root.findall('.//s:circle',ns)
                    validate_svg(svg,Machine(model='A3',distance_scale=1.25))
                    with patch('serial.Serial',side_effect=AssertionError('Hardware access forbidden')):
                        result=estimate(svg,Machine(model='A3',distance_scale=1.25))
                    assert result['simulation'] and result['draw_m']>0
                    # Unsupported SVG content must never become live page content.
                    await page.evaluate('''async svg=>{
                      const {parseDrawing,selectedSvg}=await import('./line-selector.js');
                      for (const bad of [svg.replace('<g ', '<g onload="alert(1)" '),svg.replace('</svg>','<script>alert(1)</script></svg>'),svg.replace('<g ','<g style="display:none" '),svg.replace('stroke="black"','stroke="url(https://attacker.test/x)"')]) {
                        let rejected=false;try{parseDrawing(bad);}catch{rejected=true;}if(!rejected)throw Error('Unsafe SVG accepted');
                      }
                      const drawing=parseDrawing(svg), dot=selectedSvg(drawing,new Set([6]),'#ff0000');
                      const root=new DOMParser().parseFromString(dot,'image/svg+xml');
                      if(root.querySelectorAll('circle').length!==1 || root.querySelector('circle').getAttribute('fill')!=='#ff0000' || root.querySelector('polyline'))throw Error('Dot selection failed');
                    }''',SVG)
                    await page.locator('#selection-use').click()
                    assert await page.locator('#local-source').input_value()=='selection'
                    assert await page.locator('#local-distance-scale').input_value()=='125'
                    assert await page.locator('#local-distance-scale').is_disabled()
                    assert await page.locator('#machine-model').input_value()=='A3'
                    assert await page.locator('#local-pen-up').input_value()=='30'
                    assert await page.locator('#local-pen-down').input_value()=='60'
                    await page.locator('#local-estimate').click()
                    await page.wait_for_function("document.querySelector('#local-estimation').textContent.includes('Last estimate')")
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert studio.current['passes'][0]['svg']==svg
                    assert studio.current['machine']['distance_scale']==1.25
                    assert studio.current['machine']['model']=='A3'
                    await page.locator('#local-start').click()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent==='All pen passes completed.'")
                    assert factory.drivers[-1].svg==svg
                    assert factory.drivers[-1].params.native_res_factor==1270
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-none').click()
                    assert await page.locator('#selection-use').is_disabled()
                    await page.locator('#selection-close').click()
                    assert await page.locator('#local-send').is_disabled()  # Editing invalidates the previously chosen draft.
                    await page.locator('#selection-open').click()
                    await page.locator('#selection-dialog summary').click()
                    await page.locator('#selection-first').fill('2');await page.locator('#selection-last').fill('4')
                    await page.locator('#selection-range').click()
                    assert '3 of 7' in await page.locator('#selection-summary').text_content()
                    await page.locator('#selection-zoom').select_option('4')
                    assert await page.locator('#selection-viewport').evaluate('node=>node.scrollWidth>node.clientWidth')
                    await page.locator('#selection-zoom').select_option('1')
                    await page.set_viewport_size({'width':390,'height':844})
                    assert await page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                    assert await page.locator('#selection-dialog').evaluate('node=>node.scrollWidth<=node.clientWidth')
                    await page.screenshot(path=str(artifacts/'selected-lines-mobile.png'))
                    assert not errors,errors
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:studio.worker.join(3)
                server.shutdown();thread.join(3)
    print(f'Selection browser checks passed. Artifacts: {artifacts}')


if __name__=='__main__':asyncio.run(main())

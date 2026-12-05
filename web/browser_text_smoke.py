"""Text and guide-label browser checks. All plot operations use simulated USB."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright
from axidraw_job import Machine, estimate, validate_svg
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices


async def main():
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-text-browser-'))
    errors=[]
    with tempfile.TemporaryDirectory() as state_dir:
        factory=DriverFactory()
        studio=Studio(state_dir,factory,fake_devices)
        studio.calibrate(dict(machine=dict(model='A3',distance_scale=1.25)))
        with StudioServer(0,studio) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                async with async_playwright() as playwright:
                    browser=await playwright.chromium.launch(headless=True,**({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
                    page=await browser.new_page(viewport={'width':1440,'height':1000})
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    # Writing must work even when the photo runtime cannot download.
                    await page.route('https://cdn.jsdelivr.net/**',lambda route:route.abort())
                    base=f'http://127.0.0.1:{server.server_port}/'
                    await page.goto(base)
                    await page.wait_for_function("document.querySelector('#local-distance-scale').value === '125'")
                    await page.locator('#text-open').click()
                    assert await page.locator('#text-download').is_disabled()
                    await page.locator('#text-content').fill('Héllo, world!\nAxiDraw writes text.')
                    await page.locator('#text-height').fill('7')
                    simple=await page.locator('#text-preview').inner_html()
                    assert '<polyline' in simple and '<text' not in simple
                    await page.locator('#text-font').select_option('cursive')
                    await page.locator('#text-model').select_option('A3')
                    await page.locator('#text-paper').select_option('A3')
                    await page.locator('#text-align').select_option('center')
                    assert await page.locator('#text-preview').inner_html()!=simple
                    await page.screenshot(path=str(artifacts/'text-desktop.png'))
                    await page.locator('#text-preview-mode').select_option('detail')
                    assert '0 0 297 420' != await page.locator('#text-preview svg').get_attribute('viewBox')
                    await page.screenshot(path=str(artifacts/'text-detail.png'))
                    await page.locator('#text-content').fill('Unsupported 🦈')
                    assert await page.locator('#text-download').is_disabled()
                    assert await page.locator('#text-send').is_disabled()
                    assert 'U+1F988' in await page.locator('#text-summary').text_content()
                    await page.locator('#text-content').fill('Héllo, world!\nAxiDraw writes text.')
                    async with page.expect_download() as downloaded:
                        await page.locator('#text-download').click()
                    file=artifacts/'text-cursive.svg'
                    await (await downloaded.value).save_as(str(file))
                    svg=file.read_text()
                    validate_svg(svg,Machine(model='A3'))
                    assert '<text' not in svg and '<image' not in svg
                    assert 'width="297mm" height="420mm"' in svg
                    # Official driver preview is optional and cannot open hardware here.
                    try:
                        import pyaxidraw
                    except ImportError:
                        pass
                    else:
                        with patch('serial.Serial',side_effect=AssertionError('Hardware access forbidden')):
                            native=estimate(svg,Machine(model='A3',distance_scale=1.25))
                        assert native['simulation'] and native['draw_m']>0
                    assert factory.drivers==[]
                    await page.locator('#text-send').click()
                    assert await page.locator('#local-source').input_value()=='text'
                    assert await page.locator('#machine-model').input_value()=='A3'
                    assert await page.locator('#local-distance-scale').input_value()=='125'
                    assert await page.locator('[data-photo-export]').first.is_hidden()
                    assert await page.locator('details[data-photo-export]').last.is_hidden()
                    await page.locator('.workflow [data-stage="source"]').click()
                    assert await page.locator('details[data-photo-export]').last.is_visible()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.locator('#local-estimate').click()
                    await page.wait_for_function("document.querySelector('#local-estimation').textContent.includes('Last estimate')")
                    assert factory.drivers[-1].options.preview
                    before=len(factory.drivers)
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert len(factory.drivers)==before
                    assert studio.current['passes'][0]['svg']==svg
                    assert studio.current['machine']['distance_scale']==1.25
                    await page.locator('#local-start').click()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent === 'All pen passes completed.'")
                    assert factory.drivers[-1].svg==svg
                    assert factory.drivers[-1].params.native_res_factor==1270.
                    await page.locator('#local-clear').click()
                    await page.locator('#local-job').wait_for(state='hidden')
                    await page.locator('#text-open').click()
                    await page.locator('#text-height').fill('8')
                    await page.locator('#text-close').click()
                    assert await page.locator('#local-send').is_disabled()  # No stale text after editing.
                    await page.locator('#placement-open').click()
                    await page.locator('#placement-label-height').fill('8')
                    assert '8 mm labels' in await page.locator('#placement-summary').text_content()
                    async with page.expect_download() as downloaded:
                        await page.locator('#placement-download').click()
                    guide=artifacts/'guide-8mm-labels.svg'
                    await (await downloaded.value).save_as(str(guide))
                    validate_svg(guide.read_text(),Machine(model='A3'))
                    await page.screenshot(path=str(artifacts/'guide-large-labels.png'))
                    await page.locator('#placement-labels').uncheck()
                    assert await page.locator('#placement-label-height').is_disabled()
                    assert await page.locator('#placement-preview polyline[points="10,20 110,20"]').count()==1
                    await page.locator('#placement-close').click()
                    await page.set_viewport_size({'width':390,'height':844})
                    await page.locator('#text-open').click()
                    assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    assert await page.locator('#text-dialog').evaluate('(dialog)=>dialog.scrollWidth <= dialog.clientWidth')
                    await page.screenshot(path=str(artifacts/'text-mobile.png'),full_page=True)
                    await page.locator('#text-close').click()
                    await page.locator('#placement-open').click()
                    assert await page.locator('#placement-dialog').evaluate('(dialog)=>dialog.scrollWidth <= dialog.clientWidth')
                    await page.locator('#placement-close').click()
                    await page.goto(base+'font-notices.html')
                    assert 'James Hurt' in await page.locator('pre').text_content()
                    assert 'A. V. Hershey' in await page.locator('pre').text_content()
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:
                    studio.worker.join(3)
                server.shutdown();thread.join()
    print(json.dumps(dict(page_errors=errors,both_fonts=True,writing_without_photo_runtime=True,
                         svg_and_simulated_plot=True,guide_label_sizes=True,artifacts=str(artifacts))))
    assert not errors


asyncio.run(main())

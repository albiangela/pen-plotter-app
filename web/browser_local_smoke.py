"""Exercise the full browser-to-local-server flow with simulated USB only."""
import asyncio
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw
from playwright.async_api import async_playwright
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices


async def main():
    artifacts = Path(tempfile.mkdtemp(prefix='photo-ink-local-browser-'))
    errors = []
    with tempfile.TemporaryDirectory() as state_dir:
        factory = DriverFactory()
        studio = Studio(state_dir, factory, fake_devices)
        with StudioServer(0, studio) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                async with async_playwright() as playwright:
                    browser = await playwright.chromium.launch(headless=True, **({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
                    page = await browser.new_page(viewport={'width':1440,'height':1000})
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    await page.goto(f'http://127.0.0.1:{server.server_port}/')
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.wait_for_function("document.querySelector('#local-status').textContent.includes('USB device detected')")
                    # Pen controls are visible without expanding a details section.
                    assert await page.locator('#local-raise').is_visible()
                    assert await page.locator('#local-lower').is_visible()
                    await page.locator('#local-pen-up').fill('65')
                    await page.locator('#local-pen-down').fill('25')
                    await page.locator('#local-raise').click()
                    await page.wait_for_function("!document.querySelector('#local-raise').disabled")
                    assert factory.drivers[-1].options.manual_cmd == 'raise_pen'
                    assert factory.drivers[-1].options.pen_pos_up == 65
                    await page.locator('#local-lower').click()
                    await page.wait_for_function("!document.querySelector('#local-lower').disabled")
                    assert factory.drivers[-1].options.manual_cmd == 'lower_pen'
                    assert factory.drivers[-1].options.pen_pos_down == 25
                    assert studio.current is None
                    assert all(d.options.mode == 'manual' for d in factory.drivers)
                    before_swap = len(factory.drivers)
                    await page.locator('#local-swap-pen').click()
                    assert await page.locator('#local-pen-up').input_value() == '25'
                    assert await page.locator('#local-pen-down').input_value() == '65'
                    assert len(factory.drivers) == before_swap  # Swapping is configuration only.
                    await page.reload()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.wait_for_function("document.querySelector('#local-pen-up').value === '25'")
                    assert await page.locator('#local-pen-down').input_value() == '65'
                    assert len(factory.drivers) == before_swap  # Reloading never moves hardware.
                    await page.locator('#local-raise').click()
                    await page.wait_for_function("!document.querySelector('#local-raise').disabled")
                    assert factory.drivers[-1].options.manual_cmd == 'raise_pen'
                    assert factory.drivers[-1].options.pen_pos_up == 25
                    assert factory.drivers[-1].options.pen_pos_down == 65
                    await page.screenshot(path=str(artifacts/'pen-controls.png'))
                    before_calibration = len(factory.drivers)
                    await page.locator('#local-distance-scale').fill('125')
                    assert await page.locator('#local-send').is_disabled()
                    await page.locator('#local-save-scale').click()
                    await page.wait_for_function("document.querySelector('#local-scale-note').textContent.includes('Saved distance calibration: 125%')")
                    assert len(factory.drivers) == before_calibration  # Saving cannot move hardware.
                    assert studio.state()['distance_scales'] == {'fake-usb': 1.25}
                    await page.reload()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.wait_for_function("document.querySelector('#local-distance-scale').value === '125'")
                    assert len(factory.drivers) == before_calibration
                    before_estimate = len(factory.drivers)
                    await page.locator('#local-source').select_option('test')
                    await page.locator('#local-estimate').click()
                    await page.wait_for_function("document.querySelector('#local-estimation').textContent.includes('Last estimate')")
                    assert all(d.options.preview for d in factory.drivers[before_estimate:])
                    before = len(factory.drivers)
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert len(factory.drivers) == before
                    await page.locator('#local-start').click()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent === 'All pen passes completed.'")
                    assert factory.drivers[-1].options.pen_pos_up == 25
                    assert factory.drivers[-1].options.pen_pos_down == 65
                    assert studio.current['machine']['distance_scale'] == 1.25
                    assert factory.drivers[-1].params.native_res_factor == 1270.
                    await page.locator('#local-clear').click()
                    await page.locator('#local-job').wait_for(state='hidden')
                    image=Image.new('RGB',(180,120),'white')
                    draw=ImageDraw.Draw(image)
                    draw.rectangle((10,10,75,110),fill=(20,40,60))
                    draw.rectangle((90,10,165,110),fill=(160,170,180))
                    data=io.BytesIO();image.save(data,format='PNG')
                    await page.locator('#photo-input').set_input_files({'name':'test.png','mimeType':'image/png','buffer':data.getvalue()})
                    await page.locator('#color-mode').select_option('bands')
                    await page.locator('#layer-count').select_option('2')
                    await page.wait_for_function("document.querySelector('#canvas-badge').textContent === 'Your drawing'",timeout=180000)
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.locator('#local-source').select_option('drawing')
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert len(studio.current['passes']) == 2
                    factory.release.clear()
                    await page.locator('#local-start').click()
                    await page.locator('#local-pause').wait_for(state='visible')
                    assert await page.locator('#local-distance-scale').is_disabled()
                    assert await page.locator('#local-save-scale').is_disabled()
                    await page.locator('#local-pause').click()
                    await page.locator('#local-resume').wait_for(state='visible')
                    saved_job = studio.current['passes'][0]['job_id']
                    await page.reload()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.locator('#local-resume').wait_for(state='visible')
                    assert studio.current['passes'][0]['job_id'] == saved_job
                    factory.release.set()
                    await page.locator('#local-home').click()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent.startsWith('Returned home')")
                    await page.locator('#local-resume').click()
                    await page.wait_for_function("document.querySelector('#local-start').textContent === 'Pen loaded — start pass 2' && !document.querySelector('#local-start').hidden")
                    before = len(factory.drivers)
                    assert factory.drivers[-1].params.native_res_factor == 1270.
                    await asyncio.sleep(.2)
                    assert len(factory.drivers) == before
                    await page.screenshot(path=str(artifacts/'pen-change.png'))
                    await page.locator('#local-start').click()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent === 'All pen passes completed.'")
                    await page.locator('#local-clear').click()
                    await page.locator('#local-job').wait_for(state='hidden')
                    await page.locator('#placement-open').click()
                    await page.locator('#placement-model').select_option('A3')
                    await page.locator('#placement-labels').uncheck()
                    outlines = await page.locator('#placement-formats input:checked').count()
                    assert await page.locator('#placement-preview polyline').count() == outlines+4
                    assert await page.locator('#placement-preview polyline[points="10,20 110,20"]').count() == 1
                    await page.locator('#placement-ruler').uncheck()
                    assert await page.locator('#placement-ruler-length').is_disabled()
                    assert await page.locator('#placement-preview polyline').count() == outlines+1
                    await page.locator('#placement-ruler').check()
                    await page.locator('#placement-ruler-length').select_option('10')
                    assert await page.locator('#placement-preview polyline[points="10,20 20,20"]').count() == 1
                    assert await page.locator('#placement-preview polyline').count() == outlines+4
                    async with page.expect_download() as downloaded:
                        await page.locator('#placement-download').click()
                    guide_path = artifacts/'guide-without-labels.svg'
                    await (await downloaded.value).save_as(str(guide_path))
                    guide_svg = guide_path.read_text()
                    assert 'points="10,20 20,20"' in guide_svg
                    assert guide_svg.count('<polyline') == outlines+4
                    await page.locator('#placement-send').click()
                    assert await page.locator('#local-source').input_value() == 'guide'
                    assert await page.locator('#machine-model').input_value() == 'A3'
                    assert await page.locator('#local-distance-scale').input_value() == '125'
                    await page.locator('#local-send').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    assert studio.current['title'] == 'A3 paper placement guide'
                    assert 'width="430mm"' in studio.current['passes'][0]['svg']
                    assert studio.current['passes'][0]['svg'] == guide_svg
                    await page.set_viewport_size({'width':390,'height':844})
                    await page.screenshot(path=str(artifacts/'mobile-controls.png'),full_page=True)
                    assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:
                    studio.worker.join(3)
                server.shutdown()
                thread.join()
    print(json.dumps(dict(page_errors=errors, simulated_driver=True, test_plot=True,
                         two_pen_pause_home_resume=True, refresh_recovery=True, paper_guide=True,
                         artifacts=str(artifacts))))
    assert not errors


asyncio.run(main())

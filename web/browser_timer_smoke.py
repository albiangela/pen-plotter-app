"""Exercise the live timer in Chrome using simulated USB and a controlled clock."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.async_api import async_playwright
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices, plan
from test_plot_timing import Clock


async def main():
    artifacts = Path(tempfile.mkdtemp(prefix='photo-ink-timer-browser-'))
    errors = []
    with tempfile.TemporaryDirectory() as state_dir:
        factory = DriverFactory()
        def driver():
            result = factory()
            result.time_estimate = 120
            return result
        studio = Studio(state_dir, driver, fake_devices)
        clock = Clock()
        studio.timing.clock = clock
        studio.estimate(plan())
        studio.worker.join(3)
        studio.prepare(plan())
        with StudioServer(0, studio) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                async with async_playwright() as playwright:
                    browser = await playwright.chromium.launch(headless=True, **({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
                    page = await browser.new_page(viewport={'width':1440,'height':1000})
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    await page.route('https://cdn.jsdelivr.net/**', lambda route: route.abort())
                    await page.goto(f'http://127.0.0.1:{server.server_port}/')
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await page.locator('#local-start').wait_for(state='visible')
                    async def shown(selector, expected):
                        await page.locator('#local-refresh').click()
                        await page.wait_for_function('([selector, expected])=>document.querySelector(selector).textContent===expected', arg=[selector,expected])
                    await shown('#drawing-elapsed', '00:00')
                    await shown('#drawing-remaining', '~ 04:00')
                    assert await page.locator('#drawing-timer').is_visible()
                    factory.release.clear()
                    await page.locator('#local-start').click()
                    await page.locator('#local-pause').wait_for(state='visible')
                    clock.seconds = 61
                    await shown('#drawing-elapsed', '01:01')
                    await shown('#local-remaining', '~ 02:59')
                    assert 'Pen 1 of 2' in await page.locator('#local-pass-time').text_content()
                    await page.reload()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await shown('#local-elapsed', '01:01')
                    clock.seconds = 72
                    await shown('#drawing-elapsed', '01:12')
                    await page.locator('#local-pause').click()
                    await page.locator('#local-resume').wait_for(state='visible')
                    clock.seconds += 300  # Pausing and a reload must not count this time.
                    await shown('#local-elapsed', '01:12')
                    await page.reload()
                    await page.locator('.workflow [data-stage="plot"]').click()
                    await shown('#local-elapsed', '01:12')
                    assert 'Timer paused' in await page.locator('#local-timer-note').text_content()
                    await page.locator('#local-resume').click()
                    await page.locator('#local-pause').wait_for(state='visible')
                    clock.seconds += 20
                    await shown('#drawing-elapsed', '01:32')
                    factory.release.set()
                    await page.wait_for_function("document.querySelector('#local-start').textContent==='Pen loaded — start pass 2' && !document.querySelector('#local-start').hidden")
                    clock.seconds += 100
                    await shown('#local-elapsed', '01:32')
                    await shown('#local-remaining', '~ 02:00')
                    assert 'pen change' in await page.locator('#local-timer-note').text_content()
                    await page.locator('#local-job').screenshot(path=str(artifacts/'timer-pen-change.png'))
                    factory.release.clear()
                    await page.locator('#local-start').click()
                    await page.locator('#local-pause').wait_for(state='visible')
                    clock.seconds += 125
                    await shown('#drawing-remaining', 'Over estimate')
                    await shown('#drawing-elapsed', '03:37')
                    assert studio.current['status']=='running'
                    await page.locator('.workspace').screenshot(path=str(artifacts/'timer-preview.png'))
                    await page.set_viewport_size({'width':390,'height':844})
                    await page.locator('#drawing-timer').scroll_into_view_if_needed()
                    assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                    await page.screenshot(path=str(artifacts/'timer-mobile.png'))
                    factory.release.set()
                    await page.wait_for_function("document.querySelector('#local-job-status').textContent==='All pen passes completed.'")
                    await shown('#drawing-remaining', '00:00')
                    await shown('#drawing-elapsed', '03:37')
                    await page.locator('#local-clear').click()
                    await page.locator('#drawing-timer').wait_for(state='hidden')
                    assert not errors, errors
                    await browser.close()
            finally:
                factory.release.set()
                if studio.worker:
                    studio.worker.join(3)
                server.shutdown()
                thread.join(3)
    print(f'Timer browser checks passed. Artifacts: {artifacts}')


if __name__ == '__main__':
    asyncio.run(main())

"""Optional real-browser smoke check. See web/README.md for setup."""
import os
import asyncio, io, json, tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.async_api import async_playwright

async def main():
    errors=[]
    artifacts=Path(tempfile.mkdtemp(prefix='photo-ink-browser-'))
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True, **({'executable_path':os.environ['PHOTO_INK_CHROME']} if os.environ.get('PHOTO_INK_CHROME') else {}))
        context=await browser.new_context(viewport={'width':1440,'height':1000},device_scale_factor=1)
        page=await context.new_page()
        page.on('pageerror',lambda error: errors.append(str(error)))
        await page.goto(os.environ.get('PHOTO_INK_TEST_URL','http://127.0.0.1:8765/'))
        await page.locator('#method-grid button').last.wait_for(state='attached')
        await page.screenshot(path=str(artifacts/'desktop-empty.png'))
        assert await page.locator('#source-thumb').is_hidden()
        assert await page.locator('#plan-marks').text_content()=='—'
        # Paper guides must be usable before the Python worker or a source image.
        await page.locator('#placement-open').click()
        assert await page.locator('#placement-formats input[value="A3"]').is_disabled()
        await page.locator('#placement-model').select_option('A3')
        assert await page.locator('#placement-formats input[value="A3"]').is_checked()
        assert await page.locator('#placement-formats input[value="tabloid"]').is_disabled()
        await page.screenshot(path=str(artifacts/'paper-guides.png'))
        async with page.expect_download() as downloaded:
            await page.locator('#placement-download').click()
        await (await downloaded.value).save_as(str(artifacts/'guide-a3.svg'))
        await page.locator('#placement-close').click()
        image=Image.new('RGB',(320,240),'white')
        draw=ImageDraw.Draw(image)
        draw.ellipse((45,25,275,215),fill=(35,70,95))
        draw.ellipse((95,65,225,175),fill=(120,170,155))
        data=io.BytesIO();image.save(data,format='PNG')
        await page.locator('#photo-input').set_input_files({'name':'test-pattern.png','mimeType':'image/png','buffer':data.getvalue()})
        await page.locator('[data-method="terrain3d"]').click()
        await page.locator('[data-preset="Minimal"]').click()
        await page.wait_for_function("document.querySelector('#canvas-badge').textContent === 'Your drawing'",timeout=180000)
        framed_svg = await page.locator('#drawing-image').evaluate('(img)=>fetch(img.src).then(r=>r.text())')
        await page.locator('#show-base').uncheck()
        await page.wait_for_function("document.querySelector('#canvas-badge').textContent === 'Your drawing'",timeout=120000)
        bare_svg = await page.locator('#drawing-image').evaluate('(img)=>fetch(img.src).then(r=>r.text())')
        assert bare_svg.count('<polyline') < framed_svg.count('<polyline')
        await page.screenshot(path=str(artifacts/'terrain-without-base.png'))
        await page.locator('[data-method="voronoi"]').click()
        await page.wait_for_function("document.querySelector('#canvas-badge').textContent === 'Your drawing'",timeout=180000)
        await page.screenshot(path=str(artifacts/'desktop-draw.png'))
        await page.locator('#color-mode').select_option('bands')
        await page.wait_for_function("document.querySelector('#canvas-badge').textContent === 'Your drawing'",timeout=120000)
        await page.locator('.workflow [data-stage="plot"]').click()
        assert await page.locator('#pen-passes li').count()>1
        assert 'completed' in await page.locator('#plan-message').text_content()
        assert await page.locator('#combined-note').is_visible()
        async with page.expect_download() as downloaded:
            await page.locator('#pen-passes button').first.click()
        await (await downloaded.value).save_as(str(artifacts/'first-pen.svg'))
        await page.locator('#machine-model').select_option('A3')
        assert '--model A3' in await page.locator('#estimate-command').text_content()
        await page.screenshot(path=str(artifacts/'desktop-plot.png'))
        async with page.expect_download() as downloaded:
            await page.locator('#download-all').click()
        download=await downloaded.value
        await download.save_as(str(artifacts/'export.zip'))
        await page.set_viewport_size({'width':390,'height':844})
        await page.locator('.workflow [data-stage="generate"]').click()
        await page.screenshot(path=str(artifacts/'mobile.png'),full_page=True)
        assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        await page.locator('#placement-open').click()
        await page.screenshot(path=str(artifacts/'mobile-paper-guides.png'),full_page=True)
        assert await page.locator('#placement-dialog').evaluate('(dialog)=>dialog.scrollWidth <= dialog.clientWidth')
        await page.locator('#placement-close').click()
        await page.goto(os.environ.get('PHOTO_INK_TEST_URL','http://127.0.0.1:8765/')+'plotter-guide.html')
        assert await page.locator('h1').text_content()=='From the studio to an AxiDraw A4/A3'
        assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        print(json.dumps({'page_errors':errors,'desktop_and_mobile':True,'voronoi_and_layer_download':True,'guide':True,'artifacts':str(artifacts)}))
        assert not errors
        await browser.close()

asyncio.run(main())

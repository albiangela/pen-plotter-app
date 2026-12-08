/* Optional real-browser check: start the static server, then run with Playwright installed. */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');

(async () => {
  const artifacts = await fs.mkdtemp(path.join(os.tmpdir(), 'photo-ink-trace-'));
  const browser = await chromium.launch({headless:true,
    ...(process.env.PHOTO_INK_CHROME ? {executablePath:process.env.PHOTO_INK_CHROME} : {})});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    await page.goto(process.env.PHOTO_INK_TEST_URL || 'http://127.0.0.1:8765/');
    await page.locator('[data-method="trace"]').waitFor({state:'attached'});
    const png = await page.evaluate(() => {
      const canvas = document.createElement('canvas');
      canvas.width=320;canvas.height=240;
      const ctx=canvas.getContext('2d');
      // Transparent paper and black ink exercise the image-loading path too.
      ctx.lineWidth=7;ctx.strokeStyle='#000';ctx.lineCap='round';
      ctx.beginPath();ctx.arc(160,85,50,0,Math.PI*2);ctx.stroke();
      ctx.beginPath();ctx.moveTo(40,180);ctx.lineTo(280,180);ctx.stroke();
      return canvas.toDataURL('image/png').split(',')[1];
    });
    await page.locator('#photo-input').setInputFiles({name:'pen-drawing.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
    await page.locator('[data-method="trace"]').click();
    await page.waitForFunction(() => document.querySelector('#canvas-badge').textContent === 'Your drawing', null, {timeout:180000});
    assert.equal(await page.locator('#downsample').isDisabled(), true);
    assert.equal(await page.locator('#option-polarity').inputValue(), 'dark');
    assert.equal(await page.locator('#trace-preserve').isChecked(), true);
    assert.equal(await page.locator('#resolution').inputValue(), 'original');
    assert.equal(await page.locator('#param-smooth').isDisabled(), true);
    assert.equal(await page.locator('#param-smooth').inputValue(), '0');
    assert.equal(await page.locator('#param-despeckle').inputValue(), '0');
    assert.equal(await page.locator('#ink-color').inputValue(), '#000000');
    assert.equal(await page.locator('#option-mode').inputValue(), 'centerline');
    assert.equal(await page.locator('[data-method="trace"]').innerText(), 'Centerline trace');
    const svg = await page.locator('#drawing-image').evaluate(img=>fetch(img.src).then(r=>r.text()));
    const geometry = await page.evaluate(svg => {
      const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
      return [...doc.querySelectorAll('polyline')].map(p=>p.getAttribute('points').trim().split(/\s+/));
    }, svg);
    assert.equal(geometry.length, 2, 'One centerline and one loop, without duplicate outlines');
    assert.equal(geometry.filter(p=>p[0]===p[p.length-1]).length, 1, 'Ring stays closed');
    const straight=geometry.find(p=>p[0]!==p[p.length-1]);
    assert.ok(straight.length>200, 'Original centerline vertices are retained');
    assert.equal(new Set(straight.map(point=>point.split(',')[1])).size, 1);
    await page.screenshot({path:path.join(artifacts,'trace-desktop.png')});
    await page.locator('#trace-preserve').uncheck();
    await page.waitForFunction(() => document.querySelector('#canvas-badge').textContent === 'Your drawing');
    await page.locator('[data-preset="Detailed"]').click();
    await page.waitForFunction(() => document.querySelector('#canvas-badge').textContent === 'Your drawing');
    assert.equal(Number(await page.locator('#param-threshold').inputValue()), .3);
    await page.locator('#option-polarity').selectOption('dark');
    await page.waitForFunction(() => document.querySelector('#canvas-badge').textContent === 'Your drawing');
    await page.locator('#option-mode').selectOption('outline');
    await page.waitForFunction(() => document.querySelector('#canvas-badge').textContent === 'Your drawing');
    const outlineSvg = await page.locator('#drawing-image').evaluate(img=>fetch(img.src).then(r=>r.text()));
    const outlineGeometry = await page.evaluate(svg => {
      const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
      return [...doc.querySelectorAll('polyline')].map(p=>p.getAttribute('points').trim().split(/\s+/));
    }, outlineSvg);
    assert.equal(outlineGeometry.length, 3, 'Ring has inner and outer boundaries; straight ink has one boundary');
    assert.equal(outlineGeometry.filter(p=>p[0]===p[p.length-1]).length, 3, 'Every ink outline closes');
    await fs.writeFile(path.join(artifacts, 'outline-preview.svg'), outlineSvg);
    await page.screenshot({path:path.join(artifacts,'outline-desktop.png')});
    await page.locator('.workflow [data-stage="plot"]').click();
    assert.equal(await page.locator('#pen-passes li').count(), 1);
    const downloadPromise = page.waitForEvent('download');
    await page.locator('#download-all').click();
    const download = await downloadPromise;
    await download.saveAs(path.join(artifacts, 'trace-export.zip'));
    await page.setViewportSize({width:390,height:844});
    await page.locator('.workflow [data-stage="generate"]').click();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth), true);
    await page.screenshot({path:path.join(artifacts,'trace-mobile.png'),fullPage:true});
    await page.locator('[data-method="points"]').click();
    assert.equal(await page.locator('#downsample').isDisabled(), false);
    await page.locator('[data-method="trace"]').click();
    assert.equal(Number(await page.locator('#param-threshold').inputValue()), .3);
    assert.equal(await page.locator('#option-polarity').inputValue(), 'dark');
    assert.equal(await page.locator('#option-mode').inputValue(), 'outline');
    await page.locator('#option-mode').selectOption('centerline');
    await page.waitForFunction(() => document.querySelector('#canvas-badge').textContent === 'Your drawing');
    const restored = await page.locator('#drawing-image').evaluate(img=>fetch(img.src).then(r=>r.text()));
    assert.equal((restored.match(/<polyline /g)||[]).length, 2);
    await page.locator('#auto-update').uncheck();
    await page.locator('.workflow [data-stage="source"]').click();
    await page.locator('#resolution').selectOption('600');
    await page.evaluate(()=>{
      for (const [id,value] of [['brightness','.5'],['contrast','.5']]) {
        const input=document.getElementById(id);input.value=value;
        input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));
      }
      const invert=document.getElementById('invert');invert.checked=true;invert.dispatchEvent(new Event('change',{bubbles:true}));
    });
    await page.locator('.workflow [data-stage="generate"]').click();
    await page.locator('#color-mode').selectOption('bands');
    const originalPng=await page.evaluate(()=>{
      const canvas=document.createElement('canvas');canvas.width=2400;canvas.height=1400;
      const ctx=canvas.getContext('2d');ctx.fillStyle='#000';
      ctx.fillRect(20,500,2360,1);ctx.fillRect(20,502,2360,1);ctx.fillRect(10,10,1,1);
      return canvas.toDataURL('image/png').split(',')[1];
    });
    await page.locator('#photo-input').setInputFiles({name:'original-lines.png',mimeType:'image/png',buffer:Buffer.from(originalPng,'base64')});
    await page.waitForFunction(()=>document.querySelector('#source-name').textContent.startsWith('original-lines.png'));
    await page.locator('#trace-preserve').check();
    assert.equal(await page.locator('#resolution').inputValue(),'original');
    assert.equal(await page.locator('#brightness').inputValue(),'1');
    assert.equal(await page.locator('#contrast').inputValue(),'1');
    assert.equal(await page.locator('#invert').isChecked(),false);
    assert.equal(await page.locator('#color-mode').inputValue(),'single');
    await page.locator('#render').click();
    await page.waitForFunction(()=>document.querySelector('#canvas-badge').textContent==='Your drawing');
    const originalSvg=await page.locator('#drawing-image').evaluate(img=>fetch(img.src).then(r=>r.text()));
    assert.match(await page.locator('#status-message').textContent(),/2400 × 1400 working pixels/);
    assert.equal((originalSvg.match(/<polyline /g)||[]).length,2,'Closely spaced original lines remain separate');
    assert.equal((originalSvg.match(/<circle /g)||[]).length,1,'Isolated black dot is kept');
    await fs.writeFile(path.join(artifacts,'original-preview.svg'),originalSvg);
    await page.locator('.workflow [data-stage="plot"]').click();
    const originalDownload=page.waitForEvent('download');
    await page.locator('#download-all').click();
    await (await originalDownload).saveAs(path.join(artifacts,'original-export.zip'));
    await page.locator('.workflow [data-stage="generate"]').click();
    await page.locator('[data-method="points"]').click();
    assert.equal(await page.locator('#resolution').inputValue(),'600');
    assert.equal(await page.locator('#brightness').inputValue(),'0.5');
    assert.equal(await page.locator('#contrast').inputValue(),'0.5');
    assert.equal(await page.locator('#invert').isChecked(),true);
    assert.equal(await page.locator('#color-mode').inputValue(),'bands');
    await page.locator('[data-method="trace"]').click();
    assert.equal(await page.locator('#trace-preserve').isChecked(),true);
    assert.equal(await page.locator('#resolution').inputValue(),'original');
    await page.locator('#render').click();
    await page.waitForFunction(()=>document.querySelector('#canvas-badge').textContent==='Your drawing');
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:path.join(artifacts,'original-mobile.png'),fullPage:true});
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({centerline:true,outline:true,original_resolution:true,small_marks:true,settings_restore:true,downloads:true,desktop_and_mobile:true,artifacts}));
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});

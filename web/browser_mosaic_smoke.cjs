/* Optional browser check: start the static server, then run with Playwright installed. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');

(async()=>{
  const artifacts=await fs.mkdtemp(path.join(os.tmpdir(),'photo-ink-mosaic-'));
  const browser=await chromium.launch({headless:true,...(process.env.PHOTO_INK_CHROME?{executablePath:process.env.PHOTO_INK_CHROME}:{})});
  let page;
  try {
    page=await browser.newPage({viewport:{width:1440,height:1000}});
    const errors=[];
    page.on('pageerror',error=>errors.push(String(error)));
    await page.goto(process.env.PHOTO_INK_TEST_URL||'http://127.0.0.1:8765/');
    await page.locator('[data-method="mosaic"]').waitFor({state:'attached'});
    await page.locator('#auto-update').uncheck();
    const png=await page.evaluate(()=>{
      const canvas=document.createElement('canvas');canvas.width=192;canvas.height=128;
      const ctx=canvas.getContext('2d');
      for(let i=0;i<4;i++){ctx.fillStyle=['#ffffff','#aaaaaa','#555555','#000000'][i];ctx.fillRect(i*48,0,48,128);}
      return canvas.toDataURL('image/png').split(',')[1];
    });
    await page.locator('#photo-input').setInputFiles({name:'mosaic-tones.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
    await page.locator('[data-method="mosaic"]').click();
    const render=async()=>{
      await page.waitForFunction(()=>!document.querySelector('#render').disabled||document.querySelector('#canvas-badge').textContent==='Tools unavailable',null,{timeout:180000});
      assert.equal(await page.locator('#render').isEnabled(),true,await page.locator('#status-message').textContent());
      await page.locator('#render').click();
      await page.waitForFunction(()=>['Your drawing','No marks','Needs an update','Tools unavailable'].includes(document.querySelector('#canvas-badge').textContent),null,{timeout:60000});
      assert.equal(await page.locator('#canvas-badge').textContent(),'Your drawing',await page.locator('#status-message').textContent());
      return page.locator('#drawing-image').evaluate(async img=>{
        const svg=await fetch(img.src).then(r=>r.text());
        const doc=new DOMParser().parseFromString(svg,'image/svg+xml');
        const tiles=[...doc.querySelectorAll('polyline')].map(el=>el.getAttribute('points').trim().split(/\s+/).map(p=>p.split(',').map(Number)));
        return {svg,tiles};
      });
    };
    assert.equal(await page.locator('#param-spacing').inputValue(),'16');
    assert.equal(await page.locator('#param-gap').inputValue(),'15');
    assert.equal(await page.locator('#option-property').inputValue(),'darkness');
    const balanced=await render();assert.ok(balanced.tiles.length>0);
    for(const tile of balanced.tiles){assert.equal(tile.length,5);assert.deepEqual(tile[0],tile[4]);}
    await page.locator('[data-preset="Detailed"]').click();
    assert.equal(await page.locator('#param-spacing').inputValue(),'8');
    const detailed=await render();assert.ok(detailed.tiles.length>balanced.tiles.length);
    await page.locator('#option-property').selectOption('brightness');
    const bright=await render();assert.notEqual(bright.svg,detailed.svg);
    // Method changes must retain this method's settings and leave circles independent.
    await page.locator('[data-method="circles"]').click();
    assert.equal(await page.locator('#option-property').inputValue(),'darkness');
    await page.locator('[data-method="mosaic"]').click();
    assert.equal(await page.locator('#option-property').inputValue(),'brightness');
    assert.equal(await page.locator('#param-spacing').inputValue(),'8');
    if(!await page.locator('#color-mode').isVisible()) await page.locator('details:has(#color-mode) > summary').click();
    await page.locator('#color-mode').selectOption('bands');
    await page.locator('#layer-count').selectOption('4');
    const layered=await render();assert.equal(layered.tiles.length,bright.tiles.length);
    await fs.writeFile(path.join(artifacts,'mosaic.svg'),layered.svg);
    await page.screenshot({path:path.join(artifacts,'mosaic-desktop.png')});
    await page.locator('.workflow [data-stage="plot"]').click();
    const downloading=page.waitForEvent('download');await page.locator('#download-all').click();
    await (await downloading).saveAs(path.join(artifacts,'mosaic-export.zip'));
    await page.setViewportSize({width:390,height:844});
    await page.locator('.workflow [data-stage="generate"]').click();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
    await page.screenshot({path:path.join(artifacts,'mosaic-mobile.png'),fullPage:true});
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({balanced:balanced.tiles.length,detailed:detailed.tiles.length,layered:layered.tiles.length,exports:true,artifacts}));
  } catch(error) {
    if(page){
      console.error(await page.locator('#status-message').textContent());
      await page.screenshot({path:path.join(artifacts,'mosaic-failure.png'),fullPage:true});
      console.error('Browser artifacts: '+artifacts);
    }
    throw error;
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

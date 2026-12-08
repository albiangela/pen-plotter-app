/* Optional browser check: start the static server, then run with Playwright installed. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');

(async()=>{
  const artifacts=await fs.mkdtemp(path.join(os.tmpdir(),'photo-ink-density-'));
  const browser=await chromium.launch({headless:true,...(process.env.PHOTO_INK_CHROME?{executablePath:process.env.PHOTO_INK_CHROME}:{})});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
    page.on('pageerror',error=>errors.push(String(error)));
    await page.goto(process.env.PHOTO_INK_TEST_URL||'http://127.0.0.1:8765/');
    await page.locator('[data-method="points"]').waitFor({state:'attached'});
    await page.locator('#auto-update').uncheck();
    const png=await page.evaluate(()=>{
      const canvas=document.createElement('canvas');canvas.width=160;canvas.height=120;
      const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,160,120);
      ctx.fillStyle='black';ctx.fillRect(10,10,60,100);ctx.fillStyle='#a0a0a0';ctx.fillRect(90,10,60,100);
      return canvas.toDataURL('image/png').split(',')[1];
    });
    const setRange=async(id,value)=>page.locator('#param-'+id).evaluate((el,value)=>{
      el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));
    },String(value));
    const render=async()=>{
      await page.waitForFunction(()=>!document.querySelector('#render').disabled,null,{timeout:180000});
      await page.locator('#render').click();
      await page.waitForFunction(()=>document.querySelector('#canvas-badge').textContent==='Your drawing',null,{timeout:180000});
      const svg=await page.locator('#drawing-image').evaluate(img=>fetch(img.src).then(r=>r.text()));
      const count=(svg.match(/<circle /g)||[]).length;
      return {svg,count};
    };
    await page.locator('#photo-input').setInputFiles({name:'tone-bars.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
    await page.locator('[data-preset="Balanced"]').click();
    assert.equal(Number(await page.locator('#param-density').inputValue()),1.5);
    assert.equal(await page.locator('#param-density').getAttribute('max'),'8');
    assert.equal(await page.locator('#param-spacing').getAttribute('min'),'1');
    await page.locator('#option-property').selectOption('darkness');
    for(const [key,value] of Object.entries({spacing:4,density:1,gamma:1,blur:0,threshold:0}))await setRange(key,value);
    const before=await render();
    await setRange('density',4);
    const after=await render();
    assert.ok(after.count>before.count*3.5&&after.count<before.count*4.5);
    assert.equal(after.svg.match(/\br="([^"]+)"/)[1],before.svg.match(/\br="([^"]+)"/)[1]);
    await page.screenshot({path:path.join(artifacts,'dense-stippling.png')});
    await page.locator('[data-method="voronoi"]').click();
    assert.equal(await page.locator('#param-n_points').inputValue(),'15000');
    assert.equal(await page.locator('#param-n_points').getAttribute('max'),'100000');
    await setRange('iterations',3);
    assert.equal((await render()).count,15000);
    await page.locator('[data-preset="Detailed"]').click();
    assert.equal(await page.locator('#param-n_points').inputValue(),'40000');
    await setRange('iterations',3);
    const dense=await render();assert.equal(dense.count,40000);
    await fs.writeFile(path.join(artifacts,'preview.svg'),dense.svg);
    await page.screenshot({path:path.join(artifacts,'dense-voronoi.png')});
    await page.locator('.workflow [data-stage="plot"]').click();
    const downloading=page.waitForEvent('download');await page.locator('#download-all').click();
    await (await downloading).saveAs(path.join(artifacts,'dense-export.zip'));
    await page.setViewportSize({width:390,height:844});
    await page.locator('.workflow [data-stage="generate"]').click();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
    await page.screenshot({path:path.join(artifacts,'density-mobile.png'),fullPage:true});
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({stippling_before:before.count,stippling_dense:after.count,voronoi:dense.count,exports:true,artifacts}));
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

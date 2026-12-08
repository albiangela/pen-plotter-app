/* Run against the local studio; no plotter movement or job creation. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {execFileSync}=require('node:child_process');
const python=process.env.PHOTO_INK_PYTHON||'python';
(async()=>{
  const artifacts=await fs.mkdtemp(path.join(os.tmpdir(),'photo-ink-bitmap-'));
  // Native Inkscape library supplies an independent reference, with optimization
  // disabled so cross-platform floating-point ties cannot choose different merges.
  const fixture=JSON.parse(execFileSync(python,['-c',`
import base64,io,json
from PIL import Image,ImageDraw
import photoplot as pp
from potrace_backend import brightness_mask,native_trace
im=Image.new('RGBA',(193,127),'white');d=ImageDraw.Draw(im)
d.ellipse((4,3,68,78),fill='black');d.ellipse((15,18,59,61),fill='white')
d.line((100,5,120,100,170,45),fill='black',width=7)
d.rectangle((0,106,38,126),fill='black');d.point((130,110),fill='black')
m=brightness_mask(im,.45);buf=io.BytesIO();im.save(buf,format='PNG')
print(json.dumps(dict(width=193,height=127,mask=base64.b64encode(m.astype('uint8').tobytes()).decode(),png=base64.b64encode(buf.getvalue()).decode(),curves=[(v.tolist(),c.tolist()) for v,c in native_trace(m,opticurve=False)])))
`],{env:{...process.env,MPLCONFIGDIR:path.join(os.tmpdir(),'photo-ink-mpl')}}).toString());
  const browser=await chromium.launch({headless:true,...(process.env.PHOTO_INK_CHROME?{executablePath:process.env.PHOTO_INK_CHROME}:{})});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:1000}});
    const errors=[];page.on('pageerror',e=>errors.push(String(e)));
    await page.goto(process.env.PHOTO_INK_TEST_URL||'http://127.0.0.1:8766/');
    await page.locator('[data-method="bitmap"]').waitFor({state:'attached'});
    const parity=await page.evaluate(async reference=>{
      const {init,trace}=await import('./potrace.js');await init();
      const mask=Uint8Array.from(atob(reference.mask),x=>x.charCodeAt(0));
      const result=JSON.parse(trace(mask,reference.width,reference.height,2,1,0,.2));
      let error=0;
      if(result.length!==reference.curves.length)throw Error('Different contour count');
      for(let i=0;i<result.length;i++){
        if(JSON.stringify(result[i][1])!==JSON.stringify(reference.curves[i][1]))throw Error('Different curve segments');
        for(let j=0;j<result[i][0].length;j++)for(let xy=0;xy<2;xy++)error=Math.max(error,Math.abs(result[i][0][j][xy]-reference.curves[i][0][j][xy]));
      }
      return {contours:result.length,maxError:error};
    },fixture);
    assert.ok(parity.maxError<1e-8,JSON.stringify(parity));
    await page.locator('#photo-input').setInputFiles({name:'inkscape-cutoff.png',mimeType:'image/png',buffer:Buffer.from(fixture.png,'base64')});
    await page.locator('[data-method="bitmap"]').click();
    const ready=()=>page.waitForFunction(()=>document.querySelector('#canvas-badge').textContent==='Your drawing',null,{timeout:180000});
    await ready();
    assert.equal(await page.locator('#param-cutoff').inputValue(),'.45'.replace(/^\./,'0.'));
    assert.equal(await page.locator('#param-speckles').inputValue(),'2');
    assert.equal(await page.locator('#param-corners').inputValue(),'1');
    assert.equal(await page.locator('#param-optimize').inputValue(),'0.2');
    assert.equal(await page.locator('#resolution').inputValue(),'original');
    assert.equal(await page.locator('#brightness').isDisabled(),true);
    assert.equal(await page.locator('#stroke').isDisabled(),true);
    const getSvg=()=>page.locator('#drawing-image').evaluate(img=>fetch(img.src).then(r=>r.text()));
    const filled=await getSvg();
    assert.match(filled,/<path fill="#000000"/);assert.match(filled,/ C/);assert.doesNotMatch(filled,/<polyline/);
    const shape=await page.evaluate(svg=>{const d=new DOMParser().parseFromString(svg,'image/svg+xml');return d.querySelector('path').getAttribute('d')},filled);
    assert.equal((shape.match(/M/g)||[]).length,4);
    await fs.writeFile(path.join(artifacts,'filled.svg'),filled);
    await page.screenshot({path:path.join(artifacts,'filled-desktop.png')});
    await page.locator('#option-output').selectOption('paths');await ready();
    const paths=await getSvg();
    const penShape=await page.evaluate(svg=>{const d=new DOMParser().parseFromString(svg,'image/svg+xml');return [...d.querySelectorAll('path')].map(p=>p.getAttribute('d')).join(' ')},paths);
    assert.equal(shape,penShape,'Pen preview must retain exactly the same Beziers');
    assert.equal(await page.locator('#stroke').isDisabled(),false);
    await fs.writeFile(path.join(artifacts,'paths.svg'),paths);
    await page.screenshot({path:path.join(artifacts,'paths-desktop.png')});
    await page.locator('#option-output').selectOption('filled');await ready();
    await page.locator('.workflow [data-stage="plot"]').click();
    const promise=page.waitForEvent('download');await page.locator('#download-all').click();
    await(await promise).saveAs(path.join(artifacts,'bitmap-export.zip'));
    await page.setViewportSize({width:390,height:844});
    await page.locator('.workflow [data-stage="generate"]').click();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
    await page.screenshot({path:path.join(artifacts,'filled-mobile.png'),fullPage:true});
    await page.locator('[data-method="trace"]').click();await ready();
    assert.equal(await page.locator('#option-mode').inputValue(),'centerline');
    await page.locator('[data-method="points"]').click();await ready();
    assert.equal(await page.locator('#brightness').isDisabled(),false);
    assert.notEqual(await page.locator('#resolution').inputValue(),'original');
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({artifacts,parity},null,2));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

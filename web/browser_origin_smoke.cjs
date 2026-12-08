/* Browser-to-server positioning check. Every device operation uses a fake driver. */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');

(async()=>{
  const artifacts=await fs.mkdtemp(path.join(os.tmpdir(),'photo-ink-origin-'));
  const script=`
import tempfile
from studio_server import Studio, StudioServer
from test_studio_server import DriverFactory, fake_devices
factory = DriverFactory()
class InspectStudio(Studio):
    def state(self):
        result = super().state()
        result['test_commands'] = [dict(mode=getattr(d.options,'mode',None),
            command=getattr(d.options,'manual_cmd',None), distance=getattr(d.options,'dist',None),
            preview=getattr(d.options,'preview',None), scale=d.params.native_res_factor) for d in factory.drivers]
        return result
with tempfile.TemporaryDirectory() as directory:
    studio = InspectStudio(directory, factory, fake_devices)
    with StudioServer(0, studio) as server:
        print('http://127.0.0.1:'+str(server.server_port)+'/', flush=True)
        server.serve_forever()
`;
  const server=spawn(process.env.PHOTO_INK_PYTHON||'python',['-u','-c',script],{
    cwd:path.resolve(__dirname,'..'),env:{...process.env,MPLCONFIGDIR:path.join(artifacts,'mpl')},stdio:['ignore','pipe','pipe']});
  let browser,serverOutput='';
  server.stderr.on('data',data=>{serverOutput+=data.toString();});
  try {
    const url=await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(new Error('Simulated server did not start: '+serverOutput)),20000);
      server.once('error',error=>{clearTimeout(timer);reject(error);});
      server.once('exit',code=>{clearTimeout(timer);reject(new Error('Server exited '+code+': '+serverOutput));});
      server.stdout.on('data',data=>{const match=data.toString().match(/http:\/\/127\.0\.0\.1:\d+\//);if(match){clearTimeout(timer);resolve(match[0]);}});
    });
    browser=await chromium.launch({headless:true,...(process.env.PHOTO_INK_CHROME?{executablePath:process.env.PHOTO_INK_CHROME}:{})});
    const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];
    page.on('pageerror',error=>errors.push(String(error)));
    let statusView='old-helper';
    await page.route('**/api/state',async route=>{
      if(statusView==='offline') return route.fulfill({status:503,contentType:'application/json',body:'{}'});
      const response=await route.fetch(), data=await response.json();
      if(statusView==='old-helper') delete data.positions;
      if(statusView==='disconnected') data.ports=[];
      if(statusView==='multiple') data.ports.push({path:'second-fake-usb',name:'Second AxiDraw'});
      await route.fulfill({response,json:data});
    });
    const state=async()=>await (await page.request.get(url+'api/state')).json();
    const idle=async()=>page.waitForFunction(()=>!document.querySelector('#local-origin-zero').disabled);
    const move=async(x,y)=>{
      await page.locator('#local-origin-x').fill(String(x));await page.locator('#local-origin-y').fill(String(y));
      await page.locator('#local-origin-move').click();
      await idle();
      await page.waitForFunction(([x,y])=>document.querySelector('#local-origin-note').textContent.includes(`Applied starting offset: X ${x} mm, Y ${y} mm.`),[x,y]);
    };
    await page.goto(url);
    await page.locator('.workflow [data-stage="plot"]').click();
    await page.waitForFunction(()=>document.querySelector('#local-origin-note').textContent.includes('running helper needs a restart'));
    assert.equal(await page.locator('#local-origin-zero').isDisabled(),true);
    assert.equal(await page.locator('#local-origin-x').isDisabled(),true);
    assert.match(await page.locator('#local-origin-move').getAttribute('title'),/Control-C/);
    statusView='disconnected';await page.locator('#local-refresh').click();
    await page.waitForFunction(()=>document.querySelector('#local-origin-note').textContent.includes('Connect your AxiDraw by USB'));
    assert.equal(await page.locator('#local-origin-zero').isDisabled(),true);
    assert.equal(await page.locator('#local-origin-right').isDisabled(),true);
    statusView='multiple';await page.locator('#local-refresh').click();
    await page.waitForFunction(()=>document.querySelector('#local-origin-note').textContent.includes('Choose your AxiDraw in USB device'));
    assert.equal(await page.locator('#local-origin-zero').isDisabled(),true);
    await page.locator('#local-port').selectOption('fake-usb');
    await idle();
    statusView='offline';await page.locator('#local-refresh').click();
    await page.waitForFunction(()=>document.querySelector('#local-origin-note').textContent.includes('helper is unavailable'));
    assert.equal(await page.locator('#local-origin-zero').isDisabled(),true);
    assert.equal(await page.locator('#local-error').isVisible(),true);
    statusView='normal';await page.locator('#local-refresh').click();
    await idle();
    assert.equal(await page.locator('#local-error').isHidden(),true,'Restart recovery clears the connection error');
    assert.match(await page.locator('#local-origin-note').textContent(),/set zero.*enable Move/);
    await page.locator('#local-source').selectOption('test');
    assert.equal(await page.locator('#local-origin-move').isDisabled(),true);
    await page.locator('#local-origin-zero').click();
    await page.waitForFunction(()=>document.querySelector('#local-origin-note').textContent.includes('Applied starting offset: X 0 mm'));
    assert.equal((await state()).test_commands.length,0);
    await move(20,10);
    let result=await state();
    assert.deepEqual(result.test_commands.map(d=>[d.command,d.distance]),[['raise_pen',0],['walk_mmx',20],['walk_mmy',10]]);
    await page.reload();await page.locator('.workflow [data-stage="plot"]').click();
    await page.waitForFunction(()=>document.querySelector('#local-origin-x').value==='20');
    assert.equal((await state()).test_commands.length,3);
    await page.locator('#local-origin-right').click();await idle();
    await page.waitForFunction(()=>document.querySelector('#local-origin-x').value==='21');
    assert.equal((await state()).test_commands.at(-1).distance,1);
    await page.locator('#local-origin-return').click();await idle();
    await page.waitForFunction(()=>document.querySelector('#local-origin-x').value==='0');
    result=await state();
    assert.deepEqual(result.test_commands.slice(-3).map(d=>[d.command,d.distance]),[['raise_pen',0],['walk_mmx',-21],['walk_mmy',-10]]);
    const beforeCalibration=result.test_commands.length;
    await page.locator('#local-distance-scale').fill('125');
    await page.locator('#local-save-scale').click();
    await page.waitForFunction(()=>document.querySelector('#local-scale-note').textContent.includes('Saved distance calibration: 125%'));
    assert.equal((await state()).test_commands.length,beforeCalibration);
    await page.locator('#local-source').selectOption('test');
    await move(30,20);
    await page.locator('#local-origin-x').fill('');
    assert.equal(await page.locator('#local-origin-move').isDisabled(),true);
    assert.equal(await page.locator('#local-send').isDisabled(),true);
    await page.locator('#local-origin-x').fill('30');
    await page.locator('[aria-label="Drawing starting point"]').evaluate(el=>el.scrollIntoView({block:'start'}));
    await page.screenshot({path:path.join(artifacts,'origin-desktop.png')});
    await page.locator('#local-estimate').click();
    await page.waitForFunction(()=>document.querySelector('#local-estimation').textContent.includes('Last estimate'));
    result=await state();assert.equal(result.test_commands.at(-1).preview,true);
    const beforeSend=result.test_commands.length;
    await page.locator('#local-send').click();
    await page.locator('#local-start').waitFor({state:'visible'});
    result=await state();
    assert.equal(result.test_commands.length,beforeSend);
    assert.equal(result.current.machine.origin_x_mm,30);assert.equal(result.current.machine.origin_y_mm,20);
    assert.equal(await page.locator('#local-origin-move').isDisabled(),true);
    assert.equal(await page.locator('#local-origin-zero').isDisabled(),true);
    assert.equal(await page.locator('#local-origin-right').isDisabled(),true);
    await page.locator('#local-start').click();
    await page.waitForFunction(()=>document.querySelector('#local-job-status').textContent==='All pen passes completed.');
    result=await state();
    assert.equal(result.positions['fake-usb'].known,true);
    assert.equal(result.positions['fake-usb'].x_mm,30);
    assert.equal(result.test_commands.at(-1).mode,'plot');
    assert.equal(result.test_commands.at(-1).scale,1270);
    await page.locator('#selection-open').click();
    await page.locator('#selection-load-job').click();
    await page.locator('#selection-saved-open').click();
    await page.locator('#selection-all').click();
    assert.match(await page.locator('#selection-alignment').textContent(),/starting offset X 30 mm \/ Y 20 mm/);
    await page.locator('#selection-use').click();
    await page.locator('#local-origin-return').click();await idle();
    await page.waitForFunction(()=>document.querySelector('#local-origin-x').value==='0');
    assert.equal(await page.locator('#local-send').isDisabled(),true);
    assert.match(await page.locator('#local-origin-note').textContent(),/saved drawing’s offset: X 30 mm, Y 20 mm/);
    await move(30,20);
    await page.locator('#local-send').click();
    await page.locator('#local-start').waitFor({state:'visible'});
    result=await state();
    assert.equal(result.current.machine.origin_x_mm,30);assert.equal(result.current.machine.origin_y_mm,20);
    await page.locator('#local-clear').click();await page.locator('#local-job').waitFor({state:'hidden'});
    await page.locator('#local-source').selectOption('test');
    await move(250,20);
    assert.equal(await page.locator('#local-send').isDisabled(),true);
    assert.match(await page.locator('#local-origin-note').textContent(),/page does not fit/);
    await page.locator('#local-origin-return').click();await idle();
    await page.waitForFunction(()=>document.querySelector('#local-origin-x').value==='0');
    assert.equal(await page.locator('#local-send').isDisabled(),false);
    await page.setViewportSize({width:390,height:844});
    await page.locator('#local-origin-zero').scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(artifacts,'origin-mobile.png'),fullPage:true});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({simulated_hardware:true,disabled_reasons:true,helper_restart_recovery:true,positioning:true,reload:true,calibration:true,job_origin:true,bounds:true,artifacts}));
  } finally {
    if(browser)await browser.close();
    server.kill('SIGINT');
  }
})().catch(error=>{console.error(error);process.exitCode=1;});

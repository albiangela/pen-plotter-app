/* Local controls use this page's origin only. Public Pages never contacts USB. */
import {timerDisplay} from './plot-timer.js';
const $ = id=>document.getElementById(id);
const activeStates = ['awaiting_pen','running','paused','homed'];
const testSvg = '<svg xmlns="http://www.w3.org/2000/svg" width="297mm" height="210mm" viewBox="0 0 297 210"><g fill="none" stroke="black" stroke-width="0.3"><polyline points="20,20 40,20 40,40 20,40 20,20"/><polyline points="20,20 40,40"/><polyline points="20,40 40,20"/></g></svg>';

export function splitPenSvg(svg, name) {
  const doc = new DOMParser().parseFromString(svg,'image/svg+xml');
  for (const group of [...doc.getElementsByTagName('g')]) {
    if (group.hasAttribute('inkscape:label') && group.getAttribute('inkscape:label') !== name) group.remove();
  }
  return new XMLSerializer().serializeToString(doc);
}

export function setupLocalPlotter({getDrawing,setStage}) {
  let state, token, sending=false, guide, textDrawing, selectionDrawing, timer, error='', calibrationKey=null, distanceKey=null;
  const local = Boolean(document.querySelector('meta[name="photo-ink-local"]'));
  $('local-setup').hidden = local;
  $('local-controls').hidden = !local;

  function machine() {
    return {model:$('machine-model').value,port:$('local-port').value || null,
      speed_pendown:$('local-speed-down').valueAsNumber,speed_penup:$('local-speed-up').valueAsNumber,
      pen_pos_up:$('local-pen-up').valueAsNumber,pen_pos_down:$('local-pen-down').valueAsNumber,
      distance_scale:$('local-distance-scale').valueAsNumber/100};
  }
  function selectedPort() {return $('local-port').value || (state?.ports.length===1 ? state.ports[0].path : null);}
  function restoreDistance() {
    const port=selectedPort(), saved=state?.distance_scales?.[port] ?? 1, key=JSON.stringify([port,saved]);
    if (key===distanceKey) return;
    distanceKey=key;$('local-distance-scale').value=Number((saved*100).toFixed(2));
  }
  function penProfileKey() {
    const port=selectedPort();
    return port ? 'photo-ink-pen-v1:'+JSON.stringify([$('machine-model').value,port]) : null;
  }
  function validHeights(up,down) {
    return Number.isInteger(up) && Number.isInteger(down) && up>=0 && up<=100 && down>=0 && down<=100 && up!==down;
  }
  function saveHeights() {
    const key=penProfileKey(), up=$('local-pen-up').valueAsNumber, down=$('local-pen-down').valueAsNumber;
    if (!key || !validHeights(up,down)) return;
    try {localStorage.setItem(key,JSON.stringify({up,down}));calibrationKey=key;}
    catch { $('local-pen-note').textContent='This browser could not remember the positions. Keep a note of them before closing the studio.'; }
  }
  function restoreHeights() {
    const key=penProfileKey();
    if (!key || key===calibrationKey) return;
    calibrationKey=key;
    let up=60, down=30, saved=false;
    try {
      const values=JSON.parse(localStorage.getItem(key));
      if (values && validHeights(values.up,values.down)) {up=values.up;down=values.down;saved=true;}
    } catch { /* Defaults remain available if storage is disabled. */ }
    $('local-pen-up').value=up;$('local-pen-down').value=down;
    $('local-pen-note').textContent=saved ? `Remembered positions: up ${up}%, down ${down}%. Changing or swapping settings does not move the pen.` : 'If the buttons move in the opposite direction, swap the two positions, then click Raise pen to test. Swapping settings does not move the pen.';
  }
  function readySource() {
    if ($('local-source').value === 'selection') return Boolean(selectionDrawing);
    if ($('local-source').value === 'text') return Boolean(textDrawing);
    return $('local-source').value === 'test' || ($('local-source').value === 'guide' ? Boolean(guide) : Boolean(getDrawing()));
  }
  function payload() {
    if ($('local-source').value === 'selection') {
      if (!selectionDrawing) throw new Error('Open Select lines and use the updated selection in the local plotter.');
      const original=selectionDrawing.machine;
      return {...selectionDrawing,source:'selection',machine:{...machine(),...(original ? {model:original.model,port:original.port,distance_scale:original.distance_scale ?? 1} : {})}};
    }
    if ($('local-source').value === 'text') {
      if (!textDrawing) throw new Error('Open Write text and use the updated text in the local plotter.');
      return {...textDrawing,machine:machine()};
    }
    if ($('local-source').value === 'test') return {title:'20 mm machine test',machine:machine(),passes:[{name:'Test pen',color:'#000000',svg:testSvg}]};
    if ($('local-source').value === 'guide' && guide) return {...guide,machine:machine()};
    const drawing = getDrawing();
    if (!drawing) throw new Error('Update the drawing before sending it.');
    return {title:drawing.title,machine:machine(),passes:drawing.plan.passes.map(p=>({name:p.name,color:p.color,svg:splitPenSvg(drawing.svg,p.name)}))};
  }
  function paint() {
    const job=state?.current, busy=sending || state?.busy, active=job && activeStates.includes(job.status);
    const alignment=$('local-source').value==='selection' ? selectionDrawing?.machine : null;
    const usb=Boolean(state?.driver && state.ports.length);
    document.body.dataset.plotSource=local ? $('local-source').value : 'drawing';
    $('local-text-note').hidden=$('local-source').value!=='text';
    $('local-text-note').textContent=textDrawing ? textDrawing.summary : 'Text settings changed. Open Write text and click Use in local plotter again.';
    $('local-selection-note').hidden=$('local-source').value!=='selection';
    $('local-selection-note').textContent=selectionDrawing ? `${selectionDrawing.summary}. Load the matching pen and keep the paper fixed.` : 'Selection changed. Open Select lines and click Use in local plotter again.';
    $('local-status').textContent = !local ? 'Use the local studio to control an AxiDraw.' : !state ? 'Connecting to the local helper…' : !state.driver ? 'Install the AxiDraw driver to enable plotting.' : usb ? `Local helper ready · ${state.ports.length} USB ${state.ports.length === 1 ? 'device' : 'devices'} detected` : 'Local helper ready · Connect your AxiDraw by USB and power it on.';
    $('local-error').textContent = error || state?.error || '';
    $('local-error').hidden = !$('local-error').textContent;
    if (state) {
      const signature = JSON.stringify(state.ports);
      if ($('local-port').dataset.ports !== signature) {
        const selected=$('local-port').value;
        $('local-port').replaceChildren(new Option('Auto-detect one AxiDraw',''));
        for (const port of state.ports) $('local-port').append(new Option(`${port.name} · ${port.path}`,port.path));
        if (state.ports.some(p=>p.path===selected)) $('local-port').value=selected;
        $('local-port').dataset.ports=signature;
      }
    }
    for (const id of ['local-port','local-speed-down','local-speed-up','local-pen-up','local-pen-down','local-distance-scale','local-source']) $(id).disabled=Boolean(busy || active);
    $('machine-model').disabled=Boolean(busy || active || alignment);
    if (alignment) {
      $('local-port').disabled=$('local-distance-scale').disabled=true;
    }
    if (active) {
      calibrationKey=null;
      distanceKey=null;
      $('machine-model').value=job.machine.model;
      $('local-port').value=job.machine.port || '';
      for (const [id,key] of [['local-speed-down','speed_pendown'],['local-speed-up','speed_penup'],['local-pen-up','pen_pos_up'],['local-pen-down','pen_pos_down']]) $(id).value=job.machine[key];
      $('local-distance-scale').value=Number(((job.machine.distance_scale ?? 1)*100).toFixed(2));
    } else if (alignment) {
      $('machine-model').value=alignment.model;
      $('local-port').value=alignment.port || '';
      $('local-distance-scale').value=Number(((alignment.distance_scale ?? 1)*100).toFixed(2));
    } else if (!busy) {restoreHeights();restoreDistance();}
    const scale=machine().distance_scale, savedScale=state?.distance_scales?.[selectedPort()] ?? 1;
    const unsavedScale=!alignment && (Math.abs(scale-savedScale)>0.000001 || !Number.isFinite(scale));
    $('local-save-scale').disabled=Boolean(!usb || busy || active || alignment || !Number.isFinite(scale) || scale<.5 || scale>2);
    $('local-scale-note').textContent=active ? `This job uses ${$('local-distance-scale').value}% distance calibration. Settings are fixed until it finishes or is cleared.` : alignment ? `Selected lines keep the original job's model, USB device, and ${$('local-distance-scale').value}% distance calibration for alignment.` : unsavedScale ? 'Save this calibration before estimating or sending a new job.' : `Saved distance calibration: ${Number((savedScale*100).toFixed(2))}%. SVG page dimensions stay unchanged.`;
    $('local-swap-pen').disabled=Boolean(busy || active);
    $('local-estimate').disabled=Boolean(!state?.driver || busy || active || unsavedScale || !readySource());
    $('local-send').disabled=Boolean(!usb || busy || active || unsavedScale || !readySource());
    $('local-raise').disabled=$('local-lower').disabled=Boolean(!usb || busy || active);
    $('placement-send').disabled=Boolean(!usb || busy || active);
    $('text-send').disabled=Boolean(!usb || busy || active || $('text-send').dataset.valid!=='true');
    $('selection-use').disabled=Boolean(!usb || busy || active || $('selection-use').dataset.valid!=='true');
    $('local-job').hidden=!job;
    $('drawing-timer').hidden=!job;
    if (job) {
      const pass=job.passes[job.index];
      $('local-job-title').textContent=`${job.title} · ${job.machine.model} · Job ${job.id}`;
      const labels={awaiting_pen:`Load pen ${job.index+1} of ${job.passes.length}: ${pass.name} (${pass.color}). Keep the paper and carriage fixed.`,
        running:`${state.pause_requested ? 'Pause requested — waiting for the driver' : state.operation === 'home' ? 'Returning to home' : 'Plotting'} · pen ${job.index+1} of ${job.passes.length}: ${pass.name}`,
        paused:`Paused during ${pass.name}. Resume this pen before changing colors.`,
        homed:`Returned home. Resume ${pass.name}, or clear this job.`,
        completed:'All pen passes completed.',failed:'This pass failed. Check the connection and machine position before starting again.',
        interrupted:'This pass was interrupted. Inspect the machine and restore its starting position before a new job.'};
      $('local-job-status').textContent=labels[job.status] || job.status;
      const clock=timerDisplay(job,state.operation);
      $('drawing-timer-title').textContent=`Plot timer · ${job.title}`;
      for (const prefix of ['local','drawing']) {
        $(`${prefix}-elapsed`).textContent=clock.elapsed;
        $(`${prefix}-remaining`).textContent=clock.remaining;
      }
      $('local-timer-note').textContent=clock.note;
      $('local-pass-time').textContent=clock.pass;
      $('local-pass-time').hidden=!clock.pass;
      $('drawing-timer').title=clock.note;
      $('local-job-passes').replaceChildren();
      for (const [i,p] of job.passes.entries()) {
        const item=document.createElement('li');item.textContent=`${i+1}. ${p.name} · ${p.color} · ${p.status === 'pending' && i === job.index ? 'waiting for your pen' : p.status}`;
        $('local-job-passes').append(item);
      }
      $('local-start').hidden=job.status!=='awaiting_pen';
      $('local-start').textContent=`Pen loaded — start pass ${job.index+1}`;
      $('local-start').disabled=Boolean(busy || !usb);
      $('local-resume').hidden=!['paused','homed'].includes(job.status);
      $('local-home').hidden=job.status!=='paused';
      $('local-resume').disabled=$('local-home').disabled=Boolean(busy || !usb);
      $('local-pause').hidden=!state.busy || !['plot','resume','home'].includes(state.operation);
      $('local-pause').disabled=sending || state.pause_requested;
      $('local-clear').disabled=Boolean(busy || job.status==='paused');
    }
    const estimate=state?.estimation;
    $('local-estimation').textContent=estimate ? `Last estimate: ${estimate.title} on ${estimate.model} · ${estimate.seconds.toFixed(1)} seconds of machine time. Pen-change time is extra. Re-estimate after editing settings.` : state?.operation==='estimate' ? 'Simulating the pen passes… No hardware movement.' : 'Estimate simulates the selected drawing without moving the machine.';
  }
  async function refresh() {
    if (!local) return;
    try {
      const response=await fetch('./api/state',{cache:'no-store'});
      if (!response.ok) throw new Error('The local helper is unavailable. Restart the studio launcher.');
      state=await response.json();token=state.token;paint();
    } catch (e) {state=null;error=e.message;paint();}
    clearTimeout(timer);timer=setTimeout(refresh,state?.busy ? 600 : 2500);
  }
  async function action(name,data={}) {
    if (!local || !token || sending) return;
    sending=true;error='';paint();
    try {
      const response=await fetch(`./api/${name}`,{method:'POST',headers:{'Content-Type':'application/json','X-Photo-Ink-Token':token},body:JSON.stringify(data)});
      const result=await response.json();
      if (!response.ok) throw new Error(result.error || 'The operation failed.');
      state=result;token=result.token;
    } catch (e) {error=e.message;}
    finally {sending=false;paint();}
  }
  function prepareAction(name) {
    try {return action(name,payload());} catch(e) {error=e.message;paint();}
  }
  $('local-estimate').addEventListener('click',()=>prepareAction('estimate'));
  $('local-send').addEventListener('click',()=>prepareAction('prepare'));
  $('local-refresh').addEventListener('click',()=>{error='';refresh();});
  $('local-raise').addEventListener('click',()=>action('pen-up',{machine:machine()}));
  $('local-lower').addEventListener('click',()=>action('pen-down',{machine:machine()}));
  $('local-distance-scale').addEventListener('input',paint);
  $('local-save-scale').addEventListener('click',()=>action('calibration',{machine:machine()}));
  $('local-swap-pen').addEventListener('click',()=>{
    const up=$('local-pen-up').valueAsNumber,down=$('local-pen-down').valueAsNumber;
    if (!validHeights(up,down)) {error='Enter two different whole-number positions from 0 to 100 before swapping.';paint();return;}
    $('local-pen-up').value=down;$('local-pen-down').value=up;
    error='';saveHeights();paint();
    $('local-pen-note').textContent=`Swapped: up ${down}%, down ${up}%. No movement was sent. Click Raise pen to test.`;
  });
  for (const name of ['start','pause','resume','home','clear']) $(`local-${name}`).addEventListener('click',()=>action(name,{id:state?.current?.id,index:state?.current?.index}));
  $('local-source').addEventListener('change',()=>{
    $('local-test-note').hidden=$('local-source').value!=='test';
    paint();
  });
  for (const id of ['local-pen-up','local-pen-down']) $(id).addEventListener('change',()=>{saveHeights();paint();});
  for (const id of ['machine-model','local-port','local-speed-down','local-speed-up']) $(id).addEventListener('change',paint);
  paint();
  if (local) refresh();
  return {drawingChanged:paint,selectionChanged(){selectionDrawing=null;paint();},async getSavedJob(project=true){
    if (!local || !token || !state?.current) throw new Error('No saved local job is available. Load the preview or open an exported SVG.');
    const response=await fetch('./api/artwork',{method:'POST',headers:{'Content-Type':'application/json','X-Photo-Ink-Token':token},body:JSON.stringify({id:state.current.id,project})});
    const result=await response.json();
    if (!response.ok) throw new Error(response.status===404 ? 'Restart the local helper after the current job finishes to load saved artwork, or open its exported SVG.' : result.error);
    return result;
  },useSelection(drawing){
    if (sending || state?.busy || (state?.current && activeStates.includes(state.current.status))) throw new Error('Finish the current job before preparing the selected lines.');
    selectionDrawing=drawing;
    if (drawing.machine) {
      const m=drawing.machine;
      $('machine-model').value=m.model;$('local-port').value=m.port || '';
      for (const [id,key] of [['local-speed-down','speed_pendown'],['local-speed-up','speed_penup'],['local-pen-up','pen_pos_up'],['local-pen-down','pen_pos_down']]) $(id).value=m[key];
      $('local-distance-scale').value=(m.distance_scale ?? 1)*100;
    }
    $('local-source').querySelector('[value="selection"]').hidden=false;
    $('local-source').value='selection';$('local-test-note').hidden=true;
    setStage('plot');paint();$('local-panel').scrollIntoView({block:'start'});
  },textChanged(){textDrawing=null;paint();},useText(drawing){
    textDrawing={title:`Text · ${drawing.fontLabel}`,summary:`${drawing.fontLabel} · ${drawing.lines.length} lines · ${drawing.width} × ${drawing.height} mm · ${drawing.letterHeight} mm capitals`,
      passes:[{name:'Text pen',color:drawing.color,svg:drawing.svg}]};
    $('machine-model').value=drawing.model;
    $('local-source').querySelector('[value="text"]').hidden=false;
    $('local-source').value='text';$('local-test-note').hidden=true;
    setStage('plot');paint();$('local-panel').scrollIntoView({block:'start'});
  },useGuide(svg,model){
    guide={title:`${model} paper placement guide`,passes:[{name:'Guide pen',color:'#000000',svg}]};
    $('machine-model').value=model;
    $('local-source').querySelector('[value="guide"]').hidden=false;
    $('local-source').value='guide';$('local-test-note').hidden=true;
    setStage('plot');paint();
    $('local-panel').scrollIntoView({block:'start'});
  }};
}

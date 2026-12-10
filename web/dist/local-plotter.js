/* Local controls use this page's origin only. Public Pages never contacts USB. */
import {formatEstimate,timerDisplay} from './plot-timer.js';
const $ = id=>document.getElementById(id);
const activeStates = ['awaiting_pen','running','paused','homed'];
const testSvg = '<svg xmlns="http://www.w3.org/2000/svg" width="60mm" height="60mm" viewBox="0 0 60 60"><g fill="none" stroke="black" stroke-width="0.3"><polyline points="20,20 40,20 40,40 20,40 20,20"/><polyline points="20,20 40,40"/><polyline points="20,40 40,20"/></g></svg>';

export function splitPenSvg(svg, name) {
  const doc = new DOMParser().parseFromString(svg,'image/svg+xml');
  for (const group of [...doc.getElementsByTagName('g')]) {
    if (group.hasAttribute('inkscape:label') && group.getAttribute('inkscape:label') !== name) group.remove();
  }
  return new XMLSerializer().serializeToString(doc);
}

/** Overlay pen-pass SVGs that share one page, for a preview image. */
export function combinePassSvgs(svgs) {
  const parser=new DOMParser(), page=['width','height','viewBox','preserveAspectRatio'];
  const docs=svgs.map(svg=>parser.parseFromString(svg,'image/svg+xml').documentElement);
  const root=document.createElementNS('http://www.w3.org/2000/svg','svg');
  for(const name of page)if(docs[0]?.hasAttribute(name))root.setAttribute(name,docs[0].getAttribute(name));
  for(const doc of docs) {
    const group=document.createElementNS('http://www.w3.org/2000/svg','g');
    for(const attr of doc.attributes)if(!page.includes(attr.name) && !attr.name.startsWith('xmlns'))group.setAttribute(attr.name,attr.value);
    group.append(...[...doc.childNodes].map(node=>document.importNode(node,true)));
    root.append(group);
  }
  return new XMLSerializer().serializeToString(root);
}

export function setupLocalPlotter({getDrawing,setStage,onPreview=()=>{}}) {
  let state, token, sending=false, guide, textDrawing, selectionDrawing, imported, importedPreview, timer, error='', connectionError='', calibrationKey=null, distanceKey=null, positionKey=null;
  let pageSvg, pageDimensions;
  const local = Boolean(document.querySelector('meta[name="photo-ink-local"]'));
  $('local-setup').hidden = local;
  $('local-controls').hidden = !local;

  function machine() {
    const position=state?.positions?.[selectedPort()];
    return {model:$('machine-model').value,port:$('local-port').value || null,
      speed_pendown:$('local-speed-down').valueAsNumber,speed_penup:$('local-speed-up').valueAsNumber,
      pen_pos_up:$('local-pen-up').valueAsNumber,pen_pos_down:$('local-pen-down').valueAsNumber,
      distance_scale:$('local-distance-scale').valueAsNumber/100,
      origin_x_mm:position?.x_mm ?? 0,origin_y_mm:position?.y_mm ?? 0};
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
  const importedPasses=()=>imported ? imported.passes.filter(pass=>pass.include) : [];
  function readySource() {
    if ($('local-source').value === 'imported') return importedPasses().length>=1 && importedPasses().length<=4;
    if ($('local-source').value === 'selection') return Boolean(selectionDrawing);
    if ($('local-source').value === 'text') return Boolean(textDrawing);
    return $('local-source').value === 'test' || ($('local-source').value === 'guide' ? Boolean(guide) : Boolean(getDrawing()));
  }
  function payload() {
    if ($('local-source').value === 'imported') {
      const passes=importedPasses();
      if (!passes.length) throw new Error('Tick at least one layer of the imported SVG.');
      if (passes.length>4) throw new Error('One job plots up to four pens. Untick layers and send the rest as a second job.');
      return {title:imported.title,machine:machine(),passes:passes.map(({name,color,svg})=>({name,color,svg}))};
    }
    if ($('local-source').value === 'selection') {
      if (!selectionDrawing) throw new Error('Open Select lines and use the updated selection in the local plotter.');
      const original=selectionDrawing.machine;
      return {...selectionDrawing,source:'selection',machine:{...machine(),...(original ? {model:original.model,port:original.port,distance_scale:original.distance_scale ?? 1,origin_x_mm:original.origin_x_mm ?? 0,origin_y_mm:original.origin_y_mm ?? 0} : {})}};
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
  function syncPreview() {
    // The main page preview shows the ticked layers while an imported SVG is the drawing to send.
    if ($('local-source').value!=='imported' || !imported) {onPreview(null);return;}
    const passes=importedPasses();
    onPreview({url:importedPreview,title:imported.title,width:imported.width,height:imported.height,
      passes:passes.map(({name,color,marks})=>({name,color,marks}))});
  }
  function paint() {
    syncPreview();
    const job=state?.current, busy=sending || state?.busy, active=job && activeStates.includes(job.status);
    const alignment=$('local-source').value==='selection' ? selectionDrawing?.machine : null;
    const usb=Boolean(state?.driver && state.ports.length);
    document.body.dataset.plotSource=local ? $('local-source').value : 'drawing';
    $('local-text-note').hidden=$('local-source').value!=='text';
    $('local-text-note').textContent=textDrawing ? textDrawing.summary : 'Text settings changed. Open Write text and click Use in local plotter again.';
    $('local-selection-note').hidden=$('local-source').value!=='selection';
    $('local-imported').hidden=$('local-source').value!=='imported' || !imported;
    if (imported) {
      const count=importedPasses().length, how={layers:'layers',groups:'top-level groups',colors:'stroke colors',single:'a single layer'}[imported.mode];
      $('local-imported-note').textContent=`${imported.title} · ${imported.width.toFixed(1)} × ${imported.height.toFixed(1)} mm · pen passes from ${how}. `+
        (count>4 ? `${count} layers ticked: one job plots up to four pens. Untick some and send them as a second job with the paper kept in place.` :
        count ? `${count} pen ${count===1 ? 'pass' : 'passes'} ticked, plotted in this order. The studio waits for you to load each pen.` : 'Tick at least one layer to plot.');
      $('local-imported-note').classList.toggle('local-error',count>4);
    }
    $('local-selection-note').textContent=selectionDrawing ? `${selectionDrawing.summary}. Load the matching pen and keep the paper fixed.` : 'Selection changed. Open Select lines and click Use in local plotter again.';
    $('local-status').textContent = !local ? 'Use the local studio to control an AxiDraw.' : !state ? 'Connecting to the local helper…' : !state.driver ? 'Install the AxiDraw driver to enable plotting.' : usb ? `Local helper ready · ${state.ports.length} USB ${state.ports.length === 1 ? 'device' : 'devices'} detected` : 'Local helper ready · Connect your AxiDraw by USB and power it on.';
    $('local-error').textContent = error || connectionError || state?.error || '';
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
    const position=state?.positions?.[selectedPort()], settings=machine();
    const known=Boolean(position?.known && position.model===settings.model && position.distance_scale===scale);
    const positionInvalid=Boolean(position && !known);
    const key=JSON.stringify([selectedPort(),position?.revision]);
    if (key!==positionKey && !busy) {
      positionKey=key;
      $('local-origin-x').value=position?.x_mm ?? 0;$('local-origin-y').value=position?.y_mm ?? 0;
    }
    const x=$('local-origin-x').valueAsNumber,y=$('local-origin-y').valueAsNumber;
    const limits=settings.model==='A4'?[300,218]:[430,297];
    const validTarget=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&a>=0&&b>=0&&a<limits[0]&&b<limits[1];
    const pendingOffset=!validTarget(x,y)||Math.abs(x-settings.origin_x_mm)>1e-6||Math.abs(y-settings.origin_y_mm)>1e-6;
    const supportsPosition=Boolean(state?.positions);
    const selectedDevice=Boolean(usb&&selectedPort()&&state.ports.some(p=>p.path===selectedPort()));
    const canMove=Boolean(supportsPosition&&selectedDevice&&!busy&&!active&&known&&!unsavedScale);
    $('local-origin-x').max=limits[0]-.1;$('local-origin-y').max=limits[1]-.1;
    for (const id of ['local-origin-x','local-origin-y','local-origin-step']) $(id).disabled=Boolean(!supportsPosition||busy||active);
    $('local-origin-zero').disabled=Boolean(!supportsPosition||!selectedDevice||busy||active||unsavedScale);
    $('local-origin-move').disabled=!(canMove&&validTarget(x,y)&&pendingOffset);
    $('local-origin-return').disabled=!(canMove&&(settings.origin_x_mm||settings.origin_y_mm));
    const step=Number($('local-origin-step').value);
    for(const [name,dx,dy] of [['left',-step,0],['right',step,0],['up',0,-step],['down',0,step]]) {
      $(`local-origin-${name}`).disabled=!(canMove&&validTarget(settings.origin_x_mm+dx,settings.origin_y_mm+dy));
    }
    let originNote=!local ? 'Open the local studio to move the pen.'
      : !state ? connectionError || 'Connecting to the local helper…'
      : !supportsPosition ? 'The running helper needs a restart for offsets. After any current job finishes, press Control-C in its Terminal window, then reopen Open Photo Ink. Opening the launcher alone reuses the old helper.'
      : !state.driver ? 'Install the AxiDraw driver to enable pen movement.'
      : !usb ? 'Connect your AxiDraw by USB and switch on its power to enable pen movement.'
      : !selectedDevice ? 'Choose your AxiDraw in USB device above before setting zero or moving.'
      : busy ? (state?.operation==='position' ? 'Moving the raised pen to the starting offset…' : 'Wait for the current operation to finish before changing the starting point.')
      : active ? `Job starting offset: X ${job.machine.origin_x_mm ?? 0} mm, Y ${job.machine.origin_y_mm ?? 0} mm. Finish or clear this job before changing its starting point. Return home returns to this offset.`
      : unsavedScale ? 'Save the distance calibration below before setting zero or moving.'
      : positionInvalid ? 'Position reference lost or setup changed. Place the carriage at machine home, then set zero.'
      : !known ? 'First place the carriage at machine home, then click “Carriage is at home — set zero” below to enable Move and the nudge arrows.'
      : `Applied starting offset: X ${position.x_mm} mm, Y ${position.y_mm} mm. Available page area: ${(limits[0]-position.x_mm).toFixed(1)} × ${(limits[1]-position.y_mm).toFixed(1)} mm.`;
    const alignmentMismatch=Boolean(alignment&&(Math.abs((alignment.origin_x_mm??0)-settings.origin_x_mm)>1e-6||Math.abs((alignment.origin_y_mm??0)-settings.origin_y_mm)>1e-6));
    let pageOverflow=false;
    if(!active&&readySource()) {
      try {
        const source=$('local-source').value;
        const svg=source==='drawing'?getDrawing().svg:source==='test'?testSvg:
          ({selection:selectionDrawing,text:textDrawing,guide,imported}[source]).passes[0].svg;
        // A status poll needs page dimensions, not rebuilt SVGs for every color pass.
        if(svg!==pageSvg) {
          const doc=new DOMParser().parseFromString(svg,'image/svg+xml');
          pageDimensions=['width','height'].map(k=>parseFloat(doc.documentElement.getAttribute(k))).sort((a,b)=>b-a);
          pageSvg=svg;
        }
        const origin=alignment||settings;
        pageOverflow=pageDimensions[0]+(origin.origin_x_mm??0)>limits[0]+.01||pageDimensions[1]+(origin.origin_y_mm??0)>limits[1]+.01;
      } catch { /* The existing preparation error explains unavailable artwork. */ }
    }
    if(canMove&&!validTarget(x,y)) originNote+=` Enter X from 0 to less than ${limits[0]} mm and Y from 0 to less than ${limits[1]} mm.`;
    else if(canMove&&alignmentMismatch) originNote+=` Move to the saved drawing’s offset: X ${alignment.origin_x_mm??0} mm, Y ${alignment.origin_y_mm??0} mm.`;
    else if(canMove&&pendingOffset) originNote+=' Click Move pen to offset to apply the entered coordinates.';
    if(!active&&pageOverflow) originNote+=' The page does not fit here. Reduce the offset or choose a smaller paper size.';
    $('local-origin-note').textContent=originNote;
    for (const id of ['local-origin-zero','local-origin-move','local-origin-return','local-origin-left','local-origin-right','local-origin-up','local-origin-down']) {
      $(id).title=$(id).disabled ? originNote : '';
    }
    $('local-save-scale').disabled=Boolean(!usb || busy || active || alignment || (position&&(!position.known||position.model!==settings.model)) || position?.x_mm || position?.y_mm || !Number.isFinite(scale) || scale<.5 || scale>2);
    $('local-scale-note').textContent=active ? `This job uses ${$('local-distance-scale').value}% distance calibration. Settings are fixed until it finishes or is cleared.` : alignment ? `Selected lines keep the original job's model, USB device, and ${$('local-distance-scale').value}% distance calibration for alignment.` : unsavedScale ? 'Save this calibration before estimating or sending a new job.' : `Saved distance calibration: ${Number((savedScale*100).toFixed(2))}%. SVG page dimensions stay unchanged.`;
    $('local-swap-pen').disabled=Boolean(busy || active);
    $('local-estimate').disabled=Boolean(!state?.driver || busy || active || unsavedScale || pendingOffset || pageOverflow || !readySource());
    $('local-send').disabled=Boolean(!usb || busy || active || unsavedScale || positionInvalid || pendingOffset || alignmentMismatch || pageOverflow || !readySource());
    // Say why Send is unavailable next to the button, instead of only in sections further up.
    const source=$('local-source').value, count=importedPasses().length;
    const blocked=!local || !state ? '' : !state.driver ? 'Send is unavailable: install the AxiDraw driver.'
      : !usb ? 'Send is unavailable: connect the AxiDraw by USB and switch it on.'
      : busy || active ? ''
      : !readySource() ? (source==='imported' ? (count>4 ? 'Send is unavailable: untick layers until at most four are ticked.' : 'Send is unavailable: tick at least one layer.')
        : source==='drawing' ? 'Send is unavailable: there is no up-to-date drawing. Update the drawing, or choose another drawing to send.'
        : 'Send is unavailable: prepare this drawing again, then use it in the local plotter.')
      : unsavedScale ? 'Send is unavailable: save the distance calibration, or set it back to the saved value.'
      : positionInvalid ? 'Send is unavailable: put the carriage at machine home and click “Carriage is at home — set zero” under Drawing starting point.'
      : pendingOffset ? 'Send is unavailable: the starting X/Y you entered is not applied. Click Move pen to offset, or enter the applied values again.'
      : alignmentMismatch ? 'Send is unavailable: move to the saved drawing’s starting offset first.'
      : pageOverflow ? 'Send is unavailable: the page does not fit the machine at this starting offset. Check the AxiDraw model, or reduce the offset.' : '';
    $('local-blocked').textContent=blocked;$('local-blocked').hidden=!blocked;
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
    $('local-estimation').textContent=estimate ? `Last estimate: ${estimate.title} on ${estimate.model} · ${formatEstimate(estimate.seconds)} of machine time. Pen-change time is extra. Re-estimate after editing settings.` : state?.operation==='estimate' ? 'Simulating the pen passes… No hardware movement.' : 'Estimate simulates the selected drawing without moving the machine.';
  }
  async function refresh() {
    if (!local) return;
    try {
      const response=await fetch('./api/state',{cache:'no-store'});
      if (!response.ok) throw new Error('The local helper is unavailable. Restart the studio launcher.');
      state=await response.json();token=state.token;connectionError='';paint();
    } catch (e) {state=null;connectionError=e.message;paint();}
    clearTimeout(timer);timer=setTimeout(refresh,state?.busy ? 600 : 2500);
  }
  async function action(name,data={}) {
    if (!local || !token || sending) return;
    sending=true;error='';paint();
    try {
      // Static assets can refresh while an older helper finishes an existing job.
      if (!state?.positions && data.machine) {
        const {origin_x_mm,origin_y_mm,...legacy}=data.machine;
        data={...data,machine:legacy};
      }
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
  $('local-origin-zero').addEventListener('click',()=>action('position-zero',{machine:{...machine(),origin_x_mm:0,origin_y_mm:0},at_home:true}));
  function moveOrigin(x,y) {
    $('local-origin-x').value=x;$('local-origin-y').value=y;
    return action('position',{machine:machine(),x_mm:x,y_mm:y,revision:state?.positions?.[selectedPort()]?.revision});
  }
  $('local-origin-move').addEventListener('click',()=>moveOrigin($('local-origin-x').valueAsNumber,$('local-origin-y').valueAsNumber));
  $('local-origin-return').addEventListener('click',()=>moveOrigin(0,0));
  for(const [name,dx,dy] of [['left',-1,0],['right',1,0],['up',0,-1],['down',0,1]]) {
    $(`local-origin-${name}`).addEventListener('click',()=>{
      const step=Number($('local-origin-step').value),current=machine();
      moveOrigin(Number((current.origin_x_mm+dx*step).toFixed(3)),Number((current.origin_y_mm+dy*step).toFixed(3)));
    });
  }
  for(const id of ['local-origin-x','local-origin-y','local-origin-step']) $(id).addEventListener('input',paint);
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
  function renderImported() {
    const list=$('local-imported-passes');list.replaceChildren();
    for (const [index,pass] of imported.passes.entries()) {
      const item=document.createElement('li'), label=document.createElement('label'), check=document.createElement('input'), color=document.createElement('input'), text=document.createElement('div');
      check.type='checkbox';check.checked=pass.include;check.setAttribute('aria-label',`Plot layer ${pass.name}`);
      check.addEventListener('change',()=>{pass.include=check.checked;renderPreview();paint();});
      color.type='color';color.value=pass.color;color.title='Pen color shown when the studio asks you to change pens';
      color.addEventListener('input',()=>{pass.color=color.value;syncPreview();});
      const name=document.createElement('strong'), detail=document.createElement('small');
      name.textContent=`${index+1}. ${pass.name}`;detail.textContent=`${pass.marks.toLocaleString()} ${pass.marks===1 ? 'path' : 'paths'}`;
      text.append(name,detail);label.append(check,text);item.append(label,color);list.append(item);
    }
    $('local-imported-warnings').replaceChildren(...imported.warnings.map(message=>{const item=document.createElement('li');item.textContent=message;return item;}));
    renderPreview();
  }
  function renderPreview() {
    if (importedPreview) URL.revokeObjectURL(importedPreview);
    const passes=importedPasses();
    importedPreview=passes.length ? URL.createObjectURL(new Blob([combinePassSvgs(passes.map(pass=>pass.svg))],{type:'image/svg+xml'})) : null;
  }
  return {drawingChanged:paint,useImported(drawing){
    imported={...drawing,passes:drawing.passes.map((pass,index)=>({...pass,include:index<4}))};
    if (drawing.passes.length>4) imported.warnings=[...drawing.warnings,`Only the first four layers are ticked. Plot the others as a second job.`];
    renderImported();
    $('local-source').querySelector('[value="imported"]').hidden=false;
    $('local-source').value='imported';$('local-test-note').hidden=true;
    setStage('plot');paint();$('local-panel').scrollIntoView({block:'start'});
  },selectionChanged(){selectionDrawing=null;paint();},async getSavedJob(project=true){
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

/* Local controls use this page's origin only. Public Pages never contacts USB. */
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
  let state, token, sending=false, guide, timer, error='';
  const local = Boolean(document.querySelector('meta[name="photo-ink-local"]'));
  $('local-setup').hidden = local;
  $('local-controls').hidden = !local;

  function machine() {
    return {model:$('machine-model').value,port:$('local-port').value || null,
      speed_pendown:Number($('local-speed-down').value),speed_penup:Number($('local-speed-up').value),
      pen_pos_up:Number($('local-pen-up').value),pen_pos_down:Number($('local-pen-down').value)};
  }
  function readySource() {
    return $('local-source').value === 'test' || ($('local-source').value === 'guide' ? Boolean(guide) : Boolean(getDrawing()));
  }
  function payload() {
    if ($('local-source').value === 'test') return {title:'20 mm machine test',machine:machine(),passes:[{name:'Test pen',color:'#000000',svg:testSvg}]};
    if ($('local-source').value === 'guide' && guide) return {...guide,machine:machine()};
    const drawing = getDrawing();
    if (!drawing) throw new Error('Update the drawing before sending it.');
    return {title:drawing.title,machine:machine(),passes:drawing.plan.passes.map(p=>({name:p.name,color:p.color,svg:splitPenSvg(drawing.svg,p.name)}))};
  }
  function paint() {
    const job=state?.current, busy=sending || state?.busy, active=job && activeStates.includes(job.status);
    const usb=Boolean(state?.driver && state.ports.length);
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
    for (const id of ['local-port','local-speed-down','local-speed-up','local-pen-up','local-pen-down','local-source']) $(id).disabled=Boolean(busy || active);
    $('machine-model').disabled=Boolean(busy || active);
    if (active) {
      $('machine-model').value=job.machine.model;
      $('local-port').value=job.machine.port || '';
      for (const [id,key] of [['local-speed-down','speed_pendown'],['local-speed-up','speed_penup'],['local-pen-up','pen_pos_up'],['local-pen-down','pen_pos_down']]) $(id).value=job.machine[key];
    }
    $('local-estimate').disabled=Boolean(!state?.driver || busy || active || !readySource());
    $('local-send').disabled=Boolean(!usb || busy || active || !readySource());
    $('local-raise').disabled=$('local-lower').disabled=Boolean(!usb || busy || active);
    $('placement-send').disabled=Boolean(!usb || busy || active);
    $('local-job').hidden=!job;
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
  for (const name of ['start','pause','resume','home','clear']) $(`local-${name}`).addEventListener('click',()=>action(name,{id:state?.current?.id,index:state?.current?.index}));
  $('local-source').addEventListener('change',()=>{
    $('local-test-note').hidden=$('local-source').value!=='test';
    paint();
  });
  for (const id of ['machine-model','local-port','local-speed-down','local-speed-up','local-pen-up','local-pen-down']) $(id).addEventListener('change',paint);
  paint();
  if (local) refresh();
  return {drawingChanged:paint,useGuide(svg,model){
    guide={title:`${model} paper placement guide`,passes:[{name:'Guide pen',color:'#000000',svg}]};
    $('machine-model').value=model;
    $('local-source').querySelector('[value="guide"]').hidden=false;
    $('local-source').value='guide';$('local-test-note').hidden=true;
    setStage('plot');paint();
    $('local-panel').scrollIntoView({block:'start'});
  }};
}

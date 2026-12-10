import {setupPaperGuides} from './paper-guides.js';
import {setupLocalPlotter,splitPenSvg} from './local-plotter.js';
import {setupTextWriter} from './text-writer.js';
import {setupLineSelector} from './line-selector.js';
import {importSvg} from './svg-import.js';
const $ = id => document.getElementById(id);
const meta = {
  bitmap: {name:'Trace bitmap', tip:'Brightness cutoff · Potrace. Turn the original black ink into filled shapes with smooth curves, as in Inkscape. Raise the cutoff to include lighter pixels. Set Speckles to 0 to keep tiny marks. Choose Pen paths to see the boundaries the pen will draw.', icon:'<path d="M3 19C3 8 8 3 12 6s-6 10-1 12 8-4 10-12Z" fill="currentColor"/>'},
  trace: {name:'Centerline trace', tip:'Follow each ink stroke once. Keep original black lines preserves small marks and gaps at the source resolution. Ink cutoff selects which pixels count as ink. For Inkscape Brightness cutoff, choose Trace bitmap.', icon:'<path d="M3 19C3 8 8 3 12 6s-6 10-1 12 8-4 10-12"/><path d="m17 5 4 1 1 4"/>'},
  points: {name:'Stippling', tip:'Raise Dot density or reduce Dot spacing for stronger ink coverage. Density above 1 adds dots while preserving tonal differences. Detailed starts denser; Dot size controls their printed diameter.', icon:'<g fill="currentColor" stroke="none"><circle cx="5" cy="7" r="1"/><circle cx="11" cy="4" r="1"/><circle cx="18" cy="6" r="1"/><circle cx="7" cy="13" r="1"/><circle cx="14" cy="10" r="1"/><circle cx="20" cy="14" r="1"/><circle cx="4" cy="19" r="1"/><circle cx="12" cy="19" r="1"/><circle cx="17" cy="20" r="1"/></g>'},
  voronoi: {name:'Voronoi stippling', tip:'Raise Dot count for stronger ink coverage, up to 100,000. Detailed starts at 40,000 dots. Relaxation steps refine placement; Dot size controls printed diameter.', icon:'<path d="m2 8 7-5 8 2 5 7-5 9-9-1-6-6ZM9 3l2 9-3 8m3-8 11 0"/><g fill="currentColor" stroke="none"><circle cx="6" cy="11" r="1.2"/><circle cx="15" cy="8" r="1.2"/><circle cx="15" cy="17" r="1.2"/></g>'},
  topo: {name:'Contours', tip:'Follow the light with nested, topographic lines.', icon:'<path d="M3 15C0 7 11 1 17 4s6 10 2 15S6 24 3 15Z"/><path d="M7 14c-2-5 5-9 9-6s3 7 0 10-7 1-9-4Z"/><path d="M11 13c-1-2 2-4 4-2s0 5-2 4-2-1-2-2Z"/>'},
  ridges: {name:'Ridgelines', tip:'Stack simple lines into a landscape of light and shadow.', icon:'<path d="M2 19h4l5-8 4 5 3-2 4 5M2 14h4l5-8 4 5 3-2 4 5M2 9h4l5-8 4 5 3-2 4 5"/>'},
  terrain3d: {name:'3D terrain', tip:'Turn tones into an angled landscape or a miniature city.', icon:'<path d="m2 16 10 6 10-6-10-6ZM5 16V9l4-2v11M9 10l5-3v12M14 7V2l4 2v14M18 9l4 2v5"/>'},
  hatch: {name:'Hatching', tip:'Build shadows with layers of fine, crossing strokes.', icon:'<path d="m2 8 6-6M2 15 13-13M3 21 18-18M10 22 12-12M17 22l5-5M4 3l17 17M2 8l14 14M10 2l12 12"/>'},
  mosaic: {name:'Mosaic', tip:'Square tile outlines grow with your photo’s tones. Reduce Tile spacing for more detail and adjust Tile gap for white space. Each tile uses one ink; the pen draws its outline.', icon:'<rect x="2" y="2" width="8" height="8"/><rect x="15" y="4" width="5" height="5"/><rect x="4" y="15" width="5" height="5"/><rect x="13" y="13" width="9" height="9"/>'},
  circles: {name:'Circle halftone', tip:'Small circles grow and overlap to reveal your image.', icon:'<circle cx="6" cy="6" r="4"/><circle cx="17" cy="6" r="3"/><circle cx="6" cy="17" r="3"/><circle cx="17" cy="17" r="5"/>'},
  channels: {name:'Outlines', tip:'Trace the edges, silhouettes, and textures of your subject.', icon:'<path d="M3 21c-3-7 4-6 2-11S14 1 18 4s-1 6 2 9 2 10-5 9-7-7-8-3M8 16c-3-6 7-11 7-6s4 7 1 8-5-5-8-2Z"/>'},
  scribble: {name:'Scribble', tip:'A loose tangle of looping lines, guided by your photo.', icon:'<path d="M2 18c6-18 17-17 13-7S1 23 5 13s18-7 13 3S7 22 10 11s15-7 11 4"/>'},
};
let definitions, values = {}, presets = {}, method = 'points';
const extras = {
  bitmap:{output:'filled',optimize_curves:true,invert:false},
  trace:{polarity:'dark',mode:'centerline',preserve:true},
  points:{property:'auto'}, voronoi:{property:'auto'}, circles:{property:'darkness',grid:'staggered'}, scribble:{property:'darkness'},
  mosaic:{property:'darkness'},
  terrain3d:{style:'landscape',property:'brightness',hidden_lines:true,show_base:true}, ridges:{invert:'auto'},
};
const tracing = {feature:'auto',layout:'auto',direction:'auto'};
const palette = ['#94a3b8','#0f766e','#d97706','#7c3aed'];
const visible = [true,true,true,true];
let pointSize = .45, penSize = .3;
let worker, ready = false, busy = false, exporting = false, pending = false;
let sequence = 0, revision = 0, renderedRevision = -1, active, lastResult;
let imageBuffer, sourceVersion = 0, sentSourceVersion = -1, sourceName = 'photo';
let sourceURL, resultURL, pinnedURL, renderTimer, toastTimer, currentView = 'drawing', importedView = null, savedCaption = null;
let localPlotter;

function setStage(stage) {
  document.body.dataset.stage=stage;
  for (const button of document.querySelectorAll('[data-stage]')) {
    const selected = button.dataset.stage === stage;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-pressed', String(selected));
  }
  for (const panel of document.querySelectorAll('[data-panels]')) panel.hidden = !panel.dataset.panels.split(' ').includes(stage);
  showImportedPreview();
  $('inspector-title').textContent = {source:'Photo & page', generate:'Drawing & pens', plot:'Plot & export'}[stage];
  $('workflow-note').textContent = {source:'Choose a photo and set up your page.', generate:'Find a style, then refine your marks.', plot:'Review each pen pass before it reaches paper.'}[stage];
  setZoom();
}

function updatePlotPlan() {
  const valid = lastResult && renderedRevision === revision && lastResult.marks > 0;
  const plan = valid ? lastResult.plot_plan : null;
  $('plan-message').textContent = valid ? `${plan.passes.length} pen ${plan.passes.length === 1 ? 'pass' : 'passes'}. Load the first pen. After each job reports “completed”, wait for the raised pen to stop, then change it and start the next pass. Keep the paper fixed.` : 'Generate an up-to-date drawing to review its pen passes.';
  $('plan-marks').textContent = plan ? plan.marks.toLocaleString() : '—';
  $('plan-passes').textContent = plan ? plan.passes.length : '—';
  $('plan-draw').textContent = plan ? (plan.draw_mm / 1000).toFixed(2) + ' m' : '—';
  $('plan-travel').textContent = plan ? (plan.travel_mm / 1000).toFixed(2) + ' m' : '—';
  $('pen-passes').replaceChildren();
  for (const [index, pass] of (plan?.passes || []).entries()) {
    const item = document.createElement('li'), swatch = document.createElement('i'), detail = document.createElement('div'), label = document.createElement('strong'), note = document.createElement('small'), button = document.createElement('button');
    swatch.style.background = pass.color;
    label.textContent = `${index + 1}. ${pass.name} · ${pass.color.toUpperCase()}`;
    note.textContent = `${pass.marks.toLocaleString()} marks · ${index === 0 ? 'Load this pen first' : 'Change pen after the previous pass completes'}`;
    button.textContent = 'SVG'; button.className = 'download'; button.setAttribute('aria-label',`Download pen ${index + 1}: ${pass.name}`);
    button.addEventListener('click',()=>exportPen(pass));
    detail.append(label,note);item.append(swatch,detail,button);$('pen-passes').append(item);
  }
  const model = $('machine-model').value;
  const dimensions = valid ? [lastResult.width_mm, lastResult.height_mm].sort((a,b)=>a-b) : null;
  const limits = model === 'A4' ? [218,300] : [297,430];
  $('machine-fit').textContent = dimensions ? (dimensions.every((n,i)=>n <= limits[i]+0.01) ? `Page fits the nominal ${model} area. Place its long edge along the machine’s long axis, using the matching placement guide.` : `This page exceeds the ${model} area. Use a smaller paper size or the larger machine.`) : `Nominal ${model} area: ${limits[1]} × ${limits[0]} mm.`;
  $('estimate-command').textContent = `python axidraw_job.py estimate ${valid ? downloadStem() : 'drawing'}.svg --model ${model}`;
  $('pen-command').textContent = `python axidraw_job.py plot ${plan?.passes[0]?.file || 'layers/01_ink.svg'} --model ${model}`;
  $('combined-note').hidden = !plan || plan.passes.length < 2;
  localPlotter?.drawingChanged();
}

function exportPen(pass) {
  if (!lastResult || renderedRevision !== revision || busy || exporting) return;
  download(new Blob([splitPenSvg(lastResult.svg,pass.name)],{type:'image/svg+xml'}),pass.file.split('/').pop());
}

function svgIcon(markup) { return `<svg viewBox="0 0 24 24" aria-hidden="true">${markup}</svg>`; }
function status(message, spinning=false, error=false) {
  $('status-message').textContent = message;
  $('status-spinner').hidden = !spinning;
  $('engine-status').classList.toggle('error', error);
}
function toast(message) {
  $('toast').textContent = message; $('toast').hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => {$('toast').hidden = true;}, 3500);
}
function setDownloads(enabled) {
  for (const button of document.querySelectorAll('.download')) button.disabled = !enabled;
  $('pin').disabled = !enabled;
}
function badge(text, processing=false) {
  $('canvas-badge').textContent = text;
  $('canvas-badge').classList.toggle('busy', processing);
}
function updateRenderButton() {
  $('render').disabled = !ready || busy || exporting || !imageBuffer;
  $('render').textContent = !ready ? 'Preparing studio…' : !imageBuffer ? 'Choose a photo first' : busy ? 'Drawing…' : exporting ? 'Preparing download…' : 'Update drawing';
}
function markDirty() {
  revision++; setDownloads(false);
  updatePlotPlan();
  if (!imageBuffer) {
    badge('Choose a photo');
    if (ready) status('Choose a photo to begin. Everything runs on your device.');
    return;
  }
  badge('Settings changed');
  if (!busy && ready) status('Settings changed. Update the drawing to download.');
  if ($('auto-update').checked) scheduleRender();
}
function scheduleRender() {
  pending = true; clearTimeout(renderTimer);
  renderTimer = setTimeout(runRender, 250);
}
function snapshot() {
  return {
    method, source_name:sourceName, working_size:$('resolution').value==='original'?'original':Number($('resolution').value),
    parameters:{...values[method], ...extras[method], downsample:method==='trace'?1:Number($('downsample').value)},
    adjustments:{brightness:Number($('brightness').value),contrast:Number($('contrast').value),invert:$('invert').checked},
    tracing:{...tracing},
    colors:{mode:$('color-mode').value,source:$('layer-source').value,threshold:Number($('layer-cutoff').value),
      n_layers:Number($('layer-count').value),colors:[...palette],visible:[...visible],ink:$('ink-color').value},
    page:{paper:$('paper').value,orientation:$('orientation').value,margin:Number($('margin').value),stroke_mm:Number($('stroke').value)},
  };
}
function runRender() {
  clearTimeout(renderTimer);
  if (!imageBuffer) { pending = false; return; }
  if (!ready || busy || exporting) { pending = true; return; }
  pending = false; busy = true;
  active = {id:++sequence,revision,settings:snapshot()};
  const message = {type:'render',id:active.id,settings:active.settings};
  const transfer = [];
  if (sentSourceVersion !== sourceVersion) {
    message.image = imageBuffer.slice(0); transfer.push(message.image);
    sentSourceVersion = sourceVersion;
  }
  setDownloads(false); updateRenderButton(); badge('Drawing…', true);
  status('Making your drawing, right here in your browser…', true);
  worker.postMessage(message, transfer);
}
function showResult(result) {
  lastResult = result; renderedRevision = active.revision;
  if (resultURL) URL.revokeObjectURL(resultURL);
  resultURL = URL.createObjectURL(new Blob([result.svg], {type:'image/svg+xml'}));
  $('drawing-image').src = resultURL;
  $('drawing-image').alt = `${meta[active.settings.method].name} drawing of ${active.settings.source_name}`;
  setView(currentView);
  $('paper-preview').style.aspectRatio = `${result.width_mm}/${result.height_mm}`;
  $('page-dimensions').textContent = `${active.settings.page.paper.toUpperCase()} · ${result.width_mm} × ${result.height_mm} mm`;
  setZoom();updatePlotPlan();
  const dots = ['points','voronoi'].includes(active.settings.method);
  $('drawing-stats').textContent = `${result.marks.toLocaleString()} ${dots ? 'dots' : 'strokes'} · ${active.settings.page.paper.toUpperCase()} · ${active.settings.page.stroke_mm.toFixed(2)} mm ${dots ? 'dots' : 'pen'}`;
  $('canvas-label').textContent = `${meta[active.settings.method].name.toUpperCase()} / ${active.settings.source_name.toUpperCase()}`;
  $('layer-legend').replaceChildren();
  for (const layer of result.layers) {
    const item = document.createElement('span'), swatch = document.createElement('i');
    swatch.style.background = layer.color;
    item.append(swatch, document.createTextNode(`${layer.name} · ${layer.count.toLocaleString()}`));
    $('layer-legend').append(item);
  }
  badge(result.marks ? 'Your drawing' : 'No marks');
  status(result.marks ? `Ready in ${result.seconds.toFixed(1)}s · ${result.working_dimensions.join(' × ')} working pixels · Your photo stays on this device.` : active.settings.method==='bitmap' ? 'No ink at these settings. Raise Brightness cutoff or reduce Speckles.' : 'No marks at these settings. Enable a color layer, lower the cutoff, or try a different image property.');
  setDownloads(result.marks > 0);
  if(savedCaption){savedCaption=null;showImportedPreview();}
}
function startEngine() {
  if (worker) worker.terminate();
  ready = false; busy = false; exporting = false; sentSourceVersion = -1;
  $('retry').hidden = true; setDownloads(false); updateRenderButton();
  worker = new Worker('./engine.js');
  worker.onerror = () => engineFailed('The drawing tools could not start. Check your connection and retry.');
  worker.onmessage = ({data}) => {
    if (data.type === 'loading') status(data.message, true);
    if (data.type === 'ready') {
      ready = true; updateRenderButton();
      status(imageBuffer ? 'Drawing tools ready. Everything runs on your device.' : 'Drawing tools ready. Choose a photo to begin.');
      if (imageBuffer) runRender();
    }
    if (data.type === 'fatal') engineFailed(data.message);
    if (data.type === 'result' && data.id === active?.id) {
      busy = false;
      if (active.revision === revision) showResult(data.result);
      else { badge('Previous drawing'); status('Settings changed. Updating the preview…'); }
      updateRenderButton();
      if (pending && $('auto-update').checked) runRender();
      else if (active.revision !== revision) status('Settings changed. Click Update drawing when you are ready.');
    }
    if (data.type === 'error') {
      busy = false; exporting = false; pending = false;
      badge('Needs an update'); status(data.message || 'Could not make that drawing. Try less detail.', false, true);
      setDownloads(false); updateRenderButton();
    }
    if (data.type === 'exported') {
      exporting = false;
      const binary = atob(data.content), bytes = new Uint8Array(binary.length);
      for (let i=0;i<binary.length;i++) bytes[i]=binary.charCodeAt(i);
      download(new Blob([bytes], {type:data.kind === 'png' ? 'image/png' : 'application/zip'}), `${downloadStem()}.${data.kind}`);
      updateRenderButton();
      if (renderedRevision === revision) {setDownloads(true); status('Your files are ready. Keep experimenting.');}
      if (pending && $('auto-update').checked) runRender();
    }
  };
}
function engineFailed(message) {
  ready = false; busy = false; exporting = false;
  status(message, false, true); $('retry').hidden = false;
  badge('Tools unavailable'); updateRenderButton(); setDownloads(false);
}
function downloadStem() {
  return `${(lastResult?.settings.source_name || 'photo').replace(/\.[^.]+$/, '').replace(/[^a-z0-9_-]+/gi,'-').slice(0,80)}-${lastResult?.settings.method || method}`;
}
function download(blob, name) {
  const url = URL.createObjectURL(blob), anchor = document.createElement('a');
  anchor.href = url; anchor.download = name; document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
function exportFile(kind) {
  if (!lastResult || renderedRevision !== revision || busy || exporting) return;
  if (kind === 'svg') { download(new Blob([lastResult.svg], {type:'image/svg+xml'}), downloadStem()+'.svg'); return; }
  exporting = true; setDownloads(false); updateRenderButton();
  status(kind === 'zip' ? 'Preparing SVG, PNG, settings, and color layers…' : 'Preparing your high-resolution PNG…', true);
  worker.postMessage({type:'export',kind,id:++sequence});
}
function formatNumber(value, step) {
  return Number.isInteger(step) ? String(value) : Number(value).toFixed(step < .1 ? 2 : 1);
}
function makeSelect(labelText, key, options, value, callback) {
  const label = document.createElement('label'); label.className = 'field';
  label.append(document.createTextNode(labelText));
  const select = document.createElement('select'); select.id = 'option-'+key;
  for (const [name,val] of options) {const option = document.createElement('option'); option.textContent=name;option.value=String(val);select.append(option);}
  select.value=String(value);
  select.addEventListener('change',()=>callback(select.value));
  label.append(select); $('special-controls').append(label);
}
function specialControls() {
  $('special-controls').replaceChildren();
  if (method === 'bitmap') {
    makeSelect('Trace output','output',[['Filled ink · Inkscape result','filled'],['Pen paths · shape boundaries','paths']],extras.bitmap.output,value=>{extras.bitmap.output=value;traceControls();markDirty();});
    for (const [key,labelText] of [['optimize_curves','Optimize curves'],['invert','Invert bitmap']]) {
      const label=document.createElement('label');label.className='check-row';
      const check=document.createElement('input');check.type='checkbox';check.id='bitmap-'+key;check.checked=extras.bitmap[key];
      check.addEventListener('change',()=>{extras.bitmap[key]=check.checked;markDirty();});
      label.append(check,document.createTextNode(labelText));$('special-controls').append(label);
    }
  }
  if (method === 'trace') {
    makeSelect('Trace mode','mode',[['Centerline · pen strokes','centerline'],['Outline · ink shapes','outline']],extras.trace.mode,value=>{extras.trace.mode=value;markDirty();});
    makeSelect('Trace ink','polarity',[['Automatic','auto'],['Dark ink on light paper','dark'],['Light ink on dark paper','bright']],extras.trace.polarity,value=>{extras.trace.polarity=value;markDirty();});
    if (extras.trace.preserve) {$('option-polarity').value='dark';$('option-polarity').disabled=true;}
  }
  const properties = [['Darkness','darkness'],['Brightness','brightness'],['Edge strength','edges'],['Color saturation','saturation']];
  if (['points','voronoi','mosaic','circles','scribble','terrain3d'].includes(method)) {
    const label = {points:'Dots from',voronoi:'Dots from',mosaic:'Size from',circles:'Size from',scribble:'Shade from',terrain3d:'Height from'}[method];
    makeSelect(label,'property',['points','voronoi'].includes(method) ? [['Automatic','auto'],...properties] : properties,extras[method].property,value=>{extras[method].property=value;markDirty();});
  }
  if (method === 'circles') makeSelect('Circle grid','grid',[['Staggered','staggered'],['Square','square']],extras.circles.grid,value=>{extras.circles.grid=value;markDirty();});
  if (method === 'terrain3d') {
    makeSelect('3D style','style',[['Landscape','landscape'],['City skyline','city']],extras.terrain3d.style,value=>{extras.terrain3d.style=value;renderParameters();markDirty();});
    for (const [key,id,text] of [['hidden_lines','hide-lines','Hide lines behind surfaces'],['show_base','show-base','Show rectangular frame']]) {
      const label=document.createElement('label');label.className='check-row';
      const check=document.createElement('input');check.type='checkbox';check.id=id;check.checked=extras.terrain3d[key];
      check.addEventListener('change',()=>{extras.terrain3d[key]=check.checked;markDirty();});
      label.append(check,document.createTextNode(text));$('special-controls').append(label);
    }
  }
  if (['channels','ridges'].includes(method)) {
    makeSelect('Trace','feature',[['Automatic','auto'],['Bright subject','bright'],['Dark subject','dark'],['Turquoise / blue','turquoise']],tracing.feature,value=>{tracing.feature=value;markDirty();});
    makeSelect('Image layout','layout',[['Automatic','auto'],['Subject','subject'],['Texture','texture']],tracing.layout,value=>{tracing.layout=value;markDirty();});
    if (method === 'channels') makeSelect('Texture direction','direction',[['Automatic','auto'],['None','none'],['Vertical','vertical'],['Horizontal','horizontal']],tracing.direction,value=>{tracing.direction=value;markDirty();});
    if (method === 'ridges') makeSelect('Relief type','invert',[['Automatic','auto'],['Peaks','false'],['Valleys','true']],extras.ridges.invert,value=>{extras.ridges.invert=value==='auto'?'auto':value==='true';markDirty();});
  }
}
function renderParameters() {
  $('parameters').replaceChildren();
  for (const [name,spec] of Object.entries(definitions[method].params)) {
    if (name==='street_gap' && extras.terrain3d.style!=='city') continue;
    const [title,,low,high,step=1] = spec;
    const locked=method==='trace'&&extras.trace.preserve&&name!=='threshold';
    const value=locked?0:values[method][name];
    const label=document.createElement('label');label.className='slider-field';
    const row=document.createElement('span');row.append(document.createTextNode(title));
    const output=document.createElement('output');output.textContent=formatNumber(value,step);row.append(output);
    const input=document.createElement('input');input.type='range';input.min=low;input.max=high;input.step=step;input.value=value;input.id='param-'+name;input.disabled=locked;
    input.addEventListener('input',()=>{output.textContent=formatNumber(input.value,step);});
    input.addEventListener('change',()=>{values[method][name]=Number(input.value);presets[method]='Custom';updatePreset();markDirty();});
    label.append(row,input);$('parameters').append(label);
  }
}
function updatePreset() {
  const preserved=method==='trace'&&extras.trace.preserve;
  $('preset-label').textContent=preserved?'Original lines':presets[method];
  for (const button of document.querySelectorAll('[data-preset]')) {
    button.disabled=preserved;
    button.title=preserved?'Turn off Keep original black lines to use cleanup presets.':'';
    const selected=!preserved&&button.dataset.preset===presets[method];button.classList.toggle('selected',selected);button.setAttribute('aria-pressed',String(selected));
  }
}
function traceControls() {
  const preserve=method==='bitmap'||(method==='trace'&&extras.trace.preserve);
  $('trace-preserve-row').hidden=method!=='trace';
  $('trace-preserve').checked=extras.trace.preserve;
  $('trace-preserve-note').hidden=!preserve;
  $('trace-preserve-note').textContent=method==='bitmap'
    ? 'Original resolution · Brightness cutoff. Filled ink keeps the traced silhouette. The pen follows its boundaries; solid areas are not automatically filled.'
    : 'Original resolution · no cleanup or photo adjustments. Pen width controls the printed thickness.';
  for (const [id,value] of Object.entries({resolution:'original',brightness:'1',contrast:'1',invert:false,'color-mode':'single','ink-color':'#000000'})) {
    const control=$(id), property=control.type==='checkbox'?'checked':'value';
    if (preserve) {
      if (!('tracePrevious' in control.dataset)) control.dataset.tracePrevious=JSON.stringify(control[property]);
      control[property]=value;
    } else if ('tracePrevious' in control.dataset) {
      control[property]=JSON.parse(control.dataset.tracePrevious);delete control.dataset.tracePrevious;
    }
    control.disabled=preserve;
  }
  document.querySelector('#resolution option[value="original"]').hidden=!preserve;
  for (const id of ['brightness','contrast']) $(id+'-out').textContent=Number($(id).value).toFixed(2);
  $('downsample').disabled=['trace','bitmap'].includes(method);
  $('downsample').title=['trace','bitmap'].includes(method)?'Tracing uses every pixel at its selected resolution.':'';
  $('stroke').disabled=method==='bitmap'&&extras.bitmap.output==='filled';
  $('stroke').title=$('stroke').disabled?'Filled ink preserves the traced shape. Choose Pen paths to preview the pen width.':'';
  renderColorControls();
}
function switchMethod(key) {
  method=key;
  traceControls();
  for (const card of document.querySelectorAll('.method-card')) {const selected=card.dataset.method===key;card.classList.toggle('selected',selected);card.setAttribute('aria-pressed',String(selected));}
  $('method-description').textContent=meta[key].tip;
  $('stroke').value=['points','voronoi'].includes(method)?pointSize:penSize;
  $('stroke-label').firstChild.textContent=['points','voronoi'].includes(method)?'Dot size':'Pen width';
  $('stroke-out').textContent=Number($('stroke').value).toFixed(2)+' mm';
  specialControls();renderParameters();updatePreset();markDirty();
}
function renderColorControls() {
  const mode=$('color-mode').value;
  $('color-mode-label').textContent={single:'Single ink',subject:'Two colors',bands:$('layer-count').value+' colors'}[mode];
  $('single-ink-row').hidden=mode!=='single';$('multi-color-controls').hidden=mode==='single';
  $('layer-count-row').hidden=mode!=='bands';$('layer-cutoff-row').hidden=mode!=='subject';
  $('layer-palette').replaceChildren();
  const names=mode==='subject'?['Background','Subject']:Array.from({length:Number($('layer-count').value)},(_,i)=>'Tone '+(i+1));
  names.forEach((name,index)=>{
    const row=document.createElement('div');row.className='color-row';
    const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.checked=visible[index];check.setAttribute('aria-label','Show '+name);
    check.addEventListener('change',()=>{visible[index]=check.checked;markDirty();});label.append(check,document.createTextNode(name));
    const color=document.createElement('input');color.type='color';color.value=palette[index];color.setAttribute('aria-label',name+' color');
    color.addEventListener('change',()=>{palette[index]=color.value;markDirty();});row.append(label,color);$('layer-palette').append(row);
  });
}
async function setImage(file, name) {
  if (file.size>20*1024*1024) throw new Error('Please choose a photo smaller than 20 MB.');
  if (!['image/jpeg','image/png','image/webp'].includes(file.type)) throw new Error('Please choose a JPG, PNG, or WebP photo.');
  const url=URL.createObjectURL(file), image=new Image();
  try {
    image.src=url;await image.decode();
    if (image.naturalWidth<2 || image.naturalHeight<2) throw new Error('Choose a photo at least 2 × 2 pixels.');
    if (image.naturalWidth*image.naturalHeight>50000000) throw new Error('Please resize photos larger than 50 megapixels first.');
    // Keep source pixels: other styles resize in the worker, while original-line
    // tracing needs the full image even when it is selected after another style.
    const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
    const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0,canvas.width,canvas.height);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
    if (!blob) throw new Error('This image could not be decoded. Please try another photo.');
    imageBuffer=await blob.arrayBuffer();sourceVersion++;sourceName=name;
    if(sourceURL)URL.revokeObjectURL(sourceURL);sourceURL=URL.createObjectURL(blob);
    $('source-thumb').src=sourceURL;$('source-thumb').alt='Source photo: '+name;$('photo-image').src=sourceURL;$('photo-image').alt='Original photo: '+name;
    $('source-thumb').hidden=false;setView(currentView);setStage('generate');
    $('source-name').textContent=name+' · '+image.naturalWidth+' × '+image.naturalHeight;
    $('zoom').value='1';setZoom();markDirty();updateRenderButton();
    if(ready && !$('auto-update').checked) status('Photo loaded. Click Update drawing when you are ready.');
  } finally {URL.revokeObjectURL(url);}
}
function setZoom() {
  const stage = $('preview-stage'), zoom = Number($('zoom').value);
  const padding = window.innerWidth <= 760 ? 44 : 64;
  const width = Math.max(160, stage.clientWidth - padding), height = Math.max(140, stage.clientHeight - padding);
  const ratio = importedActive() ? importedView.width / importedView.height : lastResult ? lastResult.width_mm / lastResult.height_mm : 297 / 210;
  const pageWidth = Math.min(width, height * ratio) * zoom;
  $('paper-preview').style.width = pageWidth + 'px';
  $('page-wrap').style.width = Math.max(width, pageWidth) + 'px';
  $('page-wrap').style.minHeight = Math.max(height, pageWidth / ratio) + 'px';
  if($('zoom').value==='1') {$('preview-stage').scrollLeft=0;$('preview-stage').scrollTop=0;}
}
const importedActive=()=>Boolean(importedView && document.body.dataset.stage==='plot');
// Show an imported SVG on the page preview in Plot & export, then restore the photo drawing's captions.
function showImportedPreview(view=importedView) {
  if(!view && !importedView && !savedCaption)return;
  importedView=view;
  const active=importedActive(), ids=['page-dimensions','drawing-stats','canvas-label'];
  if(active && !savedCaption)savedCaption={text:ids.map(id=>$(id).textContent),legend:[...$('layer-legend').childNodes],aspect:$('paper-preview').style.aspectRatio};
  if(active) {
    const paths=importedView.passes.reduce((sum,pass)=>sum+pass.marks,0);
    if(importedView.url && $('imported-image').getAttribute('src')!==importedView.url)$('imported-image').src=importedView.url;
    $('imported-image').alt=`Imported SVG: ${importedView.title}`;
    $('paper-preview').style.aspectRatio=`${importedView.width}/${importedView.height}`;
    $('page-dimensions').textContent=`Imported SVG · ${importedView.width.toFixed(1)} × ${importedView.height.toFixed(1)} mm`;
    $('canvas-label').textContent=`IMPORTED SVG / ${importedView.title.toUpperCase()}`;
    $('drawing-stats').textContent=`${paths.toLocaleString()} paths · ${importedView.passes.length} pen ${importedView.passes.length===1 ? 'pass' : 'passes'}`;
    $('layer-legend').replaceChildren(...importedView.passes.map(pass=>{
      const item=document.createElement('span'), swatch=document.createElement('i');
      swatch.style.background=pass.color;item.append(swatch,document.createTextNode(`${pass.name} · ${pass.marks.toLocaleString()}`));return item;
    }));
  } else if(savedCaption) {
    ids.forEach((id,index)=>{$(id).textContent=savedCaption.text[index];});
    $('layer-legend').replaceChildren(...savedCaption.legend);$('paper-preview').style.aspectRatio=savedCaption.aspect;savedCaption=null;
  }
  setView(currentView);
  setZoom();
}
function setView(view) {
  currentView=view;$('drawing-image').hidden=view!=='drawing'||!resultURL;$('photo-image').hidden=view!=='photo'||!sourceURL;
  $('empty-preview').hidden=Boolean(view==='drawing'?resultURL:sourceURL);
  $('empty-preview').textContent=imageBuffer?'Update the drawing to see your preview.':'Choose a photo to begin.';
  $('imported-image').hidden=!importedActive() || !importedView.url;
  if(importedActive()) {
    $('drawing-image').hidden=$('photo-image').hidden=true;
    $('empty-preview').hidden=Boolean(importedView.url);$('empty-preview').textContent='Tick a layer to preview it.';
  }
  for(const [id,key] of [['drawing-tab','drawing'],['photo-tab','photo']]){$(id).classList.toggle('selected',view===key);$(id).setAttribute('aria-pressed',String(view===key));}
}
function setupEvents() {
  const getDrawing=()=>lastResult && renderedRevision===revision && lastResult.marks>0 && !busy ? {title:downloadStem(),svg:lastResult.svg,plan:lastResult.plot_plan} : null;
  localPlotter=setupLocalPlotter({setStage,getDrawing,onPreview:showImportedPreview});
  setupLineSelector({getDrawing,getSavedJob:()=>localPlotter.getSavedJob(),onUse:drawing=>localPlotter.useSelection(drawing),onChange:()=>localPlotter.selectionChanged(),download});
  setupPaperGuides(download,(svg,model)=>localPlotter.useGuide(svg,model));
  setupTextWriter({download,onSend:drawing=>localPlotter.useText(drawing),onChange:changed=>changed ? localPlotter.textChanged() : localPlotter.drawingChanged()});
  for (const button of document.querySelectorAll('[data-stage]')) button.addEventListener('click',()=>setStage(button.dataset.stage));
  $('machine-model').addEventListener('change', updatePlotPlan);
  new ResizeObserver(setZoom).observe($('preview-stage'));
  $('render').addEventListener('click',runRender);$('retry').addEventListener('click',startEngine);
  $('auto-update').addEventListener('change',()=>{if($('auto-update').checked && renderedRevision!==revision)scheduleRender();});
  $('trace-preserve').addEventListener('change',()=>{extras.trace.preserve=$('trace-preserve').checked;traceControls();specialControls();renderParameters();updatePreset();markDirty();});
  $('svg-open').hidden=!document.querySelector('meta[name="photo-ink-local"]');
  $('svg-input').addEventListener('change',async event=>{
    const file=event.target.files?.[0];event.target.value='';
    if(!file)return;
    try {
      if(file.size>32*1024*1024)throw new Error('Use an SVG smaller than 32 MB.');
      const drawing=importSvg(await file.text(),file.name);
      localPlotter.useImported(drawing);
      toast(`${file.name}: ${drawing.passes.length} pen ${drawing.passes.length===1 ? 'pass' : 'passes'} ready in Plot & export.`);
    } catch(error) {status(`Could not open ${file.name}: ${error.message}`,false,true);toast(error.message);}
  });
  $('photo-input').addEventListener('change',async event=>{const file=event.target.files?.[0];if(file){try{await setImage(file,file.name);}catch(error){status(error.message,false,true);}}event.target.value='';});
  const upload=$('upload-zone');
  for(const name of ['dragenter','dragover'])upload.addEventListener(name,event=>{event.preventDefault();upload.classList.add('dragging');});
  for(const name of ['dragleave','drop'])upload.addEventListener(name,event=>{event.preventDefault();upload.classList.remove('dragging');});
  upload.addEventListener('drop',async event=>{const file=event.dataTransfer.files[0];if(file){try{await setImage(file,file.name);}catch(error){status(error.message,false,true);}}});
  for(const button of document.querySelectorAll('[data-preset]'))button.addEventListener('click',()=>{
    const name=button.dataset.preset;values[method]=Object.fromEntries(Object.entries(definitions[method].params).map(([key,spec])=>[key,spec[1]]));
    Object.assign(values[method],definitions[method].presets[name]||{});presets[method]=name;renderParameters();updatePreset();markDirty();
  });
  for(const id of ['color-mode','layer-count'])$(id).addEventListener('change',()=>{renderColorControls();markDirty();});
  for(const id of ['layer-source','ink-color','resolution','downsample','invert','paper','orientation'])$(id).addEventListener('change',()=>{$('paper-label').textContent=$('paper').value.toUpperCase();markDirty();});
  for(const id of ['brightness','contrast','margin','stroke','layer-cutoff']){
    const display=()=>{$(id+'-out').textContent=(id==='margin'?$(id).value:Number($(id).value).toFixed(2))+(['margin','stroke'].includes(id)?' mm':'');};
    $(id).addEventListener('input',display);$(id).addEventListener('change',()=>{display();if(id==='stroke'){if(['points','voronoi'].includes(method))pointSize=Number($(id).value);else penSize=Number($(id).value);}markDirty();});
  }
  $('zoom').addEventListener('change',setZoom);$('fit').addEventListener('click',()=>{$('zoom').value='1';setZoom();});
  $('drawing-tab').addEventListener('click',()=>setView('drawing'));$('photo-tab').addEventListener('click',()=>setView('photo'));
  for(const [id,kind] of [['download-svg','svg'],['download-png','png'],['download-all','zip']])$(id).addEventListener('click',()=>exportFile(kind));
  $('pin').addEventListener('click',()=>{
    if(!lastResult)return;if(pinnedURL)URL.revokeObjectURL(pinnedURL);
    pinnedURL=URL.createObjectURL(new Blob([lastResult.svg],{type:'image/svg+xml'}));$('pinned-image').src=pinnedURL;
    $('pinned-label').textContent=meta[lastResult.settings.method].name+' · '+lastResult.marks.toLocaleString()+' marks';$('comparison').hidden=false;toast('Drawing pinned below for comparison.');
  });
  $('clear-pin').addEventListener('click',()=>{$('comparison').hidden=true;if(pinnedURL)URL.revokeObjectURL(pinnedURL);pinnedURL=null;});
  $('help-open').addEventListener('click',()=>$('help-dialog').showModal());
  for(const id of ['help-close','help-done'])$(id).addEventListener('click',()=>$('help-dialog').close());
  $('help-dialog').addEventListener('click',event=>{if(event.target===$('help-dialog')){const rect=$('help-dialog').getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)$('help-dialog').close();}});
  $('share').addEventListener('click',async()=>{
    const url=location.origin+location.pathname;
    try {if(navigator.share){await navigator.share({title:'Photo / Ink',text:'Turn your photos into drawings.',url});}else{await navigator.clipboard.writeText(url);toast('Studio link copied. Share it with someone creative.');}}
    catch(error){if(error.name!=='AbortError')toast('Share this address: '+url);}
  });
}
async function boot() {
  try {
    const response=await fetch('./methods.json');if(!response.ok)throw new Error('The drawing styles could not load. Please refresh.');definitions=await response.json();
    for(const [key,definition] of Object.entries(definitions)){values[key]=Object.fromEntries(Object.entries(definition.params).map(([name,spec])=>[name,spec[1]]));presets[key]='Balanced';}
    Object.assign(values.points,definitions.points.presets.Detailed);presets.points='Detailed';
    for(const [key,entry] of Object.entries(meta)){
      const button=document.createElement('button');button.className='method-card';button.dataset.method=key;button.innerHTML=svgIcon(entry.icon);button.append(document.createTextNode(entry.name));
      button.addEventListener('click',()=>switchMethod(key));$('method-grid').append(button);
    }
    setupEvents();renderColorControls();switchMethod('points');setView('drawing');setStage('source');startEngine();
    if (location.hostname.endsWith('.github.io')) {
      const owner = location.hostname.slice(0, -10), repo = location.pathname.split('/').filter(Boolean)[0];
      if (repo) {$('repo-link').href = `https://github.com/${owner}/${repo}`;$('repo-link').hidden = false;}
    }
  } catch(error){status(error.message,false,true);$('render').textContent='Please refresh';}
}
boot();

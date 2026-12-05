/* Millimetre geometry, generated on demand. No photo, fonts, or runtime download. */
export const MACHINES = {A4:[300,218], A3:[430,297]};
export const FORMATS = [
  {id:'A3', label:'A3', width:420, height:297, default:true},
  {id:'A4', label:'A4', width:297, height:210, default:true},
  {id:'A5', label:'A5', width:210, height:148, default:true},
  {id:'A6', label:'A6', width:148, height:105, default:true},
  {id:'B4', label:'B4 (ISO)', ink:'B4', width:353, height:250},
  {id:'B5', label:'B5 (ISO)', ink:'B5', width:250, height:176},
  {id:'letter', label:'US Letter', ink:'LETTER', width:279.4, height:215.9, default:true},
  {id:'legal', label:'US Legal', ink:'LEGAL', width:355.6, height:215.9},
  {id:'tabloid', label:'US Tabloid', ink:'TABLOID', width:431.8, height:279.4},
  {id:'4x6', label:'4 × 6 in', ink:'4X6', width:152.4, height:101.6},
  {id:'5x7', label:'5 × 7 in', ink:'5X7', width:177.8, height:127},
  {id:'8x10', label:'8 × 10 in', ink:'8X10', width:254, height:203.2},
];
export function fitsMachine(format, model) {
  const limits = MACHINES[model];
  return Boolean(limits && format.width <= limits[0] && format.height <= limits[1]);
}

// Small, original single-stroke lettering; the plotter never needs SVG text support.
const GLYPHS = {
  A:'0,4 0,1 1,0 2,1 2,4|0,2 2,2', B:'0,0 0,4 1.5,4 2,3 1.5,2 0,2|1.5,2 2,1 1.5,0 0,0',
  E:'2,0 0,0 0,4 2,4|0,2 1.5,2', G:'2,0 0,0 0,4 2,4 2,2 1,2',
  H:'0,0 0,4|2,0 2,4|0,2 2,2', I:'0,0 2,0|1,0 1,4|0,4 2,4',
  L:'0,0 0,4 2,4', M:'0,4 0,0 1,2 2,0 2,4', O:'0,0 2,0 2,4 0,4 0,0',
  R:'0,4 0,0 2,0 2,2 0,2|1,2 2,4', T:'0,0 2,0|1,0 1,4', X:'0,0 2,4|2,0 0,4',
  '0':'0,0 2,0 2,4 0,4 0,0', '1':'0,1 1,0 1,4|0,4 2,4',
  '2':'0,0 2,0 2,2 0,2 0,4 2,4', '3':'0,0 2,0 2,4 0,4|0,2 2,2',
  '4':'0,0 0,2 2,2|2,0 2,4', '5':'2,0 0,0 0,2 2,2 2,4 0,4',
  '6':'2,0 0,0 0,4 2,4 2,2 0,2', '7':'0,0 2,0 0,4',
  '8':'0,0 2,0 2,4 0,4 0,0|0,2 2,2', '9':'2,2 0,2 0,0 2,0 2,4 0,4',
};
function lettering(text, x, y, height=2.4) {
  const paths = [], scale = height / 4;
  [...text].forEach((character,index)=>{
    if (character === ' ') return;
    const strokes = GLYPHS[character];
    if (!strokes) throw new Error('Unsupported guide label.');
    for (const stroke of strokes.split('|')) paths.push(stroke.split(' ').map(point=>{
      const [px,py] = point.split(',').map(Number);
      return [x+(index*3+px)*scale,y+py*scale];
    }));
  });
  return paths;
}
const labelWidth = (text,height)=>(text.length*3-1)*height/4;
const polyline = points => `<polyline points="${points.map(p=>p.map(n=>Number(n.toFixed(3))).join(',')).join(' ')}"/>`;

export function buildGuide(model, selected, labels=true, ruler=true, rulerLength=100, labelHeight=4) {
  if (!MACHINES[model]) throw new Error('Choose an A4 or A3 machine.');
  if (!Array.isArray(selected) || !selected.length) throw new Error('Select at least one paper size.');
  if (ruler && ![10,100].includes(rulerLength)) throw new Error('Choose a 10 mm or 100 mm ruler.');
  if (labels && (!Number.isFinite(labelHeight) || labelHeight<1 || labelHeight>20)) throw new Error('Choose a label height from 1 to 20 mm.');
  const frames = [...new Set(selected)].map(id=>{
    const format = FORMATS.find(f=>f.id===id);
    if (!format || !fitsMachine(format,model)) throw new Error(`Paper size ${id} exceeds this machine.`);
    return {...format};
  });
  const [width,height] = MACHINES[model], inset=.1;
  const maxWidth = Math.max(...frames.map(f=>f.width)), maxHeight = Math.max(...frames.map(f=>f.height));
  // Shared top/left edges are drawn once, avoiding repeated wet ink at the origin.
  const paths = [[[maxWidth-inset,inset],[inset,inset],[inset,maxHeight-inset]]];
  for (const frame of frames) {
    paths.push([[inset,frame.height-inset],[frame.width-inset,frame.height-inset],[frame.width-inset,inset]]);
    if (labels) {
      const text = frame.ink || frame.label;
      paths.push(...lettering(text,frame.width-3-labelWidth(text,labelHeight),frame.height-3-labelHeight,labelHeight));
    }
  }
  if (labels) paths.push(...lettering('HOME',3,3,labelHeight));
  if (ruler) {
    const end = 10+rulerLength;
    const rulerY = labels ? Math.max(20,labelHeight+9) : 20;
    paths.push([[10,rulerY],[end,rulerY]],[[10,rulerY-2],[10,rulerY+2]],[[end,rulerY-2],[end,rulerY+2]]);
    if (labels) {
      const text = `${rulerLength} MM`;
      const x = Math.max(3,10+rulerLength/2-labelWidth(text,labelHeight)/2);
      paths.push(...lettering(text,x,rulerY+3,labelHeight));
    }
  }
  const svg = `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="${width}mm" height="${height}mm" viewBox="0 0 ${width} ${height}"><title>Photo / Ink ${model} paper placement guide</title><desc>Landscape paper sizes share origin 0,0. Lines are inset 0.1 mm. Plot at original size; do not scale. Selected: ${frames.map(f=>`${f.label} ${f.width} x ${f.height} mm`).join('; ')}.</desc><g fill="none" stroke="#000000" stroke-width="0.2" stroke-linecap="round" stroke-linejoin="round">${paths.map(polyline).join('')}</g></svg>`;
  return {svg,frames,paths,width,height,inset,labelHeight};
}

export function setupPaperGuides(download, onSend) {
  const $ = id=>document.getElementById(id);
  let guide;
  function update() {
    const selected = [...$('placement-formats').querySelectorAll('input:checked')].map(input=>input.value);
    const ruler = $('placement-ruler').checked, rulerLength = Number($('placement-ruler-length').value);
    $('placement-ruler-length').disabled = !ruler;
    const labels = $('placement-labels').checked, labelHeight = $('placement-label-height').valueAsNumber;
    $('placement-label-height').disabled = !labels;
    try {
      guide = buildGuide($('placement-model').value,selected,labels,ruler,rulerLength,labelHeight);
      $('placement-preview').innerHTML = guide.svg;
      $('placement-summary').textContent = `${guide.frames.length} outlines · ${guide.width} × ${guide.height} mm canvas${labels ? ` · ${labelHeight} mm labels` : ''}${ruler ? ` · ${rulerLength} mm ruler` : ''} · One pen`;
      $('placement-download').disabled = false;
    } catch (error) {
      guide = null; $('placement-preview').replaceChildren();
      $('placement-summary').textContent = error.message; $('placement-download').disabled = true;
    }
  }
  function formats() {
    const legend = document.createElement('legend'); legend.textContent = 'Paper outlines';
    $('placement-formats').replaceChildren(legend);
    for (const format of FORMATS) {
      const row = document.createElement('label'), input = document.createElement('input'), text = document.createElement('span');
      row.className = 'check-row'; input.type = 'checkbox'; input.value = format.id;
      input.disabled = !fitsMachine(format,$('placement-model').value); input.checked = !input.disabled && Boolean(format.default);
      text.textContent = `${format.label} · ${format.width} × ${format.height} mm${input.disabled ? ' · too large' : ''}`;
      input.addEventListener('change',update); row.append(input,text); $('placement-formats').append(row);
    }
    update();
  }
  $('placement-open').addEventListener('click',()=>{
    $('placement-model').value = $('machine-model').value;
    formats(); $('placement-dialog').showModal();
  });
  $('placement-close').addEventListener('click',()=>$('placement-dialog').close());
  $('placement-model').addEventListener('change',formats);
  $('placement-labels').addEventListener('change',update);
  $('placement-label-height').addEventListener('input',update);
  $('placement-ruler').addEventListener('change',update);
  $('placement-ruler-length').addEventListener('change',update);
  $('placement-download').addEventListener('click',()=>{
    if (guide) download(new Blob([guide.svg],{type:'image/svg+xml'}),`paper-placement-${$('placement-model').value.toLowerCase()}.svg`);
  });
  $('placement-send').addEventListener('click',()=>{
    if (guide && onSend) {
      $('placement-dialog').close();
      onSend(guide.svg,$('placement-model').value);
    }
  });
}

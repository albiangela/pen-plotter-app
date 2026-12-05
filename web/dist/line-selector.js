/* Select whole vector marks without changing page size, transforms, or coordinates. */
const NS='http://www.w3.org/2000/svg';
const shapes='path,polyline,polygon,line,circle,ellipse,rect';
const tags=new Set(['svg','g','title','desc',...shapes.split(',')]);
const attributes=new Set(['width','height','viewBox','preserveAspectRatio','transform','fill','stroke','stroke-width',
  'stroke-linecap','stroke-linejoin','stroke-miterlimit','fill-rule','opacity','fill-opacity','stroke-opacity',
  'd','points','x','y','x1','y1','x2','y2','cx','cy','r','rx','ry']);
const colorPattern=/^(none|currentColor|[a-z]+|#[\da-f]{3,8}|rgba?\([\d.,%\s]+\))$/i;

export function nearestPolyline(candidates,x,y,tolerance) {
  let best=tolerance*tolerance, found=null;
  for (const {index,points,bounds:[left,top,right,bottom]} of candidates) {
    if(x<left-tolerance || x>right+tolerance || y<top-tolerance || y>bottom+tolerance)continue;
    for(let i=2;i<points.length;i+=2) {
      const ax=points[i-2],ay=points[i-1],dx=points[i]-ax,dy=points[i+1]-ay;
      const length=dx*dx+dy*dy,t=length ? Math.max(0,Math.min(1,((x-ax)*dx+(y-ay)*dy)/length)) : 0;
      const distance=(x-ax-t*dx)**2+(y-ay-t*dy)**2;
      if(distance<best){best=distance;found=index;}
    }
  }
  return found;
}

export function parseDrawing(svg) {
  if (typeof svg!=='string' || new TextEncoder().encode(svg).length>32*1024*1024) throw new Error('Use an SVG smaller than 32 MB.');
  if (/<!DOCTYPE|<!ENTITY/i.test(svg)) throw new Error('Use an SVG without document types or entities.');
  const doc=new DOMParser().parseFromString(svg,'image/svg+xml'), root=doc.documentElement;
  if (doc.querySelector('parsererror') || root.localName!=='svg' || root.namespaceURI!==NS) throw new Error('This file is not a valid SVG drawing.');
  const width=Number(root.getAttribute('width')?.match(/^([\d.]+)mm$/)?.[1]);
  const height=Number(root.getAttribute('height')?.match(/^([\d.]+)mm$/)?.[1]);
  const box=root.getAttribute('viewBox')?.trim().split(/[\s,]+/).map(Number);
  if (!(width>0 && height>0) || !box || box.length!==4 || !box.every(Number.isFinite) || box[2]<=0 || box[3]<=0) throw new Error('Use a Photo / Ink SVG with millimetre page dimensions and a viewBox.');
  // Build a fresh, inert SVG. Reject unsupported features instead of silently shifting artwork.
  function clean(node) {
    if (node.namespaceURI!==NS || !tags.has(node.localName) || (node!==root && node.localName==='svg')) throw new Error('Select lines from a self-contained SVG with simple vector paths. Linked content, styles, and clipping are not supported.');
    const copy=document.createElementNS(NS,node.localName);
    for (const attr of node.attributes) {
      if (attr.name==='id' || attr.name.startsWith('xmlns') || attr.namespaceURI==='http://www.inkscape.org/namespaces/inkscape') continue;
      if (!attributes.has(attr.name) || (['fill','stroke'].includes(attr.name) && !colorPattern.test(attr.value))) throw new Error(`Unsupported SVG setting: ${attr.name}. Use an SVG exported from Photo / Ink.`);
      copy.setAttribute(attr.name,attr.value);
    }
    if (['title','desc'].includes(node.localName)) copy.textContent=node.textContent;
    else for (const child of node.children) copy.append(clean(child));
    return copy;
  }
  const safe=clean(root), marks=[...safe.querySelectorAll(shapes)];
  if (!marks.length) throw new Error('This drawing contains no selectable lines or dots.');
  return {root:safe,marks,width,height};
}

function inherited(node, attribute, fallback) {
  for (let item=node;item;item=item.parentElement) if (item.hasAttribute(attribute)) return item.getAttribute(attribute);
  return fallback;
}

export function selectedSvg(drawing, selected, color) {
  if (!selected.size || [...selected].some(index=>!Number.isInteger(index) || index<0 || index>=drawing.marks.length)) throw new Error('Select at least one line.');
  if (!/^#[\da-f]{6}$/i.test(color)) throw new Error('Choose an ink color.');
  const output=drawing.root.cloneNode(true), marks=[...output.querySelectorAll(shapes)];
  for (const [index,mark] of marks.entries()) {
    if (!selected.has(index)) {mark.remove();continue;}
    const fill=inherited(mark,'fill','black'), stroke=inherited(mark,'stroke','none');
    if (fill!=='none') mark.setAttribute('fill',color);
    if (stroke!=='none') mark.setAttribute('stroke',color);
  }
  return new XMLSerializer().serializeToString(output);
}

export function setupLineSelector({getDrawing,getSavedJob,onUse,onChange,download}) {
  const $=id=>document.getElementById(id);
  let source,drawing,selected=new Set(),lastIndex=null,visuals=[],hits=[],request=0,candidates=[],hovered=null;
  const local=Boolean(document.querySelector('meta[name="photo-ink-local"]'));
  $('selection-load-job').hidden=!local;
  function report(message) {$('selection-error').textContent=message;$('selection-error').hidden=!message;}
  function update() {
    for (let index=0;index<visuals.length;index++) {
      visuals[index].classList.toggle('is-selected',selected.has(index));
      hits[index].setAttribute('aria-pressed',String(selected.has(index)));
    }
    $('selection-preview').style.setProperty('--selected-ink',$('selection-color').value);
    $('selection-summary').textContent=drawing ? `${selected.size.toLocaleString()} of ${drawing.marks.length.toLocaleString()} lines / marks selected · ${drawing.width} × ${drawing.height} mm` : 'Load a drawing to select its lines.';
    $('selection-download').disabled=!selected.size;
    $('selection-use').dataset.valid=String(Boolean(selected.size));
    $('selection-use').disabled=!local || !selected.size;
    for (const id of ['selection-all','selection-none','selection-range','selection-first','selection-last']) $(id).disabled=!drawing;
    onChange();
  }
  function select(index,range=false) {
    if (range && lastIndex!==null) {
      for (let i=Math.min(index,lastIndex);i<=Math.max(index,lastIndex);i++) selected.add(i);
    } else if (selected.has(index)) selected.delete(index);
    else selected.add(index);
    lastIndex=index;$('selection-hover').textContent=`Line / mark ${index+1}${selected.has(index) ? ' selected' : ' deselected'}`;
    update();
  }
  function showPass() {
    drawing=null;selected=new Set();lastIndex=null;visuals=[];hits=[];candidates=[];hovered=null;
    $('selection-preview').replaceChildren();report('');
    try {
      const pass=source.passes[Number($('selection-pass').value)];
      drawing=parseDrawing(pass.svg);
      const svg=drawing.root.cloneNode(true);
      svg.setAttribute('width','100%');svg.setAttribute('height','auto');
      visuals=[...svg.querySelectorAll(shapes)];
      for (const [index,mark] of visuals.entries()) {
        const hit=mark.cloneNode(true), filled=inherited(mark,'fill','black')!=='none';
        mark.classList.add('selection-mark');if (filled) mark.classList.add('selection-filled');
        hit.setAttribute('data-line',String(index));hit.classList.add('selection-hit');
        hit.setAttribute('role','button');hit.setAttribute('aria-label',`Select line / mark ${index+1}`);
        // Numeric ranges provide keyboard access without thousands of tab stops.
        function pick(event) {
          if (!['polyline','polygon','line'].includes(mark.localName)) return index;
          const matrix=svg.getScreenCTM(),point=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
          return nearestPolyline(candidates,point.x,point.y,8/Math.hypot(matrix.a,matrix.b)) ?? index;
        }
        hit.addEventListener('click',event=>select(pick(event),event.shiftKey));
        hit.addEventListener('pointermove',event=>{
          if(hovered!==null)visuals[hovered].classList.remove('is-hovered');
          hovered=pick(event);visuals[hovered].classList.add('is-hovered');
          $('selection-hover').textContent=`Line / mark ${hovered+1}`;
        });
        mark.parentElement.append(hit);hits.push(hit);
      }
      $('selection-preview').append(svg);
      // Cache path vertices in root SVG coordinates so hit areas overlapping dense lines
      // select the nearest geometry instead of whichever path happens to be last in the DOM.
      const inverse=svg.getScreenCTM().inverse();
      for (const [index,mark] of visuals.entries()) {
        let vertices;
        if (['polyline','polygon'].includes(mark.localName)) vertices=Array.from(mark.points,p=>[p.x,p.y]);
        else if (mark.localName==='line') vertices=[[mark.x1.baseVal.value,mark.y1.baseVal.value],[mark.x2.baseVal.value,mark.y2.baseVal.value]];
        else continue;
        if(mark.localName==='polygon' && vertices.length)vertices.push(vertices[0]);
        const transform=inverse.multiply(mark.getScreenCTM()),points=[],bounds=[Infinity,Infinity,-Infinity,-Infinity];
        for(const [x,y] of vertices){
          const p=new DOMPoint(x,y).matrixTransform(transform);points.push(p.x,p.y);
          bounds[0]=Math.min(bounds[0],p.x);bounds[1]=Math.min(bounds[1],p.y);
          bounds[2]=Math.max(bounds[2],p.x);bounds[3]=Math.max(bounds[3],p.y);
        }
        candidates.push({index,points,bounds});
      }
      svg.addEventListener('pointerleave',()=>{if(hovered!==null)visuals[hovered].classList.remove('is-hovered');hovered=null;});
      $('selection-preview').style.aspectRatio=`${drawing.width}/${drawing.height}`;
      $('selection-first').value='1';$('selection-last').value=String(drawing.marks.length);
      $('selection-first').max=$('selection-last').max=String(drawing.marks.length);
      $('selection-source-name').textContent=`${source.title} · ${pass.name}`;
      $('selection-alignment').textContent=source.machine ? `Original job alignment: ${source.machine.model}, ${Number(((source.machine.distance_scale ?? 1)*100).toFixed(2))}% distance calibration. Keep the sheet fixed and use the same home position.` : 'Page size and line positions stay unchanged. For an overlay, keep the same sheet position, home position, machine, and distance calibration as the first pass.';
    } catch(error) {report(error.message);}
    update();
  }
  function load(value) {
    source=value;
    $('selection-pass').replaceChildren(...value.passes.map((pass,index)=>new Option(`${index+1}. ${pass.name}`,String(index))));
    $('selection-pass-field').hidden=value.passes.length<2;
    $('selection-zoom').value='1';zoom();showPass();
  }
  async function loadJob() {
    const ticket=++request;
    report('Loading the saved drawing…');
    try {const value=await getSavedJob();if(ticket===request)load(value);}
    catch(error) {if(ticket===request)report(error.message);}
  }
  function loadPreview() {
    request++;
    const value=getDrawing();
    if (!value) {report('Generate an up-to-date drawing, or load the saved local job.');return;}
    load({title:value.title,passes:[{name:'All visible lines',svg:value.svg}]});
  }
  function zoom() {$('selection-preview').style.width=`${Number($('selection-zoom').value)*100}%`;}
  function output() {
    return {title:`${source.title} · selected lines`,machine:source.machine,
      summary:`${selected.size} selected lines / marks · ${drawing.width} × ${drawing.height} mm`,
      passes:[{name:'Selected lines',color:$('selection-color').value,svg:selectedSvg(drawing,selected,$('selection-color').value)}]};
  }
  $('selection-open').addEventListener('click',()=>{
    $('selection-dialog').showModal();
    if (!drawing) {if(getDrawing())loadPreview();else if(local)loadJob();else report('Generate a drawing or open an exported SVG.');}
  });
  $('selection-close').addEventListener('click',()=>$('selection-dialog').close());
  $('selection-load-preview').addEventListener('click',loadPreview);
  $('selection-load-job').addEventListener('click',loadJob);
  $('selection-pass').addEventListener('change',showPass);
  $('selection-file').addEventListener('change',async()=>{
    const file=$('selection-file').files[0],ticket=++request;
    try {
      if(!file)return;
      if(file.size>32*1024*1024)throw new Error('Use an SVG smaller than 32 MB.');
      const svg=await file.text();if(ticket===request)load({title:file.name,passes:[{name:'Imported lines',svg}]});
    } catch(error) {report(error.message);}
    $('selection-file').value='';
  });
  $('selection-color').addEventListener('input',update);
  $('selection-zoom').addEventListener('change',zoom);
  $('selection-all').addEventListener('click',()=>{selected=new Set(drawing.marks.map((_,i)=>i));update();});
  $('selection-none').addEventListener('click',()=>{selected.clear();lastIndex=null;update();});
  $('selection-range').addEventListener('click',()=>{
    const first=$('selection-first').valueAsNumber,last=$('selection-last').valueAsNumber;
    if(!Number.isInteger(first)||!Number.isInteger(last)||first<1||last<first||last>drawing.marks.length){report('Enter a line range within this drawing, with the first number before the last.');return;}
    report('');for(let i=first-1;i<last;i++)selected.add(i);update();
  });
  $('selection-download').addEventListener('click',()=>{
    try {download(new Blob([output().passes[0].svg],{type:'image/svg+xml'}),'selected-lines.svg');}
    catch(error) {report(error.message);}
  });
  $('selection-use').addEventListener('click',()=>{
    try {onUse(output());$('selection-dialog').close();}
    catch(error) {report(error.message);}
  });
  update();
}

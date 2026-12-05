/* Select whole vector marks without changing page size, transforms, or coordinates. */
import {applySelection,boxHits,brushHits} from './selection-geometry.js';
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

export function combineDrawings(svgs) {
  if(!Array.isArray(svgs) || !svgs.length || svgs.length>4)throw new Error('Load between one and four pen passes.');
  const drawings=svgs.map(parseDrawing),first=drawings[0];
  const pageAttributes=new Set(['width','height','viewBox','preserveAspectRatio']);
  const root=document.createElementNS(NS,'svg');
  for(const name of pageAttributes)if(first.root.hasAttribute(name))root.setAttribute(name,first.root.getAttribute(name));
  for(const drawing of drawings) {
    if([...pageAttributes].some(name=>drawing.root.getAttribute(name)!==first.root.getAttribute(name)))throw new Error('Pen passes must share the same page dimensions and viewBox.');
    // Keep each pass's root styles and transform scoped to its own geometry.
    const group=document.createElementNS(NS,'g');
    for(const attr of drawing.root.attributes)if(!pageAttributes.has(attr.name))group.setAttribute(attr.name,attr.value);
    for(const child of drawing.root.children)group.append(child.cloneNode(true));
    root.append(group);
  }
  return {root,marks:[...root.querySelectorAll(shapes)],width:first.width,height:first.height};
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
  let gesture=null,history=[],canvas=null,overlay=null;
  const local=Boolean(document.querySelector('meta[name="photo-ink-local"]'));
  $('selection-load-job').hidden=!local;
  function report(message) {$('selection-error').textContent=message;$('selection-error').hidden=!message;}
  function remember(before) {
    if(before.size===selected.size && [...before].every(index=>selected.has(index)))return;
    history.push(before);if(history.length>20)history.shift();
  }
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
    $('selection-undo').disabled=!history.length || Boolean(gesture);
    onChange();
  }
  function select(index,range=false) {
    const before=new Set(selected);
    if (range && lastIndex!==null) {
      for (let i=Math.min(index,lastIndex);i<=Math.max(index,lastIndex);i++) selected.add(i);
    } else if (selected.has(index)) selected.delete(index);
    else selected.add(index);
    lastIndex=index;$('selection-hover').textContent=`Line / mark ${index+1}${selected.has(index) ? ' selected' : ' deselected'}`;
    remember(before);
    update();
  }
  function tool() {return $('selection-tool').value;}
  function point(event) {return new DOMPoint(event.clientX,event.clientY).matrixTransform(canvas.getScreenCTM().inverse());}
  function radius() {const m=canvas.getScreenCTM();return $('selection-brush-size').valueAsNumber/Math.hypot(m.a,m.b);}
  function showBrush(position) {
    if(!overlay)return;
    let circle=overlay.querySelector('circle');
    if(!circle){overlay.replaceChildren();circle=document.createElementNS(NS,'circle');overlay.append(circle);}
    circle.setAttribute('cx',position.x);circle.setAttribute('cy',position.y);circle.setAttribute('r',radius());
    overlay.classList.toggle('is-removing',gesture ? gesture.remove : $('selection-action').value==='remove');
  }
  function showBox(start,end) {
    let rect=overlay.querySelector('rect');
    if(!rect){overlay.replaceChildren();rect=document.createElementNS(NS,'rect');overlay.append(rect);}
    rect.setAttribute('x',Math.min(start.x,end.x));rect.setAttribute('y',Math.min(start.y,end.y));
    rect.setAttribute('width',Math.abs(end.x-start.x));rect.setAttribute('height',Math.abs(end.y-start.y));
    overlay.classList.toggle('is-removing',gesture.remove);
  }
  function bulkGeometry() {
    const result=[...candidates],inverse=canvas.getScreenCTM().inverse();
    for(const [index,mark] of visuals.entries()) {
      if(['polyline','polygon','line'].includes(mark.localName))continue;
      const screen=mark.getScreenCTM(),transform=inverse.multiply(screen),length=mark.getTotalLength();
      // Sample curves at subpixel spacing at the current zoom. Disconnected path samples
      // must not invent connectors across SVG move-to commands or pen-up gaps.
      const count=Math.max(1,Math.ceil(length*Math.hypot(screen.a,screen.b,screen.c,screen.d)/.75));
      const points=[],bounds=[Infinity,Infinity,-Infinity,-Infinity];
      for(let i=0;i<=count;i++) {
        const p=mark.getPointAtLength(length*i/count).matrixTransform(transform);
        points.push(p.x,p.y);bounds[0]=Math.min(bounds[0],p.x);bounds[1]=Math.min(bounds[1],p.y);
        bounds[2]=Math.max(bounds[2],p.x);bounds[3]=Math.max(bounds[3],p.y);
      }
      result.push({index,points,bounds,connected:mark.localName!=='path'});
    }
    return result;
  }
  function cancelGesture() {
    if(!gesture)return;
    const previous=gesture;gesture=null;
    selected=previous.before;
    if(canvas?.hasPointerCapture(previous.id))canvas.releasePointerCapture(previous.id);
    overlay?.replaceChildren();if(previous.kind!=='pan')update();
  }
  function moveGesture(event) {
    if(!gesture || gesture.id!==event.pointerId)return;
    if(gesture.kind==='pan') {
      $('selection-viewport').scrollLeft=gesture.scrollX+gesture.clientX-event.clientX;
      $('selection-viewport').scrollTop=gesture.scrollY+gesture.clientY-event.clientY;
      return;
    }
    const current=point(event);
    if(gesture.kind==='brush') {
      for(const index of brushHits(gesture.geometry,gesture.previous,current,radius()))gesture.touched.add(index);
      gesture.previous=current;showBrush(current);
    } else {
      showBox(gesture.start,current);
      if(Math.hypot(event.clientX-gesture.clientX,event.clientY-gesture.clientY)<3)return;
      gesture.touched=new Set(boxHits(gesture.geometry,gesture.start,current));
    }
    selected=applySelection(gesture.before,gesture.touched,gesture.remove);
    $('selection-hover').textContent=`${gesture.touched.size} lines / marks ${gesture.remove ? 'to remove' : 'touched'} · release to apply`;
    update();
  }
  function setupGestures(svg) {
    canvas=svg;overlay=document.createElementNS(NS,'g');overlay.classList.add('selection-overlay');svg.append(overlay);
    svg.addEventListener('pointerdown',event=>{
      if(tool()==='click' || gesture || event.button!==0)return;
      event.preventDefault();
      if(hovered!==null)visuals[hovered].classList.remove('is-hovered');hovered=null;
      const start=point(event),before=new Set(selected);
      try {
        const geometry=tool()==='pan' ? [] : bulkGeometry();
        gesture={id:event.pointerId,kind:tool(),before,start,previous:start,clientX:event.clientX,clientY:event.clientY,
          scrollX:$('selection-viewport').scrollLeft,scrollY:$('selection-viewport').scrollTop,
          remove:$('selection-action').value==='remove',geometry,touched:new Set()};
        svg.setPointerCapture(event.pointerId);
        moveGesture(event);
      } catch(error) {cancelGesture();report(`Could not select this geometry: ${error.message}`);}
    });
    svg.addEventListener('pointermove',event=>{
      if(gesture)moveGesture(event);
      else if(tool()==='brush')showBrush(point(event));
    });
    svg.addEventListener('pointerup',event=>{
      if(!gesture || gesture.id!==event.pointerId)return;
      moveGesture(event);const previous=gesture;gesture=null;
      if(svg.hasPointerCapture(event.pointerId))svg.releasePointerCapture(event.pointerId);
      overlay.replaceChildren();if(previous.kind==='pan')return;
      remember(previous.before);lastIndex=null;update();
      $('selection-hover').textContent=`${selected.size} lines / marks selected`;
    });
    for(const name of ['pointercancel','lostpointercapture'])svg.addEventListener(name,event=>{if(gesture?.id===event.pointerId)cancelGesture();});
    svg.addEventListener('pointerleave',()=>{if(!gesture)overlay.replaceChildren();});
  }
  function updateTool() {
    cancelGesture();overlay?.replaceChildren();
    if(hovered!==null)visuals[hovered]?.classList.remove('is-hovered');hovered=null;
    $('selection-preview').dataset.tool=tool();
    $('selection-action').disabled=['click','pan'].includes(tool());
    $('selection-brush-field').hidden=tool()!=='brush';
    $('selection-brush-value').textContent=`${$('selection-brush-size').value} px`;
    $('selection-tool-help').textContent={click:'Click to toggle one line; Shift-click adds a range.',
      brush:'Drag across lines to select every whole path the brush touches. Use Remove to erase from the selection.',
      box:'Drag a rectangle. Every whole line crossing or inside it is selected, even when both ends are outside.',
      pan:'Drag to move around a zoomed preview. This keeps your selection unchanged.'}[tool()];
  }
  function showPass() {
    cancelGesture();history=[];canvas=overlay=null;
    drawing=null;selected=new Set();lastIndex=null;visuals=[];hits=[];candidates=[];hovered=null;
    $('selection-preview').replaceChildren();report('');
    try {
      const all=$('selection-pass').value==='all',pass=source.passes[Number($('selection-pass').value)];
      drawing=all ? combineDrawings(source.passes.map(pass=>pass.svg)) : parseDrawing(pass.svg);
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
        hit.addEventListener('click',event=>{if(tool()==='click')select(pick(event),event.shiftKey);});
        hit.addEventListener('pointermove',event=>{
          if(tool()!=='click')return;
          if(hovered!==null)visuals[hovered].classList.remove('is-hovered');
          hovered=pick(event);visuals[hovered].classList.add('is-hovered');
          $('selection-hover').textContent=`Line / mark ${hovered+1}`;
        });
        mark.parentElement.append(hit);hits.push(hit);
      }
      $('selection-preview').append(svg);
      $('selection-preview').style.aspectRatio=`${drawing.width}/${drawing.height}`;
      fitPreview();
      $('selection-viewport').scrollLeft=$('selection-viewport').scrollTop=0;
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
      setupGestures(svg);updateTool();
      $('selection-first').value='1';$('selection-last').value=String(drawing.marks.length);
      $('selection-first').max=$('selection-last').max=String(drawing.marks.length);
      $('selection-source-name').textContent=`${source.title} · ${all ? `All ${source.passes.length} pen passes` : pass.name}`;
      $('selection-alignment').textContent=source.machine ? `Original job alignment: ${source.machine.model}, ${Number(((source.machine.distance_scale ?? 1)*100).toFixed(2))}% distance calibration. Keep the sheet fixed and use the same home position.` : 'Page size and line positions stay unchanged. For an overlay, keep the same sheet position, home position, machine, and distance calibration as the first pass.';
    } catch(error) {report(error.message);}
    update();
  }
  function load(value) {
    source=value;
    const options=value.passes.map((pass,index)=>new Option(`${index+1}. ${pass.name} only`,String(index)));
    if(value.passes.length>1)options.unshift(new Option('All pen passes · full drawing','all'));
    $('selection-pass').replaceChildren(...options);
    $('selection-pass').value=value.passes.length>1 ? 'all' : '0';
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
  function fitPreview() {
    if(!drawing)return;
    const viewport=$('selection-viewport'),style=getComputedStyle(viewport);
    const width=viewport.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
    const height=viewport.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom);
    if(width<=0 || height<=0)return;
    const fit=Math.min(width,height*drawing.width/drawing.height);
    $('selection-preview').style.width=`${fit*Number($('selection-zoom').value)}px`;
  }
  function zoom() {cancelGesture();overlay?.replaceChildren();fitPreview();$('selection-viewport').scrollLeft=$('selection-viewport').scrollTop=0;}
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
  $('selection-dialog').addEventListener('close',()=>{cancelGesture();request++;});
  $('selection-dialog').addEventListener('cancel',event=>{if(gesture){event.preventDefault();cancelGesture();}});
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
  $('selection-tool').addEventListener('change',updateTool);
  $('selection-action').addEventListener('change',()=>{cancelGesture();overlay?.replaceChildren();});
  $('selection-brush-size').addEventListener('input',updateTool);
  $('selection-undo').addEventListener('click',()=>{if(history.length){selected=history.pop();lastIndex=null;update();}});
  $('selection-all').addEventListener('click',()=>{const before=selected;selected=new Set(drawing.marks.map((_,i)=>i));remember(before);update();});
  $('selection-none').addEventListener('click',()=>{const before=selected;selected=new Set();lastIndex=null;remember(before);update();});
  $('selection-range').addEventListener('click',()=>{
    const first=$('selection-first').valueAsNumber,last=$('selection-last').valueAsNumber;
    if(!Number.isInteger(first)||!Number.isInteger(last)||first<1||last<first||last>drawing.marks.length){report('Enter a line range within this drawing, with the first number before the last.');return;}
    const before=new Set(selected);report('');for(let i=first-1;i<last;i++)selected.add(i);remember(before);update();
  });
  $('selection-download').addEventListener('click',()=>{
    try {download(new Blob([output().passes[0].svg],{type:'image/svg+xml'}),'selected-lines.svg');}
    catch(error) {report(error.message);}
  });
  $('selection-use').addEventListener('click',()=>{
    try {onUse(output());$('selection-dialog').close();}
    catch(error) {report(error.message);}
  });
  new ResizeObserver(fitPreview).observe($('selection-viewport'));
  updateTool();update();
}

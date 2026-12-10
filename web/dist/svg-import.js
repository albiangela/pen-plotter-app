/* Import SVGs made in other programs (Inkscape, Illustrator, vpype, Affinity, Figma, code…).
   Each layer becomes one pen pass. Styles, CSS classes and <use> clones are resolved into
   plain presentation attributes so the rest of the studio only sees simple vector paths. */
const NS='http://www.w3.org/2000/svg', INK='http://www.inkscape.org/namespaces/inkscape', XLINK='http://www.w3.org/1999/xlink';
export const MAX_LAYERS=12;
const SHAPES=new Set(['path','polyline','polygon','line','circle','ellipse','rect']);
const GEOMETRY={path:['d'],polyline:['points'],polygon:['points'],line:['x1','y1','x2','y2'],
  circle:['cx','cy','r'],ellipse:['cx','cy','rx','ry'],rect:['x','y','width','height','rx','ry']};
const PAINT=['fill','stroke','stroke-width','stroke-linecap','stroke-linejoin','stroke-miterlimit','fill-rule',
  'opacity','fill-opacity','stroke-opacity'];
const STYLE=new Set([...PAINT,'display','visibility']);
const CONTAINERS=new Set(['g','a','switch','svg','symbol']);
const UNSUPPORTED={text:'text',image:'embedded images',foreignObject:'embedded content',video:'embedded content'};
const MM_PER={mm:1,cm:10,q:.25,in:25.4,pt:25.4/72,pc:25.4/6};
const PAPERS=[[148,210],[210,297],[297,420],[215.9,279.4],[215.9,355.6],[279.4,431.8]];
const paintPattern=/^(none|currentColor|[a-z]+|#[\da-f]{3,8}|rgba?\([\d.,%\s]+\))$/i;

/** Parse an SVG length. Returns {value, unit} with unit '' for unitless; null for % or invalid. */
export function parseLength(text) {
  const match=String(text ?? '').trim().match(/^([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)\s*(mm|cm|q|in|pt|pc|px)?$/i);
  return match ? {value:Number(match[1]),unit:(match[2] || '').toLowerCase()} : null;
}

/** Millimetres for a length; px and unitless lengths use pxPerInch (CSS: 96). */
export function lengthToMm(length, pxPerInch=96) {
  if(!length)return null;
  return length.unit in MM_PER ? length.value*MM_PER[length.unit] : length.value*25.4/pxPerInch;
}

function isPaper(width,height) {
  return PAPERS.some(([a,b])=>(Math.abs(width-a)<.6 && Math.abs(height-b)<.6) || (Math.abs(width-b)<.6 && Math.abs(height-a)<.6));
}

/** Page size in mm. Pixel sizes use 96 px/in unless only 72 px/in (Illustrator) gives a standard paper size. */
export function pageSize(widthText, heightText, viewBox) {
  let width=parseLength(widthText), height=parseLength(heightText);
  if(!width || !height) {
    if(!viewBox)throw new Error('This SVG has no page size. Give it a width and height, or a viewBox.');
    width={value:viewBox[2],unit:''};height={value:viewBox[3],unit:''};
  }
  if(!(width.value>0 && height.value>0))throw new Error('This SVG has an empty page size.');
  const pixels=!(width.unit in MM_PER) && !(height.unit in MM_PER);
  let pxPerInch=96;
  if(pixels && !isPaper(lengthToMm(width),lengthToMm(height)) && isPaper(lengthToMm(width,72),lengthToMm(height,72)))pxPerInch=72;
  return {width:lengthToMm(width,pxPerInch),height:lengthToMm(height,pxPerInch),pxPerInch,pixels,
    // Without a viewBox, one user unit is one CSS pixel of the declared size.
    userWidth:pixels ? width.value : lengthToMm(width)*96/25.4,userHeight:pixels ? height.value : lengthToMm(height)*96/25.4};
}

/** Parse `a:b; c:d` declarations. */
export function parseDeclarations(text) {
  const result={};
  for(const part of String(text ?? '').split(';')) {
    const index=part.indexOf(':');if(index<0)continue;
    const name=part.slice(0,index).trim().toLowerCase(),value=part.slice(index+1).replace(/!important/i,'').trim();
    if(name && value)result[name]=value;
  }
  return result;
}

/** Plain CSS rules from <style> text. At-rules and their blocks are skipped. */
export function parseCss(text) {
  const rules=[];let order=0;
  const source=String(text ?? '').replace(/\/\*[\s\S]*?\*\//g,'').replace(/@[^{;]*;/g,'');
  let depth=0,start=0,skipping=false,selector='';
  for(let i=0;i<source.length;i++) {
    const ch=source[i];
    if(ch==='{') {
      if(depth===0){selector=source.slice(start,i).trim();skipping=selector.startsWith('@');start=i+1;}
      depth++;
    } else if(ch==='}') {
      depth=Math.max(0,depth-1);
      if(depth===0) {
        if(!skipping) {
          const declarations=parseDeclarations(source.slice(start,i));
          for(const item of selector.split(',').map(s=>s.trim()).filter(Boolean))rules.push({selector:item,specificity:specificity(item),order:order++,declarations});
        }
        start=i+1;skipping=false;
      }
    }
  }
  return rules;
}

export function specificity(selector) {
  const ids=(selector.match(/#[\w-]+/g) || []).length, classes=(selector.match(/\.[\w-]+|\[[^\]]*\]|:(?!:)[\w-]+/g) || []).length;
  const tags=(selector.replace(/#[\w-]+|\.[\w-]+|\[[^\]]*\]|::?[\w-]+(\([^)]*\))?/g,' ').match(/[a-z][\w-]*/gi) || []).length;
  return ids*10000+classes*100+tags;
}

/** Inkscape label, Illustrator data-name / escaped id, or a fallback. */
export function layerName(element, fallback) {
  const label=element.getAttributeNS?.(INK,'label') || element.getAttribute('inkscape:label') || element.getAttribute('data-name');
  if(label)return label.trim().slice(0,80) || fallback;
  const id=element.getAttribute('id');
  if(!id || /^(g|layer|path)\d+$/i.test(id))return id ? id.replace(/^layer/i,'Layer ') : fallback;
  // Illustrator writes spaces as "_", other characters as "_xHH_", and duplicates with a "_N_" suffix.
  return id.replace(/_\d+_$/,'').replace(/_x([\da-f]{2})_|_/gi,(_,hex)=>hex ? String.fromCharCode(parseInt(hex,16)) : ' ').trim().slice(0,80) || fallback;
}

/** Expand simple internal entities (old Illustrator files declare namespaces this way). */
export function expandEntities(text) {
  const doctype=text.match(/<!DOCTYPE[^>[]*(\[([\s\S]*?)\])?\s*>/i);
  if(!doctype)return text;
  const entities=new Map();
  for(const [,name,value] of (doctype[2] || '').matchAll(/<!ENTITY\s+([\w.-]+)\s+"([^"]*)"\s*>/g)) {
    if(/[&<%]/.test(value))throw new Error('Use an SVG without nested entity declarations.');
    entities.set(name,value);
  }
  // The DOCTYPE is dropped, so external or parameter entities are never loaded or expanded.
  let body=text.replace(doctype[0],'');
  if(entities.size)body=body.replace(/&([\w.-]+);/g,(whole,name)=>entities.has(name) ? entities.get(name).replace(/"/g,'&quot;') : whole);
  return body;
}

const colorCache=new Map();
function hexColor(value) {
  if(!value || value==='none')return null;
  if(!colorCache.has(value))colorCache.set(value,parseColor(value));
  return colorCache.get(value);
}
function parseColor(value) {
  const text=value.trim().toLowerCase();
  if(/^#[\da-f]{6}$/.test(text))return text;
  if(/^#[\da-f]{3}$/.test(text))return '#'+[...text.slice(1)].map(c=>c+c).join('');
  const rgb=text.match(/^rgba?\(\s*([\d.]+%?)[\s,]+([\d.]+%?)[\s,]+([\d.]+%?)/);
  if(rgb)return '#'+rgb.slice(1,4).map(v=>Math.round(Math.min(255,v.endsWith('%') ? parseFloat(v)*2.55 : parseFloat(v))).toString(16).padStart(2,'0')).join('');
  if(typeof document!=='undefined') {
    const context=document.createElement('canvas').getContext('2d');
    if(context){context.fillStyle='#010203';context.fillStyle=text;if(context.fillStyle!=='#010203' && /^#[\da-f]{6}$/.test(context.fillStyle))return context.fillStyle;}
  }
  return text==='black' ? '#000000' : null;
}

function paint(value, key) {
  if(value==null || value==='inherit')return null;
  if(value==='transparent')return 'none';
  // Plotters draw outlines, not gradients or patterns: leave such fills empty, and draw such strokes in neutral ink.
  if(!paintPattern.test(value) || value==='currentColor')return key==='fill' && /^url\(/i.test(value) ? 'none' : '#000000';
  return value;
}

function readViewBox(text) {
  const box=text?.trim().split(/[\s,]+/).map(Number);
  return box && box.length===4 && box.every(Number.isFinite) && box[2]>0 && box[3]>0 ? box : null;
}

const formatNumber=value=>String(Number(value.toFixed(4)));
const PALETTE=['#1f1f1f','#c0392b','#2364aa','#2e8b57','#8e44ad','#d35400','#16a085','#7f8c8d'];

/**
 * Convert an SVG string into {title, width, height, passes:[{name, color, svg, marks}], warnings, mode}.
 * mode is 'layers' (named groups), 'colors' (grouped by stroke color) or 'single'.
 */
export function importSvg(text, fileName='Imported SVG') {
  if(typeof text!=='string' || new TextEncoder().encode(text).length>32*1024*1024)throw new Error('Use an SVG smaller than 32 MB.');
  const doc=new DOMParser().parseFromString(expandEntities(text),'image/svg+xml'), source=doc.documentElement;
  if(doc.querySelector('parsererror') || source.localName!=='svg' || source.namespaceURI!==NS)throw new Error('This file is not a valid SVG drawing.');
  const viewBox=readViewBox(source.getAttribute('viewBox'));
  const page=pageSize(source.getAttribute('width'),source.getAttribute('height'),viewBox);
  const box=viewBox || [0,0,page.userWidth,page.userHeight];
  const warnings=[], skipped={};
  if(page.pxPerInch===72)warnings.push('Page size read at 72 pixels per inch, as Illustrator writes it, because that gives a standard paper size.');
  else if(page.pixels && !isPaper(page.width,page.height))warnings.push('The page size is in pixels and was read at 96 per inch. If the size looks wrong, export the SVG in mm.');

  const rules=[...doc.getElementsByTagNameNS(NS,'style')].flatMap(style=>parseCss(style.textContent)).sort((a,b)=>a.specificity-b.specificity || a.order-b.order);
  function declared(element) {
    const result={};
    for(const name of STYLE)if(element.hasAttribute(name))result[name]=element.getAttribute(name).trim();
    for(const rule of rules) {
      let hit=false;try{hit=element.matches(rule.selector);}catch{/* Unsupported selector syntax. */}
      if(hit)for(const [name,value] of Object.entries(rule.declarations))if(STYLE.has(name))result[name]=value;
    }
    for(const [name,value] of Object.entries(parseDeclarations(element.getAttribute('style'))))if(STYLE.has(name))result[name]=value;
    return result;
  }
  function note(kind){skipped[kind]=(skipped[kind] || 0)+1;}

  const layers=[], hiddenLayers=[], topGroups=new Map();
  function convert(element, depth, hidden, inLayer, viaUse=false) {
    if(element.namespaceURI!==NS)return null;
    const name=element.localName;
    if(name in UNSUPPORTED){note(UNSUPPORTED[name]);return null;}
    if(!SHAPES.has(name) && !CONTAINERS.has(name) && name!=='use')return null;
    if(name==='symbol' && !viaUse)return null;
    const style=declared(element);
    const layer=element.getAttributeNS(INK,'groupmode')==='layer' && !inLayer;
    if(style.display==='none') {if(layer)hiddenLayers.push(layerName(element,'Unnamed layer'));return null;}
    if(style.visibility==='hidden' || style.visibility==='collapse')hidden=true;
    else if(style.visibility==='visible')hidden=false;
    let transform=(element.getAttribute('transform') || '').trim();
    if(name==='svg' && depth>0)transform=`${transform} translate(${Number(element.getAttribute('x')) || 0} ${Number(element.getAttribute('y')) || 0})`.trim();
    if(name==='use') {
      const href=element.getAttribute('href') || element.getAttributeNS(XLINK,'href') || '';
      const target=href.startsWith('#') ? doc.getElementById(href.slice(1)) : null;
      if(!target || depth>12){note(href.startsWith('#') ? 'broken references' : 'linked files');return null;}
      if(target.contains(element)){note('broken references');return null;}
      const group=document.createElementNS(NS,'g');
      const shift=`translate(${Number(element.getAttribute('x')) || 0} ${Number(element.getAttribute('y')) || 0})`;
      const full=`${transform} ${shift}`.trim();
      if(full)group.setAttribute('transform',full);
      applyPaint(group,style);
      const child=convert(target,depth+1,hidden,inLayer,true);
      if(child)group.append(child);
      return group.childElementCount ? group : null;
    }
    if(element.hasAttribute('clip-path') || element.hasAttribute('mask') || style['clip-path'])note('clipping or masks (ignored)');
    if(SHAPES.has(name)) {
      if(hidden)return null;
      const copy=document.createElementNS(NS,name);
      for(const key of GEOMETRY[name])if(element.hasAttribute(key))copy.setAttribute(key,element.getAttribute(key));
      if(transform)copy.setAttribute('transform',transform);
      applyPaint(copy,style);
      return copy;
    }
    const copy=document.createElementNS(NS,'g');
    if(transform)copy.setAttribute('transform',transform);
    applyPaint(copy,style);
    for(const child of element.children) {
      const converted=convert(child,depth+1,hidden,inLayer || layer);
      if(converted)copy.append(converted);
    }
    if(!copy.childElementCount)return null;
    if(layer)layers.push({node:copy,name:layerName(element,`Layer ${layers.length+1}`)});
    else if(depth<=3)topGroups.set(copy,element);
    return copy;
  }
  function applyPaint(copy, style) {
    for(const key of PAINT) {
      if(!(key in style))continue;
      const value=['fill','stroke'].includes(key) ? paint(style[key],key) : style[key].replace(/[^\w.%+-]/g,'');
      if(value)copy.setAttribute(key,value);
    }
  }

  const root=document.createElementNS(NS,'svg');
  root.setAttribute('width',`${formatNumber(page.width)}mm`);root.setAttribute('height',`${formatNumber(page.height)}mm`);
  root.setAttribute('viewBox',box.map(formatNumber).join(' '));
  const ratio=source.getAttribute('preserveAspectRatio');
  if(ratio && /^[\w\s]+$/.test(ratio))root.setAttribute('preserveAspectRatio',ratio);
  applyPaint(root,declared(source));
  for(const child of source.children) {const converted=convert(child,1,false,false);if(converted)root.append(converted);}
  const shapes=[...SHAPES].join(',');
  if(!root.querySelector(shapes))throw new Error('This SVG contains no lines or shapes to plot. Convert text and objects to paths first.');
  for(const [kind,count] of Object.entries(skipped))warnings.push(kind==='text' ? `Skipped ${count.toLocaleString()} text ${count===1 ? 'element' : 'elements'}: convert text to paths to plot it.` : `Skipped ${kind} (${count.toLocaleString()}).`);
  if(hiddenLayers.length)warnings.push(`Hidden layers left out: ${hiddenLayers.join(', ')}.`);

  let mode='layers', groups=layers.map(item=>item.node), names=layers.map(item=>item.name);
  if(groups.length<1) {
    // No Inkscape layers: use the top-level groups (Illustrator, Affinity, Figma), unwrapping single wrappers.
    let container=root;
    while(container.children.length===1 && container.firstElementChild.localName==='g')container=container.firstElementChild;
    const candidates=[...container.children].filter(node=>node.localName==='g' && node.querySelector(shapes));
    if(candidates.length>=2) {
      groups=candidates;
      names=candidates.map((node,index)=>{const original=topGroups.get(node);return original ? layerName(original,`Group ${index+1}`) : `Group ${index+1}`;});
      mode='groups';
    }
  }
  const title=fileName.replace(/\.svg$/i,'');
  const marks=node=>node.querySelectorAll(shapes).length;
  const serialize=node=>new XMLSerializer().serializeToString(node);
  let passes=[];
  if(groups.length) {
    // Clone the whole page per layer so outer transforms and styles stay in place.
    const paths=groups.map(node=>{const path=[];for(let item=node;item!==root;item=item.parentElement)path.unshift([...item.parentElement.children].indexOf(item));return path;});
    const locate=(copy,path)=>path.reduce((node,index)=>node.children[index],copy);
    for(const [index,path] of paths.entries()) {
      const copy=root.cloneNode(true), keep=locate(copy,path);
      for(const other of paths.filter((_,i)=>i!==index).map(p=>locate(copy,p)))if(!other.contains(keep))other.remove();
      prune(copy,shapes,keep);
      passes.push({name:names[index],svg:copy,marks:marks(keep)});
    }
    const rest=root.cloneNode(true);
    for(const node of paths.map(p=>locate(rest,p)))node.remove();
    prune(rest,shapes);
    if(marks(rest))passes.push({name:'Lines outside layers',svg:rest,marks:marks(rest)});
  } else {
    // Single-layer files: group by ink color, as generative tools often colour-code pens.
    const byColor=new Map();
    for(const [index,mark] of [...root.querySelectorAll(shapes)].entries()) {
      const color=markColor(mark) || 'none';
      if(!byColor.has(color))byColor.set(color,[]);
      byColor.get(color).push(index);
    }
    if(byColor.size>=2 && byColor.size<=MAX_LAYERS) {
      mode='colors';
      for(const [color,indices] of byColor) {
        const copy=root.cloneNode(true), keep=new Set(indices);
        [...copy.querySelectorAll(shapes)].forEach((mark,index)=>{if(!keep.has(index))mark.remove();});
        prune(copy,shapes);
        passes.push({name:color==='none' ? 'Unstyled lines' : `Ink ${color}`,svg:copy,marks:indices.length});
      }
    } else {
      mode='single';
      passes.push({name:'Imported lines',svg:root,marks:marks(root)});
    }
  }
  passes=passes.filter(pass=>pass.marks>0);
  if(passes.length>MAX_LAYERS)throw new Error(`This SVG has ${passes.length} layers. Merge them into at most ${MAX_LAYERS} before importing.`);
  return {title,width:page.width,height:page.height,mode,warnings,
    passes:passes.map((pass,index)=>({name:pass.name,marks:pass.marks,color:dominantColor(pass.svg,shapes) || PALETTE[index%PALETTE.length],svg:serialize(pass.svg)}))};
}

function prune(root, shapes, keep=null) {
  // Remove groups left empty after taking other layers out (never the kept layer's ancestors).
  for(const group of [...root.querySelectorAll('g')].reverse())if(!group.querySelector(shapes) && !(keep && (group===keep || group.contains(keep))))group.remove();
}

function inheritedValue(node, name) {
  for(let item=node;item;item=item.parentElement)if(item.hasAttribute?.(name))return item.getAttribute(name);
  return null;
}

function markColor(mark) {
  const stroke=inheritedValue(mark,'stroke');
  if(stroke && stroke!=='none')return hexColor(stroke) || stroke;
  const fill=inheritedValue(mark,'fill') ?? 'black';
  return fill!=='none' ? hexColor(fill) || fill : null;
}

function dominantColor(root, shapes) {
  const counts=new Map();
  for(const mark of root.querySelectorAll(shapes)) {
    const color=hexColor(markColor(mark));
    if(color)counts.set(color,(counts.get(color) || 0)+1);
  }
  return [...counts].sort((a,b)=>b[1]-a[1])[0]?.[0] ?? null;
}

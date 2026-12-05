import {STROKE_FONTS} from './stroke-fonts.js';
import {FORMATS,MACHINES} from './paper-guides.js';

const number = (value,min,max,label)=>{
  if (!Number.isFinite(value) || value<min || value>max) throw new Error(`${label} must be from ${min} to ${max}.`);
  return value;
};
const round = value=>Number(value.toFixed(4));

function normalizedText(text) {
  if (typeof text!=='string' || text.length>5000) throw new Error('Use up to 5,000 characters for one page.');
  const aliases={'‘':"'",'’':"'",'…':'...','−':'-'};
  return text.normalize('NFC').replace(/\r\n?/g,'\n').replace(/\t/g,'    ').replace(/[‘’…−]/g,char=>aliases[char]);
}

// Measure strokes as well as advance widths so cursive overhangs are never cropped.
function measureLine(text,font,scale,spacing) {
  let cursor=0, minX=0, maxX=0, ascent=0, descent=0;
  const characters=[...text];
  for (const [index,char] of characters.entries()) {
    const glyph=font.glyphs[char];
    if (glyph.bounds) {
      const [x0,y0,x1,y1]=glyph.bounds;
      minX=Math.min(minX,cursor+x0*scale);maxX=Math.max(maxX,cursor+x1*scale);
      ascent=Math.max(ascent,y1*scale);descent=Math.max(descent,-y0*scale);
    }
    cursor+=glyph.advance*scale+(index<characters.length-1 ? spacing : 0);
  }
  return {text,minX,width:Math.max(cursor,maxX)-minX,ascent,descent};
}

function wrapLines(text,measure,width,wrap) {
  const lines=[];
  for (const paragraph of text.split('\n')) {
    if (!wrap || !paragraph) {lines.push(measure(paragraph));continue;}
    let remaining=[...paragraph];
    while (remaining.length) {
      // The fit predicate is monotonic: bearings, advances and spacing are nonnegative in width.
      let low=0,high=remaining.length;
      while (low<high) {
        const mid=Math.ceil((low+high)/2);
        if (measure(remaining.slice(0,mid).join('')).width<=width+1e-8) low=mid;
        else high=mid-1;
      }
      if (!low) throw new Error('A character is wider than the writing area. Reduce letter height or margins.');
      if (low===remaining.length) {lines.push(measure(remaining.join('')));break;}
      const space=remaining.slice(0,low+1).lastIndexOf(' ');
      const end=space>0 ? space : low;
      lines.push(measure(remaining.slice(0,end).join('').trimEnd()));
      remaining=remaining.slice(end);
      while (remaining[0]===' ') remaining.shift();
    }
  }
  return lines;
}

export function buildText({text='',font:fontId='simple',paper='A4',orientation='portrait',
    model='A4',height=5,lineSpacing=1.8,letterSpacing=0,margin=15,offsetX=0,offsetY=0,
    align='left',wrap=true,stroke=.3,color='#1e293b'}={}) {
  const font=Object.hasOwn(STROKE_FONTS,fontId) ? STROKE_FONTS[fontId] : null;
  const format=FORMATS.find(item=>item.id===paper),limits=Object.hasOwn(MACHINES,model) ? MACHINES[model] : null;
  if (!font) throw new Error('Choose a lettering style.');
  if (!format || !limits || !['portrait','landscape'].includes(orientation)) throw new Error('Choose a paper size, orientation and machine.');
  if (format.width>limits[0] || format.height>limits[1]) throw new Error('This paper exceeds the selected machine. Choose a smaller page or the A3 model.');
  if (!['left','center','right'].includes(align)) throw new Error('Choose left, center or right alignment.');
  if (!/^#[0-9a-f]{6}$/i.test(color)) throw new Error('Choose a six-digit ink color.');
  number(height,1,40,'Capital letter height (mm)');number(lineSpacing,1,4,'Line spacing');
  number(letterSpacing,0,10,'Extra letter spacing (mm)');number(margin,0,80,'Margin (mm)');
  number(offsetX,0,430,'Horizontal offset (mm)');number(offsetY,0,430,'Vertical offset (mm)');
  number(stroke,.1,2,'Pen width (mm)');
  const content=normalizedText(text);
  if (!content.trim()) throw new Error('Type some text to see its pen paths.');
  const missing=[...new Set([...content].filter(char=>char!=='\n' && !Object.hasOwn(font.glyphs,char)))];
  if (missing.length) throw new Error(`This font does not include: ${missing.slice(0,8).map(char=>`${char} (U+${char.codePointAt(0).toString(16).toUpperCase()})`).join(', ')}. Change those characters or choose another style.`);
  const [width,pageHeight]=orientation==='landscape' ? [format.width,format.height] : [format.height,format.width];
  const inset=Math.max(.1,stroke/2), left=margin+offsetX+inset, top=margin+offsetY+inset;
  const right=width-margin-inset,bottom=pageHeight-margin-inset, available=right-left;
  if (available<=0 || top>=bottom) throw new Error('Margins and offsets leave no writing area.');
  const scale=height/font.capHeight, measure=value=>measureLine(value,font,scale,letterSpacing);
  const lines=wrapLines(content,measure,available,wrap);
  if (lines.some(line=>line.width>available+1e-7)) throw new Error('Text is too wide. Turn on word wrap, reduce letter height, or change the page layout.');
  const ascent=Math.max(height,...lines.map(line=>line.ascent)),descent=Math.max(0,...lines.map(line=>line.descent));
  const blockHeight=ascent+(lines.length-1)*height*lineSpacing+descent;
  if (top+blockHeight>bottom+1e-7) throw new Error('Text is too tall for one page. Reduce letter height or line spacing, or split it into separate pages.');
  const paths=[], baselines=[];
  for (const [lineIndex,line] of lines.entries()) {
    const x=left+(available-line.width)*({left:0,center:.5,right:1}[align])-line.minX;
    const baseline=top+ascent+lineIndex*height*lineSpacing;
    baselines.push(baseline);
    let cursor=x;
    for (const char of line.text) {
      const glyph=font.glyphs[char];
      for (const path of glyph.paths) paths.push(path.map(([px,py])=>[round(cursor+px*scale),round(baseline-py*scale)]));
      cursor+=glyph.advance*scale+letterSpacing;
    }
  }
  // Never rely on clipping: a clipped path could change a word without a visible error.
  if (paths.some(path=>path.some(([x,y])=>x<left-.0001 || x>right+.0001 || y<top-.0001 || y>bottom+.0001))) throw new Error('Some strokes exceed the writing area. Adjust the page layout.');
  if (!paths.length) throw new Error('This text contains no drawable strokes.');
  let drawLength=0;
  for (const path of paths) for(let i=1;i<path.length;i++) drawLength+=Math.hypot(path[i][0]-path[i-1][0],path[i][1]-path[i-1][1]);
  const svg=`<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="${width}mm" height="${pageHeight}mm" viewBox="0 0 ${width} ${pageHeight}"><title>Photo / Ink text · ${font.label}</title><g fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round">${paths.map(path=>`<polyline points="${path.map(point=>point.join(',')).join(' ')}"/>`).join('')}</g></svg>`;
  return {svg,paths,lines:lines.map(line=>line.text),baselines,width,height:pageHeight,letterHeight:height,
          drawLength,font:fontId,fontLabel:font.label,model,color,paper,blockHeight};
}

export function setupTextWriter({download,onSend,onChange}) {
  const $=id=>document.getElementById(id);
  let drawing=null;
  $('text-local-help').hidden=Boolean(document.querySelector('meta[name="photo-ink-local"]'));
  for (const [id,font] of Object.entries(STROKE_FONTS)) $('text-font').append(new Option(font.label,id));
  for (const format of FORMATS) $('text-paper').append(new Option(format.label,format.id));
  $('text-paper').value='A4';
  function paintPreview() {
    if (!drawing) {$('text-preview').replaceChildren();return;}
    $('text-preview').innerHTML=drawing.svg;
    let width=drawing.width,height=drawing.height;
    if ($('text-preview-mode').value==='detail') {
      let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;
      for (const path of drawing.paths) for (const [x,y] of path) {
        x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);
      }
      const padding=Math.max(2,drawing.letterHeight/2);
      width=x1-x0+padding*2;height=y1-y0+padding*2;
      const svg=$('text-preview').querySelector('svg');
      svg.setAttribute('viewBox',`${x0-padding} ${y0-padding} ${width} ${height}`);
      svg.setAttribute('width',`${width}mm`);svg.setAttribute('height',`${height}mm`);
    }
    $('text-preview').style.setProperty('--text-page-ratio',width/height);
  }
  function update(invalidate=true) {
    drawing=null;$('text-send').dataset.valid='false';
    try {
      drawing=buildText({text:$('text-content').value,font:$('text-font').value,paper:$('text-paper').value,
        orientation:$('text-orientation').value,model:$('text-model').value,height:$('text-height').valueAsNumber,
        lineSpacing:$('text-line-spacing').valueAsNumber,letterSpacing:$('text-letter-spacing').valueAsNumber,
        margin:$('text-margin').valueAsNumber,offsetX:$('text-offset-x').valueAsNumber,offsetY:$('text-offset-y').valueAsNumber,
        align:$('text-align').value,wrap:$('text-wrap').checked,stroke:$('text-stroke').valueAsNumber,color:$('text-color').value});
      paintPreview();
      $('text-summary').textContent=`${drawing.width} × ${drawing.height} mm · ${drawing.lines.length} ${drawing.lines.length===1 ? 'line' : 'lines'} · ${drawing.letterHeight} mm capitals · ${drawing.paths.length.toLocaleString()} pen strokes`;
      $('text-download').disabled=false;$('text-send').dataset.valid='true';
    } catch (error) {
      $('text-preview').replaceChildren();$('text-summary').textContent=error.message;$('text-download').disabled=true;
    }
    onChange?.(invalidate);
  }
  for (const id of ['text-content','text-height','text-line-spacing','text-letter-spacing','text-margin','text-offset-x','text-offset-y','text-stroke','text-color']) $(id).addEventListener('input',()=>update());
  for (const id of ['text-font','text-paper','text-orientation','text-model','text-align','text-wrap']) $(id).addEventListener('change',()=>update());
  $('text-preview-mode').addEventListener('change',paintPreview);
  $('text-open').addEventListener('click',()=>{
    const changed=$('text-model').value!==$('machine-model').value;
    $('text-model').value=$('machine-model').value;
    update(changed);$('text-dialog').showModal();
  });
  $('text-close').addEventListener('click',()=>$('text-dialog').close());
  $('text-sample').addEventListener('click',()=>{$('text-content').value='Hello, world!\nWritten with a pen.';update();});
  $('text-download').addEventListener('click',()=>{
    if (drawing) download(new Blob([drawing.svg],{type:'image/svg+xml'}),`text-${drawing.font}-${drawing.paper.toLowerCase()}.svg`);
  });
  $('text-send').addEventListener('click',()=>{
    if (drawing) {$('text-dialog').close();onSend(drawing);}
  });
}

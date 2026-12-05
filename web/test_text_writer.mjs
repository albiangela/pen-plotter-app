import assert from 'node:assert/strict';
import {test} from 'node:test';
import {buildText} from './dist/text-writer.js';

const extent=paths=>{
  const points=paths.flat();
  return {x0:Math.min(...points.map(p=>p[0])),x1:Math.max(...points.map(p=>p[0])),
          y0:Math.min(...points.map(p=>p[1])),y1:Math.max(...points.map(p=>p[1]))};
};
test('both lettering styles use actual millimetre capital heights and vector strokes',()=>{
  for (const font of ['simple','cursive']) for (const height of [2,5,12]) {
    const drawing=buildText({text:'H',font,height});
    const bounds=extent(drawing.paths);
    assert.ok(Math.abs(bounds.y1-bounds.y0-height)<.0002);
    assert.equal(drawing.width,210);assert.equal(drawing.height,297);
    assert.match(drawing.svg,/width="210mm" height="297mm" viewBox="0 0 210 297"/);
    assert.doesNotMatch(drawing.svg,/<(?:text|image|script)\b|href=|DOCTYPE/);
    assert.ok(drawing.paths.every(path=>path.length>=2));
  }
  assert.notDeepEqual(buildText({text:'Hello',font:'simple'}).paths,buildText({text:'Hello',font:'cursive'}).paths);
});

test('explicit lines, blank lines, accents and punctuation survive layout',()=>{
  for (const font of ['simple','cursive']) {
    const text='Héllo, Straße — €5!\n\nÇàæ “ÄÖÜ”';
    const result=buildText({text,font,height:4,lineSpacing:2});
    assert.deepEqual(result.lines,text.split('\n'));
    assert.equal(result.baselines[1]-result.baselines[0],8);
    assert.equal(result.baselines[2]-result.baselines[1],8);
    assert.ok(result.drawLength>0);
    assert.deepEqual(buildText({text:'It’s…\r\nCafe\u0301',font}).lines,["It's...",'Café']);
  }
});

test('word wrapping and long-word wrapping preserve every printable character',()=>{
  const text='A line of words that should wrap over several lines on this small sheet.';
  const result=buildText({text,paper:'A6',height:6});
  assert.ok(result.lines.length>1);
  assert.equal(result.lines.join(' '),text);
  const word='ABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZ';
  assert.equal(buildText({text:word,paper:'A6',height:4}).lines.join(''),word);
  assert.throws(()=>buildText({text,paper:'A6',height:6,wrap:false}),/too wide/);
});

test('alignment, offsets and portrait/landscape use the complete paper canvas',()=>{
  const left=buildText({text:'Hello',font:'cursive'});
  const center=buildText({text:'Hello',font:'cursive',align:'center'});
  const right=buildText({text:'Hello',font:'cursive',align:'right'});
  assert.ok(extent(left.paths).x0<extent(center.paths).x0);
  assert.ok(extent(center.paths).x0<extent(right.paths).x0);
  assert.ok(extent(right.paths).x1<=210-15);
  const moved=buildText({text:'Hello',font:'cursive',offsetX:10,offsetY:12});
  for (let i=0;i<left.paths.length;i++) for (let j=0;j<left.paths[i].length;j++) {
    assert.ok(Math.abs(moved.paths[i][j][0]-left.paths[i][j][0]-10)<.0002);
    assert.ok(Math.abs(moved.paths[i][j][1]-left.paths[i][j][1]-12)<.0002);
  }
  const large=buildText({text:'A3',paper:'A3',model:'A3',orientation:'landscape'});
  assert.equal(large.width,420);assert.equal(large.height,297);
  assert.throws(()=>buildText({text:'A3',paper:'A3',model:'A4'}),/exceeds/);
});

test('invalid input, overflow and unsupported characters fail instead of disappearing',()=>{
  for (const settings of [{text:''},{text:'  \n '},{text:'🦈'},{text:'A'.repeat(5001)},
    {text:'Hello',font:'__proto__'},{text:'Hello',model:'constructor'},
    {text:'A\n'.repeat(100)},{text:'Hello',margin:80,paper:'A6'},
    {text:'Hello',offsetX:400},{text:'Hello',offsetY:400},{text:'Hello',height:NaN},
    {text:'Hello',height:Infinity},{text:'Hello',height:null},{text:'Hello',color:'red"/>'}]) {
    assert.throws(()=>buildText(settings),undefined,JSON.stringify(settings));
  }
  const result=buildText({text:'<script>alert(1)</script>',height:3});
  assert.doesNotMatch(result.svg,/<script|<text|alert\(/);
});

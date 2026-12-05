import assert from 'node:assert/strict';
import {test} from 'node:test';
import {buildGuide, fitsMachine, FORMATS} from './dist/paper-guides.js';

test('all supported outlines and labels stay inside real A4/A3 travel',()=>{
  for (const [model, travel] of Object.entries({A4:[11.81*25.4,8.58*25.4],A3:[16.93*25.4,11.69*25.4]})) {
    const formats = FORMATS.filter(f=>fitsMachine(f,model));
    for (const labels of [true,false]) {
      const guide = buildGuide(model,formats.map(f=>f.id),labels);
      for (const [x,y] of guide.paths.flat()) assert.ok(x>=0 && y>=0 && x<=travel[0] && y<=travel[1],`${model}: ${x},${y}`);
      assert.equal(guide.frames.length,formats.length);
      assert.match(guide.svg,new RegExp(`width="${guide.width}mm" height="${guide.height}mm" viewBox="0 0 ${guide.width} ${guide.height}"`));
      assert.doesNotMatch(guide.svg,/<(?:image|text)\b/);
    }
  }
});

test('nested frames retain true paper dimensions and a shared origin',()=>{
  const guide = buildGuide('A3',['A3','A4','A5'],false,false);
  for (const [index,[width,height]] of [[420,297],[297,210],[210,148]].entries()) {
    assert.deepEqual(guide.paths[index+1],[[.1,height-.1],[width-.1,height-.1],[width-.1,.1]]);
  }
  assert.equal(guide.paths.length,4); // shared top and left edges are drawn once
  const small = buildGuide('A3',['A5'],false,false);
  assert.equal(small.width,guide.width);
  assert.deepEqual(small.paths[1],guide.paths[3]); // no fitting or centering a smaller sheet
});

test('oversized formats cannot be drawn, and the calibration ruler is 100 mm',()=>{
  assert.throws(()=>buildGuide('A4',['A3']));
  assert.throws(()=>buildGuide('A3',['tabloid']));
  assert.throws(()=>buildGuide('A3',[]));
  assert.throws(()=>buildGuide('A3',['unknown']));
  assert.throws(()=>buildGuide('invalid',['A4']));
  const guide = buildGuide('A4',['letter']);
  assert.ok(guide.paths.some(path=>JSON.stringify(path)===JSON.stringify([[10,20],[110,20]])));
});

test('ruler length and text labels can be selected independently',()=>{
  const outline = buildGuide('A4',['A5'],false,false);
  for (const length of [10,100]) {
    const bareRuler = buildGuide('A4',['A5'],false,true,length);
    assert.deepEqual(bareRuler.paths,[...outline.paths,
      [[10,20],[10+length,20]],[[10,18],[10,22]],[[10+length,18],[10+length,22]]]);
    const withLabels = buildGuide('A4',['A5'],true,true,length);
    assert.ok(withLabels.paths.length>bareRuler.paths.length);
    const labelsOnly = buildGuide('A4',['A5'],true,false,length);
    assert.ok(labelsOnly.paths.length>outline.paths.length);
    assert.ok(!labelsOnly.paths.some(path=>JSON.stringify(path)===JSON.stringify([[10,20],[10+length,20]])));
  }
  assert.throws(()=>buildGuide('A4',['A5'],false,true,0));
  assert.throws(()=>buildGuide('A4',['A5'],false,true,1000));
});

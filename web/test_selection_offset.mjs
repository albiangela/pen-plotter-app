import test from 'node:test';
import assert from 'node:assert/strict';
import {offsetFits,offsetLabel,offsetVector} from './dist/selection-offset.js';

test('millimetre offsets stay constant across zoom and scaled SVG viewBoxes',()=>{
  assert.deepEqual(offsetVector({a:2,b:0,c:0,d:2},2,1.5,-.5),{x:1.5,y:-.5});
  assert.deepEqual(offsetVector({a:8,b:0,c:0,d:8},8,1.5,-.5),{x:1.5,y:-.5});
  assert.deepEqual(offsetVector({a:1,b:0,c:0,d:1},2,1.5,-.5),{x:3,y:-1});
});

test('rotation and nonuniform root transforms still move along page axes',()=>{
  const matrix={a:0,b:4,c:-2,d:0},pixelScale=2;
  const offset=offsetVector(matrix,pixelScale,3,-2);
  assert.equal(matrix.a*offset.x+matrix.c*offset.y,3*pixelScale);
  assert.equal(matrix.b*offset.x+matrix.d*offset.y,-2*pixelScale);
});

test('invalid inputs cannot become zero or unbounded movements',()=>{
  const identity={a:1,b:0,c:0,d:1};
  for(const value of [NaN,Infinity,-51,51])assert.throws(()=>offsetVector(identity,1,value,0),/between/);
  assert.throws(()=>offsetVector({a:0,b:0,c:0,d:0},1,1,1),/preview/);
  assert.throws(()=>offsetVector(identity,0,1,1),/preview/);
});

test('page checks include all four edges and use the shifted geometry',()=>{
  const bounds=[1,2,99,198];
  assert.equal(offsetFits(bounds,1,2,100,200),true);
  assert.equal(offsetFits(bounds,-1,-2,100,200),true);
  for(const [x,y] of [[-1.1,0],[1.1,0],[0,-2.1],[0,2.1]])assert.equal(offsetFits(bounds,x,y,100,200),false);
  assert.equal(offsetLabel(1.5,-.5),'X +1.5 mm · Y -0.5 mm');
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {nearestPolyline} from './dist/line-selector.js';

test('overlapping hit areas choose the closest line, independent of SVG order',()=>{
  const lines=[0,1,2].map(index=>({index,points:[0,index,100,index],bounds:[0,index,100,index]}));
  assert.equal(nearestPolyline(lines,50,.1,8),0);
  assert.equal(nearestPolyline([...lines].reverse(),50,.1,8),0);
  assert.equal(nearestPolyline(lines,50,1.9,8),2);
  assert.equal(nearestPolyline(lines,50,20,8),null);
});

test('picking follows segments and endpoints, including coincident points',()=>{
  const lines=[{index:4,points:[10,10,20,20,20,20,30,10],bounds:[10,10,30,20]}];
  assert.equal(nearestPolyline(lines,15,15,1),4);
  assert.equal(nearestPolyline(lines,20,20,1),4);
  assert.equal(nearestPolyline(lines,10,8,1),null);
  assert.equal(nearestPolyline(lines,9.5,9.5,1),4);
});

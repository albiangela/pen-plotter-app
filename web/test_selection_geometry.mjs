import test from 'node:test';
import assert from 'node:assert/strict';
import {applySelection,boxHits,brushHits} from './dist/selection-geometry.js';

const line=(index,points,connected=true)=>({index,points,connected,bounds:[
  Math.min(...points.filter((_,i)=>!(i%2))),Math.min(...points.filter((_,i)=>i%2)),
  Math.max(...points.filter((_,i)=>!(i%2))),Math.max(...points.filter((_,i)=>i%2))]});

test('a box grabs crossing strokes with both endpoints outside, in either drag direction',()=>{
  const paths=[line(0,[-10,0,10,0]),line(1,[0,-10,0,10]),line(2,[-10,5,10,5])];
  assert.deepEqual(boxHits(paths,{x:-1,y:-1},{x:1,y:1}),[0,1]);
  assert.deepEqual(boxHits(paths,{x:1,y:1},{x:-1,y:-1}),[0,1]);
  assert.deepEqual(boxHits(paths,{x:10,y:0},{x:11,y:1}),[0]);
});

test('selection follows actual segments rather than enclosing bounds or gaps',()=>{
  const paths=[line(0,[-10,-10,-10,10,10,10,10,-10]),line(1,[-10,0,10,0],false)];
  assert.deepEqual(boxHits(paths,{x:-1,y:-1},{x:1,y:1}),[]);
  assert.deepEqual(brushHits(paths,{x:-1,y:0},{x:1,y:0},1),[]);
});

test('a fast brush sweep catches every crossed line, including endpoints and single points',()=>{
  const paths=[line(0,[-10,0,10,0]),line(1,[-10,4,10,4]),line(2,[1,7]),line(3,[4,7]),line(4,[-10,0,-10,0])];
  assert.deepEqual(brushHits(paths,{x:0,y:-5},{x:0,y:8},1),[0,1,2]);
  assert.deepEqual(brushHits(paths,{x:0,y:8},{x:0,y:-5},1),[0,1,2]);
  assert.deepEqual(brushHits(paths,{x:-10,y:0},{x:-10,y:0},0),[0,4]);
});

test('brush distance handles parallel strokes and endpoint caps',()=>{
  const paths=[line(0,[0,0,10,0])];
  assert.deepEqual(brushHits(paths,{x:2,y:2},{x:8,y:2},2),[0]);
  assert.deepEqual(brushHits(paths,{x:2,y:2.1},{x:8,y:2.1},2),[]);
  assert.deepEqual(brushHits(paths,{x:11,y:1},{x:11,y:1},1.5),[0]);
});

test('add and remove preserve the original selection and unaffected lines',()=>{
  const original=new Set([1,4]);
  assert.deepEqual([...applySelection(original,[2,4])],[1,4,2]);
  assert.deepEqual([...applySelection(original,[2,4],true)],[1]);
  assert.deepEqual([...original],[1,4]);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {formatDuration,timerDisplay} from './dist/plot-timer.js';

test('duration formatting keeps hours and rounds remaining time upward',()=>{
  assert.equal(formatDuration(59.9),'00:59');
  assert.equal(formatDuration(59.9,true),'01:00');
  assert.equal(formatDuration(3661.9),'1:01:01');
  assert.equal(formatDuration(360000),'100:00:00');
  for (const value of [null,undefined,NaN,Infinity,-1]) assert.equal(formatDuration(value),'—');
});

const job=()=>({status:'running',index:0,passes:[{},{}],timing:{
  elapsed_seconds:61,remaining_seconds:122.3,pass_elapsed_seconds:61,pass_remaining_seconds:50.1,
  running:true,partial:false,over_estimate:false,has_estimate:true
}});

test('timer presents total and current pen time with pause and pen-change notes',()=>{
  const drawing=job();
  let display=timerDisplay(drawing,'plot');
  assert.equal(display.elapsed,'01:01');
  assert.equal(display.remaining,'~ 02:03');
  assert.equal(display.pass,'Pen 1 of 2 · 01:01 elapsed · ~ 00:51 remaining');
  drawing.status='paused';
  assert.match(timerDisplay(drawing).note,/Timer paused/);
  drawing.status='awaiting_pen';drawing.index=1;
  assert.match(timerDisplay(drawing).note,/pen change/);
  assert.match(timerDisplay(drawing,'home').note,/returning home/);
});

test('unknown, overrun and recovered timing never imply a finished drawing',()=>{
  const drawing=job();
  drawing.timing.remaining_seconds=null;drawing.timing.has_estimate=false;
  assert.equal(timerDisplay(drawing).remaining,'—');
  assert.match(timerDisplay(drawing).note,/Estimate before Send/);
  drawing.timing.over_estimate=true;
  assert.equal(timerDisplay(drawing).remaining,'Over estimate');
  assert.match(timerDisplay(drawing).note,/driver to confirm/);
  drawing.timing.partial=true;
  assert.equal(timerDisplay(drawing).elapsed,'≥ 01:01');
  assert.match(timerDisplay(drawing).note,/lower bound/);
  drawing.status='interrupted';
  assert.match(timerDisplay(drawing).note,/unfinished/);
  drawing.timing=null;
  assert.equal(timerDisplay(drawing).elapsed,'—');
  assert.match(timerDisplay(drawing).note,/unavailable/);
});

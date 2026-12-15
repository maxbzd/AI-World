import { test } from 'node:test';
import assert from 'node:assert/strict';
import { districtCamera } from '../../../viewer/kyiv/follow-camera.js';

function fixture(t, quiet = false) {
  const api = { ready: false, errors: [] }, frames = new Map();
  const timers = new Map(), cuts = [], turns = [], covers = [];
  let seq = 0, done = 0, failed = 0;
  t.mock.method(globalThis, 'setTimeout', fn => (timers.set(++seq,fn),seq));
  t.mock.method(globalThis, 'clearTimeout', n => timers.delete(n));
  const add = (fn) => (frames.set(++seq,fn),seq);
  const remove = n => frames.delete(n);
  globalThis.requestAnimationFrame = add;
  globalThis.cancelAnimationFrame = remove;
  t.after(() => {
    delete globalThis.requestAnimationFrame;
    delete globalThis.cancelAnimationFrame;
  });
  const controller = districtCamera({ api, reduced: () => quiet, veil: on => covers.push(on),
    fly(x,z,r,az,tilt) { cuts.push({ x,z,r,az,tilt }); Object.assign(api,{x,z,r}); },
    turn: a => turns.push(a), failed: () => failed++ });
  function tick(ms) {
    const callbacks = [...timers.values(),...frames.values()];
    timers.clear();
    frames.clear();
    callbacks.forEach(fn => fn(performance.now()+ms));
  }
  const jump = x => controller.show({x,z:4000,name:'district'}, () => done++);
  return { api, frames, timers, cuts, turns, covers, tick, jump, stop:controller.stop,
    done:()=>done, failed:()=>failed };
}

test('reduced motion jumps once without veil, orbit or timer', t => {
  const f = fixture(t,true);
  f.jump(55);
  assert.equal(f.cuts.length,1);
  assert.equal(f.timers.size,0);
  f.api.ready=true;
  f.tick(20);
  assert.ok(!f.covers.includes(true));
  assert.deepEqual(f.turns,[]);
  assert.equal(f.done(),1);
  assert.equal(f.frames.size,0);
});
test('distant targets are cuts, not a line through buildings; all arcs are above 1000 m', t => {
  const f = fixture(t);
  f.jump(8000); f.tick(0);
  assert.equal(f.covers.at(-1),true);
  f.api.ready=true;
  for (let i=0;i<=1200;i+=100) f.tick(i);
  f.jump(-5000); f.tick(0); f.tick(80);
  assert.deepEqual(f.cuts.map(c=>c.x),[8000,-5000]);
  assert.ok(f.cuts.every(c=>c.r*Math.sin(c.tilt)>1000));
  assert.ok(f.turns.length>=11);
  assert.ok(f.turns.every(az=>az>=.43 && az<=.56));
  assert.ok(f.turns.slice(0,-1).every((az,i,a)=>!i||az>=a[i-1]));
  assert.equal(f.done(),1);
  f.stop();
  assert.equal(f.frames.size,0);
});
test('pause before cut or during tile wait cancels callbacks and removes the veil', t => {
  const f=fixture(t);
  f.jump(1000); f.stop(); f.tick(0);
  assert.equal(f.cuts.length,0);
  f.jump(3000); f.tick(0); f.tick(200);
  f.stop(); f.api.ready=true; f.tick(5000);
  assert.equal(f.frames.size+f.timers.size,0);
  assert.equal(f.covers.at(-1),false);
  assert.equal(f.done(),0);
  assert.deepEqual(f.turns,[]);
});
test('stale previous render cannot advance playback; timeout stops polling', t => {
  const f=fixture(t);
  f.jump(1000); f.tick(0);
  f.api.ready=true; f.api.x=0;
  f.tick(1000);
  assert.deepEqual(f.turns,[]);
  f.tick(46000);
  assert.equal(f.failed(),1);
  assert.equal(f.done(),0);
  assert.equal(f.frames.size,0);
  assert.equal(f.covers.at(-1),false);
});
test('do not report completion in the same callback as the final heading change', t => {
  const f=fixture(t);
  f.jump(3000); f.tick(0); f.api.ready=true;
  f.tick(10); f.tick(1200);
  assert.equal(f.turns.at(-1),.56);
  assert.equal(f.done(),0);
  f.tick(1250);
  assert.equal(f.done(),1);
  assert.equal(f.frames.size,0);
});

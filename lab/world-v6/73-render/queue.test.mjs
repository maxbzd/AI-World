// Isolated scheduling checks. A fake status sequence cannot test driver correctness.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { presentQueue } from '../../../viewer/kyiv/presentQueue.js';
import { districtCamera } from '../../../viewer/kyiv/follow-camera.js';

function fixture() {
  const checks = [], deleted = [], syncs = [];
  const gl = {
    SYNC_GPU_COMMANDS_COMPLETE: 0x9117, TIMEOUT_EXPIRED: 0x911b,
    WAIT_FAILED: 0x911d, CONDITION_SATISFIED: 0x911c, ALREADY_SIGNALED: 0x911a,
    isContextLost: () => gl.lost,
    fenceSync(condition, flags) {
      assert.equal(condition, gl.SYNC_GPU_COMMANDS_COMPLETE);
      assert.equal(flags, 0);
      const sync = { id: syncs.length };
      syncs.push(sync);
      return sync;
    },
    clientWaitSync(sync, flags, ns) {
      checks.push([sync, flags, ns]);
      return gl.status;
    },
    deleteSync(sync) { deleted.push(sync); },
  };
  return { gl, checks, deleted, syncs };
}

test('poll without a blocking wait and retire each completed image only once', () => {
  const { gl, checks, deleted, syncs } = fixture();
  const q = presentQueue(gl);
  assert.equal(q.busy(), false);
  for (const signal of [gl.ALREADY_SIGNALED, gl.CONDITION_SATISFIED]) {
    q.sent();
    gl.status = gl.TIMEOUT_EXPIRED;
    assert.equal(q.busy(), true);
    assert.equal(q.busy(), true);
    assert.deepEqual(checks.at(-1), [syncs.at(-1), 0, 0]);
    gl.status = signal;
    assert.equal(q.busy(), false);
    assert.equal(q.busy(), false);
    assert.deepEqual(deleted, syncs);
  }
  q.release();
  assert.deepEqual(deleted, syncs);
});

test('a lost context does not release an old fence against the restored context', () => {
  const { gl, checks, deleted, syncs } = fixture();
  const q = presentQueue(gl);
  q.sent();
  gl.lost = true;
  q.release();
  q.sent();
  gl.lost = false;
  assert.equal(q.busy(), false);
  assert.equal(checks.length, 0);
  assert.equal(deleted.length, 0);
  q.sent();
  q.release();
  assert.deepEqual(deleted, [syncs[1]]);
});

test('missing fence support cannot prevent drawing', () => {
  const q = presentQueue({});
  q.sent();
  assert.equal(q.busy(), false);
  q.release();
});

test('a failed wait is reported and does not freeze future controls', () => {
  const { gl, deleted, syncs } = fixture();
  const q = presentQueue(gl);
  q.sent();
  gl.status = gl.WAIT_FAILED;
  assert.equal(q.busy(), false);
  q.sent();
  assert.equal(q.busy(), false);
  assert.equal(syncs.length, 1);
  assert.deepEqual(deleted, syncs);
});

test('manual day camera waits for a delayed final turn, including a skipped frame', t => {
  const callbacks = new Map();
  let next = 0;
  const tick = ms => {
    const list = [...callbacks.values()];
    callbacks.clear();
    for (const fn of list) fn(performance.now() + ms);
  };
  t.mock.method(globalThis, 'setTimeout', fn => (callbacks.set(++next, fn), next));
  t.mock.method(globalThis, 'clearTimeout', key => callbacks.delete(key));
  globalThis.requestAnimationFrame = fn => (callbacks.set(++next, fn), next);
  globalThis.cancelAnimationFrame = id => callbacks.delete(id);
  t.after(() => {
    delete globalThis.requestAnimationFrame;
    delete globalThis.cancelAnimationFrame;
  });
  const api = {ready: false, errors: []};
  let done = 0;
  const day = districtCamera({
    api, reduced: () => false, veil() {}, failed() { assert.fail('failed early'); },
    fly(x, z, r) { Object.assign(api, { x, z, r, ready: true }); },
    turn() { api.ready = false; },
  });
  day.show({ x: 10, z: 20 }, () => done++);
  tick(0);
  tick(5);
  api.ready = true;
  tick(1300);
  tick(1320);
  tick(1360);
  assert.equal(done, 0);
  api.ready = true;
  tick(1400);
  assert.equal(done, 1);
  assert.equal(callbacks.size, 0);
});

test('a permanently unsignalled fence cannot freeze the map forever', t => {
  const { gl, deleted, syncs } = fixture();
  const q = presentQueue(gl);
  let ms = 0;
  t.mock.method(performance, 'now', () => ms);
  gl.status = gl.TIMEOUT_EXPIRED;
  q.sent();
  ms = 44000;
  assert.equal(q.busy(), true);
  ms = 45000;
  assert.equal(q.busy(), false);
  q.sent();
  assert.equal(syncs.length, 1);
  assert.deepEqual(deleted, syncs);
});

test('a refused sync object falls back to ordinary rendering', () => {
  const { gl, checks } = fixture();
  let attempts = 0;
  gl.fenceSync = () => { attempts++; return null; };
  const q = presentQueue(gl);
  q.sent();
  assert.equal(q.busy(), false);
  q.sent();
  assert.equal(attempts, 1);
  assert.equal(checks.length, 0);
});

test('an idle camera skips a draw if the context is lost before its event', () => {
  const { gl, checks } = fixture();
  const q = presentQueue(gl);
  gl.lost = true;
  assert.equal(q.busy(), true);
  assert.equal(checks.length, 0);
  q.release();
  gl.lost = false;
  assert.equal(q.busy(), false);
});

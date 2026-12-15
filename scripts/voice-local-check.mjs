// Node 18+: no package.json or downloaded JS needed. Test the actual Studio helpers.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const moduleBytes = await readFile(new URL('../app/ui/voice-local.js', import.meta.url));
const lib = await import('data:text/javascript;base64,' + moduleBytes.toString('base64'));

test('preserve a correction but reject implausible ASR loops', () => {
  assert(lib.localText('Тридцать шесть, нет, сорок шесть.', 3.2));
  assert(lib.localText('Ні, ні, ні! Вона не хоче сюди їхати.', 2.8));
  assert(!lib.localText('В школе есть. '.repeat(5), 8));
  assert(!lib.localText('довгийтекст'.repeat(100), 3));
  assert(!lib.localText('...', 4));
  assert(!lib.localText('абв\u202eтекст', 3));
});

test('a 30 second Whisper window must never silently truncate a late timer', async () => {
  globalThis.OfflineAudioContext = class {
    async decodeAudioData() {return {duration:30.4, numberOfChannels:0, length:486400, sampleRate:16000}}
  };
  await assert.rejects(lib.pcm16k(new Blob()));
});

test('reject clicks, stationary tone and silence; keep modulated sound with a pause', () => {
  const data = new Float32Array(32000);
  assert(!lib.hasSignal(data));
  data[500] = 1;
  assert(!lib.hasSignal(data));
  for (let i=0;i<data.length;i++) data[i]=0.25*Math.sin(i/4);
  assert(!lib.hasSignal(data));
  data.fill(0, 8000, 18000);
  assert(lib.hasSignal(data));
});

test('abort worker, detach listeners, handle stale replies and execution failure', async () => {
  const worker = {postMessage(){}};
  const controller = new AbortController();
  const done = lib.ask(worker, {}, controller.signal);
  const stale = worker.onmessage;
  controller.abort();
  stale({data:{text:'stale'}});
  await assert.rejects(done);
  assert.equal(worker.onmessage, null);
  await assert.rejects(lib.ask(worker, {}, controller.signal));
  const fail = lib.ask(worker, {}, new AbortController().signal);
  worker.onerror();
  await assert.rejects(fail);
  const late = lib.ask(worker, {}, new AbortController().signal);
  worker.onmessage({data:{error:'pack'}});
  await assert.rejects(late, /pack/);
});

test('world revision mismatch never touches the editor or a transcription route', async () => {
  globalThis.fetch = async (path, options) => {
    assert.equal(path, '/api/world');
    assert.equal(options.mode, 'same-origin');
    assert.equal(options.redirect, 'error');
    assert(!options.body);
    return {ok:true, json:async()=>({world_id:'a', digest:'x'})};
  };
  assert(await lib.currentWorld('a','x'));
  assert(!await lib.currentWorld('a','y'));
  assert(!await lib.currentWorld('b','x'));
});

test('missing context and cancelled revision reads cannot approve a transcript', async () => {
  const state = {world_id:'a', digest:'x'};
  const controller = new AbortController();
  let calls = 0;
  globalThis.fetch = async () => {
    calls++;
    return {ok:true, json:async()=>state};
  };
  assert(!await lib.currentWorld('', '', controller.signal));
  assert.equal(calls, 0);
  const pending = lib.currentWorld('a', 'x', controller.signal);
  controller.abort();
  assert(!await pending);
  assert(!await lib.currentWorld('a','x',controller.signal));
  assert.equal(calls, 1);
});

// Local-only path for Studio R6. The worker sees PCM and the explicitly selected
// pack. Only the Studio page can access the world, the transcript and the editor.
const PACKS = new Map([[66097962, 'Tiny'], [102148419, 'Base'], [274330841, 'Small']]);
export const modelName = file => PACKS.get(file?.size);

export function choosePack(file, status, start) {
  const name = modelName(file);
  start.disabled = !name;
  status.textContent = !name
    ? 'Выберите установленный пакет Whisper (.awv). Нет файла? Инструкция ниже. Можно печатать.'
    : 'Whisper ' + name + ' · до 29 с. Проверка пакета перед записью. Звук остаётся на устройстве.';
}

export async function currentWorld(worldId, revision, signal) {
  // Read-only, same-origin. Never use /prepare to check the revision: it can change the cast.
  if (!worldId || !revision || signal?.aborted) return false;
  const check = new AbortController();
  const abort = () => check.abort();
  const limit = setTimeout(abort, 15_000);
  signal?.addEventListener('abort', abort, {once: true});
  try {
    const response = await fetch('/api/world', {
      signal: check.signal, cache: 'no-store', mode: 'same-origin', redirect: 'error',
    });
    if (!response.ok) return false;
    const world = await response.json();
    return !check.signal.aborted && world.world_id === worldId && world.digest === revision;
  } catch {
    return false;
  } finally {
    clearTimeout(limit);
    signal?.removeEventListener('abort', abort);
  }
}

export async function pcm16k(blob) {
  const context = new OfflineAudioContext(1, 1, 16000);
  const buffer = await context.decodeAudioData(await blob.arrayBuffer());
  if (buffer.sampleRate !== 16000 || buffer.duration > 30) throw Error();
  const pcm = new Float32Array(buffer.length);
  for (let c = 0; c < buffer.numberOfChannels; c++) {
    const channel = buffer.getChannelData(c);
    for (let i = 0; i < pcm.length; i++) pcm[i] += channel[i] / buffer.numberOfChannels;
  }
  return pcm;
}

// Reject digital silence, brief clicks and stationary noise. This is NOT VAD:
// sounds with changing levels can still result in hallucinated words.
export function hasSignal(pcm) {
  const powers = [];
  let crossings = 0;
  for (let start = 0; start + 320 <= pcm.length; start += 320) {
    let power = 0;
    for (let i = start; i < start + 320; i++) {
      power += pcm[i] ** 2;
      if (i && (pcm[i] < 0) !== (pcm[i - 1] < 0)) crossings++;
    }
    powers.push(power / 320);
  }
  if (powers.length < 15 || crossings > pcm.length * 0.38) return false;
  powers.sort((a,b) => a - b);
  return powers.at(-6) > Math.max(0.002 ** 2, powers[Math.floor(powers.length / 5)] * 2);
}

export function safeText(value) {
  return typeof value === 'string' && value.trim() && value.length <= 6000 &&
    !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/.test(value);
}

// A noisy short recording may produce a full decoder window of repeating
// text. Keep the editor intact instead of appending a likely hallucination.
export function localText(value, seconds) {
  if (!safeText(value) || value.length > Math.max(80, 40 * seconds)) return false;
  const words = value.toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
  const triples = new Map();
  for (let i = 2; i < words.length; i++) {
    const key = words.slice(i - 2, i + 1).join(' ');
    const count = (triples.get(key) || 0) + 1;
    if (count > 3) return false;
    triples.set(key, count);
  }
  return words.length > 0;
}

export function startWorker() {
  return new Worker(new URL('./voice-local-worker.js', import.meta.url), {type: 'module'});
}

export function ask(worker, data, signal) {
  return new Promise((resolve, reject) => {
    const limit = setTimeout(() => finish(null), 90_000);
    const abort = () => finish(null);
    function finish(result) {
      clearTimeout(limit);
      worker.onerror = worker.onmessage = worker.onmessageerror = null;
      signal.removeEventListener('abort', abort);
      if (!result || result.error) reject(Error(result?.error || 'runtime'));
      else resolve(result);
    }
    if (signal.aborted) return abort();
    signal.addEventListener('abort', abort, {once: true});
    worker.onmessage = event => finish(event.data);
    worker.onerror = worker.onmessageerror = () => finish(null);
    try {
      worker.postMessage(data, data.pcm ? [data.pcm.buffer] : []);
    } catch {
      finish(null);
    }
  });
}

// One recording per worker. The host terminates us on success, timeout, error or cancel.
// No hub / cache / model URL. Import only bytes verified against the built-in allowlist.
const packs = new Map([
  [274330841, '23300cec2be3939f5b5195041936f10eb594d900fe99233200d8b59272fcf361'],
  [66097962, '28769dd9dbeb65a9b6a9bdf453108eafbf38036ce627acf5c02fd366230fe8c9'],
  [102148419, '61e35dae0a9d424431cc5ec5806237dcacb300aae7bbe643009fa519bef75d8b'],
]);

const names = ['config.json', 'generation_config.json', 'preprocessor_config.json',
  'tokenizer.json', 'tokenizer_config.json', 'onnx/decoder_model_merged_quantized.onnx',
  'onnx/encoder_model_quantized.onnx'];

async function unpack(file) {
  if (!packs.has(file.size)) throw Error();
  const bytes = await file.arrayBuffer();
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  const hex = Array.from(hash, n => n.toString(16).padStart(2, '0')).join('');
  if (hex !== packs.get(file.size)) throw Error();
  return unpackVerified(bytes, file.size === 274330841);
}

// Keep all assets from the one authenticated read. With Small, a single tiny
// view (even the WASM runtime option) used to keep the 274 MB backing store
// alive throughout both ONNX sessions. Hand tensors to Response as immutable
// Blobs and detach the original, never re-open a possibly changed disk file.
export function unpackVerified(bytes, compact) {
  let offset = 0;
  const take = () => {
    const length = new DataView(bytes, offset, 4).getUint32(0, true);
    offset += 4;
    const part = new Uint8Array(bytes, offset, length);
    offset += length;
    return part;
  };
  const retain = view => compact ? view.slice() : view;
  const js = retain(take()), wasm = retain(take());
  const files = new Map(names.map(name => {
    const view = take();
    const stored = compact && name.startsWith('onnx/') ? new Blob([view]) : retain(view);
    return ['/voice/whisper/' + name, stored];
  }));
  if (offset !== bytes.byteLength) throw Error();
  if (compact && bytes.transfer) bytes.transfer(0);
  return {js, wasm, files};
}

async function load({js, wasm, files}) {
  // Fetch is only a file lookup. Even a missing tensor cannot cause a request.
  self.fetch = async name => {
    const file = files.get(String(name));
    if (!file) return new Response(null, {status: 404});
    return new Response(file, {headers: {'Content-Length': String(file.size ?? file.byteLength)}});
  };
  const script = URL.createObjectURL(new Blob([js], {type:'text/javascript'}));
  try {
    const {pipeline, env} = await import(script);
    env.allowRemoteModels = false;
    env.allowLocalModels = true;
    env.localModelPath = '/voice/';
    env.useBrowserCache = false;
    env.useFSCache = false;
    Object.assign(env.backends.onnx.wasm, {
      numThreads: 1, proxy: false, wasmBinary: wasm, wasmPaths: {},
    });
    return await pipeline('automatic-speech-recognition', 'whisper', {
      local_files_only: true, device: 'wasm', dtype: 'q8',
    });
  } finally {
    URL.revokeObjectURL(script);
  }
}

// Transformers.js 3.8.1 defaults unspecified languages to English instead of
// detecting them. Ask Whisper itself to choose RU vs UK from its first logits,
// then supply the ordinary transcription prompt. Never infer one from the text.
export function mixedPrompt(config) {
  const ru = config.lang_to_id['<|ru|>'], uk = config.lang_to_id['<|uk|>'];
  return {
    decoder_input_ids: [config.decoder_start_token_id],
    max_new_tokens: 224 + 3, // language, task and no-timestamps count as generated tokens
    logits_processor: [([ids], scores) => {
      const data = scores.data;
      if (ids.length <= 3) {
        if (ids.length === 1 && (!Number.isFinite(data[ru]) || !Number.isFinite(data[uk]))) {
          throw Error();
        }
        const token = ids.length === 1 ? (data[uk] > data[ru] ? uk : ru)
          : ids.length === 2 ? config.task_to_id.transcribe : config.no_timestamps_token_id;
        data.fill(-Infinity);
        data[token] = 0;
      } else if (ids.length === 4) {
        // Start-of-text suppression must follow the generated prompt, not the seed.
        for (const token of config.begin_suppress_tokens) data[token] = -Infinity;
      }
      return scores;
    }],
  };
}

// Optional explicit-language mode. Find at most two quiet gaps in 20 ms
// frames. Never discard samples, and don't split silence at either end.
export function byPause(pcm) {
  const frame = 320;
  const active = [];
  for (let i = 0; i + frame <= pcm.length; i += frame) {
    let power = 0;
    for (let j = i; j < i + frame; j++) power += pcm[j] ** 2;
    if (power > frame * 0.006 ** 2) active.push(i);
  }
  const gaps = [];
  for (let i = 12; i <= active.length - 12; i++) {
    const quiet = active[i] - active[i - 1] - frame;
    if (quiet >= 24 * frame) gaps.push({i, quiet, at: active[i] - quiet/2});
  }
  gaps.sort((a,b) => b.quiet - a.quiet);
  const cuts = [];
  for (const gap of gaps) {
    if (cuts.every(other => Math.abs(gap.i - other.i) >= 12)) cuts.push(gap);
    if (cuts.length === 2) break;
  }
  const borders = [0, ...cuts.map(c=>c.at).sort((a,b)=>a-b), pcm.length];
  return borders.slice(1).map((end,i) => pcm.subarray(borders[i],end));
}

self.onmessage = async ({data: {file}}) => {
  self.onmessage = null;
  let error = 'pack';
  try {
    const parts = await unpack(file);
    error = 'runtime';
    const config = JSON.parse(new TextDecoder().decode(parts.files.get('/voice/whisper/generation_config.json')));
    const recognize = await load(parts);
    // No late resource lookup: the full pipeline is resident. Release references
    // held by the fetch function rather than retaining a second file cache.
    parts.files.clear();
    self.onmessage = async ({data: {pcm, language, split = false}}) => {
      self.onmessage = null;
      try {
        if (!['ru', 'uk', 'multi'].includes(language)) throw Error();
        const options = language === 'multi' ? mixedPrompt(config)
          : {task: 'transcribe', language, max_new_tokens: 224};
        if (split && language === 'multi') throw Error();
        const clips = split ? byPause(pcm) : [pcm];
        const lines = [];
        for (const clip of clips) {
          const result = await recognize(clip, {...options});
          const text = result.text?.trim();
          // Never silently drop an unrecognized half of a correction.
          if (!text) return self.postMessage({text: '', segments: clips.length});
          lines.push(text);
        }
        self.postMessage({text: lines.join(' '), segments: clips.length});
      } catch {
        self.postMessage({error: 'runtime'});
      } finally {
        pcm.fill(0);
      }
    };
    self.postMessage({ready: true});
  } catch {
    self.postMessage({error});
  }
};

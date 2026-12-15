// One recording per worker. The host terminates us on success, timeout, error or cancel.
// No hub / cache / model URL. Import only bytes verified against the built-in allowlist.
const packs = new Map([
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
  let offset = 0;
  const take = () => {
    const length = new DataView(bytes, offset, 4).getUint32(0, true);
    offset += 4;
    const part = new Uint8Array(bytes, offset, length);
    offset += length;
    return part;
  };
  const js = take(), wasm = take();
  const files = new Map(names.map(name => ['/voice/whisper/' + name, take()]));
  return {js, wasm, files};
}

async function load({js, wasm, files}) {
  // Fetch is only a file lookup. Even a missing tensor cannot cause a request.
  self.fetch = async name => {
    const file = files.get(String(name));
    if (!file) return new Response(null, {status: 404});
    return new Response(file, {headers: {'Content-Length': String(file.length)}});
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

self.onmessage = async ({data: {file}}) => {
  self.onmessage = null;
  let error = 'pack';
  try {
    const parts = await unpack(file);
    error = 'runtime';
    const recognize = await load(parts);
    self.onmessage = async ({data: {pcm, language}}) => {
      self.onmessage = null;
      try {
        const result = await recognize(pcm, {
          task: 'transcribe', language: language === 'multi' ? null : language,
          max_new_tokens: 224,
        });
        self.postMessage({text: result.text?.trim()});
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

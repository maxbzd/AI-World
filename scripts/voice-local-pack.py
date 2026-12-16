"""Build a local Studio speech pack. Standalone; never invoked by AI World."""
import argparse
import hashlib
import io
from pathlib import Path
import struct
import tarfile
from tempfile import TemporaryFile
from urllib.request import urlopen
import shutil

RUNTIME = 'https://registry.npmjs.org/@huggingface/transformers/-/transformers-3.8.1.tgz'
RUNTIME_HASH = '207714c36765b87accfd9b7b0672c3505805af97140990e0d9f8ac6e3cd5471e'
MODELS = {
    'small': ('36050c46d777d46dc4b5f43f6d90574fc38f8732',
              '23300cec2be3939f5b5195041936f10eb594d900fe99233200d8b59272fcf361'),
    'tiny': ('ff4177021cc41f7db950912b73ea4fdf7d01d8e7',
             '28769dd9dbeb65a9b6a9bdf453108eafbf38036ce627acf5c02fd366230fe8c9'),
    'base': ('27a07b4b52b3a4c5886134bb4320e93e1a4bbc7c',
             '61e35dae0a9d424431cc5ec5806237dcacb300aae7bbe643009fa519bef75d8b'),
}
FILES = ('config.json', 'generation_config.json', 'preprocessor_config.json',
         'tokenizer.json', 'tokenizer_config.json', 'onnx/decoder_model_merged_quantized.onnx',
         'onnx/encoder_model_quantized.onnx')


def download(url, limit):
    print('GET', url, flush=True)
    with urlopen(url, timeout=120) as response:
        if not response.url.startswith('https://'):
            raise RuntimeError('Unsafe redirect')
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError('Unexpected download size')
        return data


def assets(model):
    archive = download(RUNTIME, 12_000_000)
    if hashlib.sha256(archive).hexdigest() != RUNTIME_HASH:
        raise ValueError('Unexpected JS/WASM archive')
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as tgz:
        for path in ('transformers.min.js', 'ort-wasm-simd-threaded.jsep.wasm'):
            yield tgz.extractfile('package/dist/' + path).read()
    revision = MODELS[model][0]
    for name in FILES:
        yield download(f'https://huggingface.co/onnx-community/whisper-{model}/resolve/{revision}/{name}',
                       160_000_000 if model == "small" else 60_000_000)


def pack(model, output):
    digest = hashlib.sha256()
    with TemporaryFile() as tmp:
        for data in assets(model):
            header = struct.pack('<I', len(data))
            digest.update(header)
            digest.update(data)
            tmp.write(header)
            tmp.write(data)
        if digest.hexdigest() != MODELS[model][1]:
            raise ValueError('Unexpected model or runtime. No pack installed.')
        tmp.seek(0)
        with output.open('xb') as out:
            shutil.copyfileobj(tmp, out)
    print('SHA-256:', digest.hexdigest(), output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Fetch a Whisper ONNX q8 model and CPU runtime '
                                        'from Hugging Face and npm. Never uses your microphone.')
    parser.add_argument('--download', choices=MODELS, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    destination = args.output or Path(f'voice-local-{args.download}.awv')
    if destination.exists():
        parser.error(f'{destination} already exists; choose a new file.')
    pack(args.download, destination)

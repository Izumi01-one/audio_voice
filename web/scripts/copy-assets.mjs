import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, '..');
const wasmDir = path.join(webRoot, 'public', 'wasm');
const modelDir = path.join(webRoot, 'public', 'model');

fs.mkdirSync(wasmDir, { recursive: true });
fs.mkdirSync(modelDir, { recursive: true });

const copies = [
  [
    path.join(webRoot, 'node_modules', '@echogarden', 'espeak-ng-emscripten', 'espeak-ng.js'),
    path.join(wasmDir, 'espeak-ng.js'),
  ],
  [
    path.join(webRoot, 'node_modules', '@echogarden', 'espeak-ng-emscripten', 'espeak-ng.data'),
    path.join(wasmDir, 'espeak-ng.data'),
  ],
  [
    path.join(webRoot, 'node_modules', 'onnxruntime-web', 'dist', 'ort-wasm-simd-threaded.wasm'),
    path.join(wasmDir, 'ort-wasm-simd-threaded.wasm'),
  ],
  [
    path.join(webRoot, 'node_modules', 'onnxruntime-web', 'dist', 'ort-wasm-simd-threaded.mjs'),
    path.join(wasmDir, 'ort-wasm-simd-threaded.mjs'),
  ],
];

for (const [src, dst] of copies) {
  if (!fs.existsSync(src)) {
    throw new Error(`Missing required asset: ${src}`);
  }
  fs.copyFileSync(src, dst);
}

const localConfig = path.resolve(webRoot, '..', 'models', 'vi_VN-csa-voice-piper-v3-medium.onnx.json');
const dstConfig = path.join(modelDir, 'config.json');
if (fs.existsSync(localConfig)) {
  fs.copyFileSync(localConfig, dstConfig);
}

console.log('Copied WASM and model config assets into public/.');

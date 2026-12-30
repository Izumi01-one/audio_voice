import * as ort from 'onnxruntime-web/wasm';
import { Mp3Encoder } from '@breezystack/lamejs';
import { normalizeVietnamese } from './normalizer.js';

export const HF_MODEL_URL =
  'https://huggingface.co/CakeByVPBank/piper-pgl-v4-vi_VN-version39_epoch39/resolve/main/vi_VN-csa-voice-piper-v3-medium.onnx';
export const HF_CONFIG_URL =
  'https://huggingface.co/CakeByVPBank/piper-pgl-v4-vi_VN-version39_epoch39/resolve/main/vi_VN-csa-voice-piper-v3-medium.onnx.json';

const CACHE_NAME = 'cakevoice-models-v1';

export const VOICES = [
  {
    speakerId: 0,
    code: 'femalenorth-01',
    name: 'Ngọc Lan',
    gender: 'Nữ',
    region: 'Miền Bắc',
    role: 'Phổ thông',
    description: 'Giọng nữ miền Bắc tự nhiên, cân bằng, phù hợp đọc tin tức và nội dung chung.',
    defaultLengthScale: 1.0,
    sampleText: 'Xin chào, tôi là Ngọc Lan, giọng đọc AI của Cake by VPBank.',
  },
  {
    speakerId: 1,
    code: 'femalenorth-02',
    name: 'Minh Anh',
    gender: 'Nữ',
    region: 'Miền Bắc',
    role: 'Chuyên nghiệp / Dứt khoát',
    description: 'Giọng nữ miền Bắc rõ ràng, dứt khoát, phù hợp thông báo và hướng dẫn giao dịch.',
    defaultLengthScale: 1.2,
    sampleText: 'Xin chào, tôi là Minh Anh. Quý khách vui lòng kiểm tra mã OTP trên ứng dụng.',
  },
  {
    speakerId: 2,
    code: 'malenorth-01',
    name: 'Quang Huy',
    gender: 'Nam',
    region: 'Miền Bắc',
    role: 'Phổ thông / Nhẹ nhàng',
    description: 'Giọng nam miền Bắc ấm áp, nhẹ nhàng, dễ nghe cho thuyết minh và đọc truyện.',
    defaultLengthScale: 1.2,
    sampleText: 'Xin chào, tôi là Quang Huy, rất hân hạnh được đồng hành cùng bạn hôm nay.',
  },
  {
    speakerId: 3,
    code: 'femalenorth-03',
    name: 'Thu Hà',
    gender: 'Nữ',
    region: 'Miền Bắc',
    role: 'Chăm sóc khách hàng',
    description: 'Giọng nữ miền Bắc thân thiện, chuẩn tổng đài chăm sóc khách hàng.',
    defaultLengthScale: 1.2,
    sampleText: 'Tổng đài Cake by VPBank xin nghe, Thu Hà có thể hỗ trợ gì cho anh chị ạ?',
  },
  {
    speakerId: 4,
    code: 'femalesouth-01',
    name: 'Yến Nhi',
    gender: 'Nữ',
    region: 'Miền Nam',
    role: 'Marketing / Truyền thông',
    description: 'Giọng nữ miền Nam truyền cảm, gần gũi, phù hợp quảng cáo và video ngắn.',
    defaultLengthScale: 1.0,
    sampleText: 'Chào bạn nha, mình là Yến Nhi, giọng đọc nữ miền Nam từ Cake by VPBank.',
  },
];

ort.env.wasm.wasmPaths = '/wasm/';
ort.env.wasm.numThreads = 1;

let espeakPromise = null;
let sessionPromise = null;
let configPromise = null;

async function getEspeakWorker() {
  if (!espeakPromise) {
    espeakPromise = (async () => {
      const espeakUrl = new URL('/wasm/espeak-ng.js', window.location.origin).href;
      const mod = await import(/* @vite-ignore */ espeakUrl);
      const inst = await mod.default({
        locateFile: (file) => `/wasm/${file}`,
      });
      const worker = new inst.eSpeakNGWorker();
      worker.set_voice('vi');
      return worker;
    })();
  }
  return espeakPromise;
}

async function fetchConfig() {
  if (!configPromise) {
    configPromise = (async () => {
      try {
        const localResp = await fetch('/model/config.json');
        if (localResp.ok) return await localResp.json();
      } catch {
        // fallback to Hugging Face
      }
      const hfResp = await fetch(HF_CONFIG_URL);
      if (!hfResp.ok) throw new Error(`Không tải được cấu hình model (${hfResp.status})`);
      return await hfResp.json();
    })();
  }
  return configPromise;
}

async function fetchModelBufferWithCache(onProgress) {
  let cache = null;
  if ('caches' in window) {
    try {
      cache = await caches.open(CACHE_NAME);
      const cached = await cache.match(HF_MODEL_URL);
      if (cached) {
        onProgress?.({ stage: 'model', loaded: 1, total: 1, fromCache: true });
        return await cached.arrayBuffer();
      }
    } catch {
      cache = null;
    }
  }

  const resp = await fetch(HF_MODEL_URL, { mode: 'cors' });
  if (!resp.ok) {
    throw new Error(`Không thể tải model CakeByVPBank (${resp.status})`);
  }

  const total = Number(resp.headers.get('Content-Length') || 77100991);
  if (!resp.body) {
    const buf = await resp.arrayBuffer();
    if (cache) {
      await cache.put(HF_MODEL_URL, new Response(buf.slice(0), { headers: { 'Content-Type': 'application/octet-stream' } })).catch(() => {});
    }
    return buf;
  }

  const reader = resp.body.getReader();
  const chunks = [];
  let loaded = 0;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    loaded += value.length;
    onProgress?.({ stage: 'model', loaded, total, fromCache: false });
  }

  const merged = new Uint8Array(loaded);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.length;
  }

  if (cache) {
    await cache
      .put(
        HF_MODEL_URL,
        new Response(merged.buffer.slice(0), {
          headers: { 'Content-Type': 'application/octet-stream' },
        })
      )
      .catch(() => {});
  }

  return merged.buffer;
}

export async function isModelCached() {
  if (!('caches' in window)) return false;
  try {
    const cache = await caches.open(CACHE_NAME);
    const match = await cache.match(HF_MODEL_URL);
    return Boolean(match);
  } catch {
    return false;
  }
}

export async function ensureLoaded(onProgress) {
  if (!sessionPromise) {
    sessionPromise = (async () => {
      onProgress?.({ stage: 'init', message: 'Đang khởi tạo eSpeak-NG WASM & cấu hình...' });
      const [, config, modelBuf] = await Promise.all([
        getEspeakWorker(),
        fetchConfig(),
        fetchModelBufferWithCache(onProgress),
      ]);
      onProgress?.({ stage: 'session', message: 'Đang nạp model ONNX vào trình duyệt...' });
      const session = await ort.InferenceSession.create(modelBuf, {
        executionProviders: ['wasm'],
      });
      return { session, config };
    })().catch((err) => {
      sessionPromise = null;
      throw err;
    });
  }
  return sessionPromise;
}

function splitTextChunks(text, maxChars = 240) {
  const cleaned = text.trim();
  if (!cleaned) return [];

  const rawSentences = cleaned.split(/(?<=[.!?;:])\s+/);
  const chunks = [];
  let current = '';

  for (const s of rawSentences) {
    const sentence = s.trim();
    if (!sentence) continue;
    if (sentence.length > maxChars) {
      const clauses = sentence.split(/(?<=,)\s+/);
      for (const c of clauses) {
        const clause = c.trim();
        if (!clause) continue;
        if (current.length + clause.length + 1 <= maxChars) {
          current = `${current} ${clause}`.trim();
        } else {
          if (current) chunks.push(current);
          current = clause;
        }
      }
    } else if (current.length + sentence.length + 1 <= maxChars) {
      current = `${current} ${sentence}`.trim();
    } else {
      if (current) chunks.push(current);
      current = sentence;
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

async function phonemizeText(text) {
  const worker = await getEspeakWorker();
  const parts = text.trim().split(/([.!?;:,]+)/);
  const clauses = [];

  for (let i = 0; i < parts.length; i += 2) {
    const clauseTxt = (parts[i] || '').trim();
    const rawTerm = (parts[i + 1] || '').trim();
    const term = rawTerm ? rawTerm[0] : '';
    if (clauseTxt) {
      clauses.push([clauseTxt, term]);
    } else if (term && clauses.length > 0 && !clauses[clauses.length - 1][1]) {
      clauses[clauses.length - 1][1] = term;
    }
  }

  const allSentences = [];
  let currentSentence = [];

  for (let idx = 0; idx < clauses.length; idx += 1) {
    const [clauseTxt, term] = clauses[idx];
    const res = worker.synthesize_ipa(clauseTxt);
    const rawIpa = res?.ipa || '';

    const cleanLines = rawIpa
      .split(/\r?\n/)
      .map((ln) => ln.replace(/\([^)]+\)/g, '').replace(/_/g, '').replace(/\s{2,}/g, ' ').trim())
      .filter(Boolean);

    const clauseIpa = cleanLines.join(' ');
    if (!clauseIpa) continue;

    const isSentenceEnd = term === '.' || term === '!' || term === '?';
    let suffix = term;
    if (term && !isSentenceEnd && idx < clauses.length - 1) suffix += ' ';
    else if (!term && idx < clauses.length - 1) suffix = ' ';

    const decomposed = (clauseIpa + suffix).normalize('NFD');
    currentSentence.push(...Array.from(decomposed));

    if (isSentenceEnd) {
      allSentences.push(currentSentence);
      currentSentence = [];
    }
  }

  if (currentSentence.length > 0) {
    allSentences.push(currentSentence);
  }
  return allSentences;
}

function phonemesToIds(phonemes, idMap) {
  const ids = [...idMap['^'], ...idMap['_']];
  for (const phoneme of phonemes) {
    const mapped = idMap[phoneme];
    if (!mapped) continue;
    ids.push(...mapped, ...idMap['_']);
  }
  ids.push(...idMap['$']);
  return ids;
}

function float32ToInt16(floatArr) {
  const pcm = new Int16Array(floatArr.length);
  for (let i = 0; i < floatArr.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, floatArr[i]));
    pcm[i] = Math.round(clamped * 32767);
  }
  return pcm;
}

export function pcm16ToWavBlob(pcm, sampleRate) {
  const dataBytes = pcm.length * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);

  const writeStr = (offset, str) => {
    for (let i = 0; i < str.length; i += 1) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, dataBytes, true);

  new Int16Array(buffer, 44).set(pcm);
  return new Blob([buffer], { type: 'audio/wav' });
}

export function pcm16ToMp3Blob(pcm, sampleRate, kbps = 192) {
  const encoder = new Mp3Encoder(1, sampleRate, kbps);
  const blockSize = 1152;
  const mp3Chunks = [];

  for (let i = 0; i < pcm.length; i += blockSize) {
    const slice = pcm.subarray(i, i + blockSize);
    const mp3buf = encoder.encodeBuffer(slice);
    if (mp3buf.length > 0) mp3Chunks.push(mp3buf);
  }
  const endBuf = encoder.flush();
  if (endBuf.length > 0) mp3Chunks.push(endBuf);

  return new Blob(mp3Chunks, { type: 'audio/mpeg' });
}

export async function synthesizeSpeech({
  text,
  speakerId = 0,
  speedMultiplier = 1.0,
  noiseScale = 0.667,
  noiseW = 0.8,
  normalize = true,
  onProgress,
}) {
  const clampedId = Math.max(0, Math.min(4, Number(speakerId) || 0));
  const voice = VOICES[clampedId];

  const rawText = (text || '').trim();
  if (!rawText) throw new Error('Vui lòng nhập văn bản cần đọc.');

  const processedText = normalize ? normalizeVietnamese(rawText) : rawText;
  if (!processedText) throw new Error('Văn bản sau khi chuẩn hóa không có nội dung.');

  const { session, config } = await ensureLoaded(onProgress);
  const sampleRate = config.audio.sample_rate;
  const effLengthScale = Math.max(0.4, Math.min(2.5, voice.defaultLengthScale / Math.max(0.5, speedMultiplier)));

  const chunks = splitTextChunks(processedText);
  const pauseSamples = new Int16Array(Math.floor(sampleRate * 0.18));
  const pcmParts = [];
  let totalSamples = 0;

  for (let i = 0; i < chunks.length; i += 1) {
    onProgress?.({ stage: 'synth', current: i + 1, total: chunks.length, voiceName: voice.name });
    const sentences = await phonemizeText(chunks[i]);

    for (const phonemes of sentences) {
      if (!phonemes.length) continue;
      const ids = phonemesToIds(phonemes, config.phoneme_id_map);
      const inputTensor = new ort.Tensor('int64', BigInt64Array.from(ids.map(BigInt)), [1, ids.length]);
      const lengthsTensor = new ort.Tensor('int64', BigInt64Array.from([BigInt(ids.length)]), [1]);
      const scalesTensor = new ort.Tensor('float32', new Float32Array([noiseScale, effLengthScale, noiseW]), [3]);
      const sidTensor = new ort.Tensor('int64', BigInt64Array.from([BigInt(clampedId)]), [1]);

      const outputs = await session.run({
        input: inputTensor,
        input_lengths: lengthsTensor,
        scales: scalesTensor,
        sid: sidTensor,
      });

      const audioFloat = outputs.output.data;
      const pcm = float32ToInt16(audioFloat);
      pcmParts.push(pcm);
      totalSamples += pcm.length;
    }

    if (i < chunks.length - 1) {
      pcmParts.push(pauseSamples);
      totalSamples += pauseSamples.length;
    }
  }

  if (totalSamples === 0) {
    throw new Error('Không tạo được dữ liệu âm thanh từ văn bản đã nhập.');
  }

  const pcmAll = new Int16Array(totalSamples);
  let pos = 0;
  for (const part of pcmParts) {
    pcmAll.set(part, pos);
    pos += part.length;
  }

  const wavBlob = pcm16ToWavBlob(pcmAll, sampleRate);
  const durationSeconds = Number((totalSamples / sampleRate).toFixed(2));

  return {
    pcm: pcmAll,
    wavBlob,
    sampleRate,
    durationSeconds,
    voice,
    rawText,
    processedText,
  };
}

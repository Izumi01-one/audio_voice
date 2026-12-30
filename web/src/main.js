import './style.css';
import { normalizeVietnamese } from './normalizer.js';
import {
  VOICES,
  isModelCached,
  pcm16ToMp3Blob,
  synthesizeSpeech,
} from './ttsEngine.js';

const SAMPLE_BANK_TEXT =
  'Chào mừng bạn đến với Cake by VPBank! ' +
  'Ngày 15/03/2026 lúc 14:30, giao dịch chuyển khoản 8.560.000 đồng ' +
  'đã được xác thực bằng mã OTP 091234. Lãi suất tiết kiệm ưu đãi lên tới 6,5% mỗi năm.';

const voicesListEl = document.getElementById('voicesList');
const speedSlider = document.getElementById('speedSlider');
const speedValue = document.getElementById('speedValue');
const noiseScaleSlider = document.getElementById('noiseScaleSlider');
const noiseWSlider = document.getElementById('noiseWSlider');
const noiseValue = document.getElementById('noiseValue');
const normalizeToggle = document.getElementById('normalizeToggle');
const resetBtn = document.getElementById('resetBtn');

const textInput = document.getElementById('textInput');
const countsLabel = document.getElementById('countsLabel');
const normPreview = document.getElementById('normPreview');
const pasteBtn = document.getElementById('pasteBtn');
const sampleBtn = document.getElementById('sampleBtn');
const clearBtn = document.getElementById('clearBtn');
const themeBtn = document.getElementById('themeBtn');

const renderBtn = document.getElementById('renderBtn');
const playBtn = document.getElementById('playBtn');
const downloadWavBtn = document.getElementById('downloadWavBtn');
const downloadMp3Btn = document.getElementById('downloadMp3Btn');
const statusLabel = document.getElementById('statusLabel');
const durationLabel = document.getElementById('durationLabel');
const progressFill = document.getElementById('progressFill');
const audioPlayer = document.getElementById('audioPlayer');

const historyCountEl = document.getElementById('historyCount');
const historyListEl = document.getElementById('historyList');

let selectedSpeakerId = 0;
let isRendering = false;
let currentResult = null;
let currentAudioUrl = null;
const historyItems = [];

function formatDuration(sec) {
  const total = Math.max(0, Math.round(sec));
  const m = String(Math.floor(total / 60)).padStart(2, '0');
  const s = String(total % 60).padStart(2, '0');
  return `${m}:${s}`;
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function renderVoiceCards() {
  voicesListEl.innerHTML = '';
  for (const voice of VOICES) {
    const card = document.createElement('div');
    card.className = `voice-card${voice.speakerId === selectedSpeakerId ? ' active' : ''}`;
    card.innerHTML = `
      <div class="voice-top">
        <label class="voice-name">
          <input type="radio" name="voice" value="${voice.speakerId}" ${voice.speakerId === selectedSpeakerId ? 'checked' : ''} />
          <span>${voice.name}</span>
        </label>
        <button class="btn btn-secondary btn-sm sample-voice-btn" type="button">Nghe mẫu</button>
      </div>
      <div class="voice-meta">${voice.gender} · ${voice.region} · ${voice.role}</div>
      <div class="voice-desc">${voice.description}</div>
    `;

    card.addEventListener('click', (e) => {
      if (e.target.closest('.sample-voice-btn')) return;
      selectVoice(voice.speakerId);
    });

    card.querySelector('.sample-voice-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      selectVoice(voice.speakerId);
      runRender(voice.sampleText, false);
    });

    voicesListEl.appendChild(card);
  }
}

function selectVoice(speakerId) {
  selectedSpeakerId = speakerId;
  renderVoiceCards();
}

function updateCountsAndPreview() {
  const txt = textInput.value;
  const trimmed = txt.trim();
  const words = trimmed ? trimmed.split(/\s+/).length : 0;
  countsLabel.textContent = `${txt.length} ký tự · ${words} từ`;
  normPreview.textContent = !trimmed
    ? ''
    : normalizeToggle.checked
      ? normalizeVietnamese(trimmed)
      : trimmed;
}

function updateSliderLabels() {
  const sp = Number(speedSlider.value);
  speedValue.textContent = Math.abs(sp - 1.0) < 0.03 ? '1.00x (Chuẩn)' : `${sp.toFixed(2)}x`;
  noiseValue.textContent = `${Number(noiseScaleSlider.value).toFixed(2)} / ${Number(noiseWSlider.value).toFixed(2)}`;
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function buildFilename(result, ext) {
  const slugName = result.voice.name
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/\s+/g, '_');
  const code = result.voice.code.replace(/-/g, '_');
  const now = new Date();
  const stamp = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
    '_',
    String(now.getHours()).padStart(2, '0'),
    String(now.getMinutes()).padStart(2, '0'),
    String(now.getSeconds()).padStart(2, '0'),
  ].join('');
  return `cake_ai_${slugName}_${code}_${stamp}.${ext}`;
}

function downloadResult(result, ext) {
  if (!result) return;
  if (ext === 'mp3') {
    statusLabel.textContent = 'Đang nén MP3 trong trình duyệt...';
    const mp3Blob = pcm16ToMp3Blob(result.pcm, result.sampleRate);
    const filename = buildFilename(result, 'mp3');
    triggerDownload(mp3Blob, filename);
    statusLabel.textContent = `Đã tải về: ${filename} (${formatSize(mp3Blob.size)})`;
  } else {
    const filename = buildFilename(result, 'wav');
    triggerDownload(result.wavBlob, filename);
    statusLabel.textContent = `Đã tải về: ${filename} (${formatSize(result.wavBlob.size)})`;
  }
}

function setCurrentAudio(result, autoplay = true) {
  currentResult = result;
  if (currentAudioUrl) URL.revokeObjectURL(currentAudioUrl);
  currentAudioUrl = URL.createObjectURL(result.wavBlob);
  audioPlayer.src = currentAudioUrl;

  playBtn.disabled = false;
  downloadWavBtn.disabled = false;
  downloadMp3Btn.disabled = false;
  durationLabel.textContent = formatDuration(result.durationSeconds);

  if (autoplay) {
    audioPlayer.play().catch(() => {});
  }
}

function renderHistory() {
  historyCountEl.textContent = `${historyItems.length} bản thu`;
  if (historyItems.length === 0) {
    historyListEl.innerHTML =
      '<div class="empty-history">Chưa có bản thu nào. Nhập văn bản và bấm \'Render Giọng AI\' để tạo audio.</div>';
    return;
  }

  historyListEl.innerHTML = '';
  for (const item of historyItems) {
    const row = document.createElement('div');
    row.className = 'history-item';
    row.innerHTML = `
      <div class="history-info">[${item.time}] <strong>${item.result.voice.name}</strong> (${item.result.durationSeconds.toFixed(1)}s) — ${item.snippet}</div>
      <div class="history-actions">
        <button class="btn btn-secondary btn-sm hist-play" type="button">Nghe</button>
        <button class="btn btn-teal btn-sm hist-wav" type="button">WAV</button>
        <button class="btn btn-blue btn-sm hist-mp3" type="button">MP3</button>
      </div>
    `;
    row.querySelector('.hist-play').addEventListener('click', () => setCurrentAudio(item.result, true));
    row.querySelector('.hist-wav').addEventListener('click', () => downloadResult(item.result, 'wav'));
    row.querySelector('.hist-mp3').addEventListener('click', () => downloadResult(item.result, 'mp3'));
    historyListEl.appendChild(row);
  }
}

async function runRender(overrideText = null, addToHistory = true) {
  if (isRendering) return;
  const text = (overrideText ?? textInput.value).trim();
  if (!text) {
    statusLabel.textContent = 'Vui lòng nhập văn bản cần đọc trước khi render.';
    return;
  }

  isRendering = true;
  renderBtn.disabled = true;
  renderBtn.textContent = 'Đang render...';
  progressFill.style.width = '5%';

  const t0 = performance.now();
  try {
    const res = await synthesizeSpeech({
      text,
      speakerId: selectedSpeakerId,
      speedMultiplier: Number(speedSlider.value),
      noiseScale: Number(noiseScaleSlider.value),
      noiseW: Number(noiseWSlider.value),
      normalize: normalizeToggle.checked,
      onProgress: (ev) => {
        if (ev.stage === 'model') {
          if (ev.fromCache) {
            statusLabel.textContent = 'Đang nạp model CakeByVPBank từ bộ nhớ đệm trình duyệt...';
            progressFill.style.width = '35%';
          } else {
            const pct = Math.min(100, Math.round((ev.loaded / Math.max(1, ev.total)) * 100));
            statusLabel.textContent = `Đang tải model CakeByVPBank lần đầu: ${pct}% (${formatSize(ev.loaded)} / ${formatSize(ev.total)})`;
            progressFill.style.width = `${Math.max(8, Math.round(pct * 0.55))}%`;
          }
        } else if (ev.stage === 'init' || ev.stage === 'session') {
          statusLabel.textContent = ev.message;
          progressFill.style.width = '65%';
        } else if (ev.stage === 'synth') {
          const frac = 65 + Math.round((ev.current / Math.max(1, ev.total)) * 32);
          progressFill.style.width = `${Math.min(98, frac)}%`;
          statusLabel.textContent = `Đang render giọng ${ev.voiceName} (đoạn ${ev.current}/${ev.total})...`;
        }
      },
    });

    const elapsed = ((performance.now() - t0) / 1000).toFixed(2);
    progressFill.style.width = '100%';
    statusLabel.textContent = `Xong trong ${elapsed}s · Giọng ${res.voice.name} · ${res.durationSeconds.toFixed(2)}s audio · WAV ${formatSize(res.wavBlob.size)}`;
    setCurrentAudio(res, true);

    if (addToHistory) {
      const clean = res.rawText.replace(/\s+/g, ' ').trim();
      const snippet = clean.length > 68 ? `${clean.slice(0, 65)}...` : clean;
      historyItems.unshift({
        time: new Date().toLocaleTimeString('vi-VN', { hour12: false }),
        snippet,
        result: res,
      });
      if (historyItems.length > 20) historyItems.pop();
      renderHistory();
    }
  } catch (err) {
    progressFill.style.width = '0%';
    statusLabel.textContent = `Lỗi: ${err?.message || err}`;
  } finally {
    isRendering = false;
    renderBtn.disabled = false;
    renderBtn.textContent = 'Render Giọng AI (Ctrl+Enter)';
  }
}

// Event bindings
textInput.value = SAMPLE_BANK_TEXT;
renderVoiceCards();
updateCountsAndPreview();
updateSliderLabels();

isModelCached().then((cached) => {
  if (cached) {
    statusLabel.textContent = 'Model CakeByVPBank v3 đã có sẵn trong bộ nhớ đệm trình duyệt';
  }
});

textInput.addEventListener('input', updateCountsAndPreview);
textInput.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault();
    runRender();
  }
});

normalizeToggle.addEventListener('change', updateCountsAndPreview);
speedSlider.addEventListener('input', updateSliderLabels);
noiseScaleSlider.addEventListener('input', updateSliderLabels);
noiseWSlider.addEventListener('input', updateSliderLabels);

resetBtn.addEventListener('click', () => {
  speedSlider.value = '1.0';
  noiseScaleSlider.value = '0.667';
  noiseWSlider.value = '0.8';
  normalizeToggle.checked = true;
  updateSliderLabels();
  updateCountsAndPreview();
});

pasteBtn.addEventListener('click', async () => {
  try {
    const clip = await navigator.clipboard.readText();
    textInput.value = clip;
    updateCountsAndPreview();
  } catch {
    statusLabel.textContent = 'Trình duyệt không cấp quyền đọc clipboard, hãy bấm Ctrl+V trực tiếp.';
  }
});

sampleBtn.addEventListener('click', () => {
  textInput.value = SAMPLE_BANK_TEXT;
  updateCountsAndPreview();
});

clearBtn.addEventListener('click', () => {
  textInput.value = '';
  updateCountsAndPreview();
});

themeBtn.addEventListener('click', () => {
  const html = document.documentElement;
  const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  html.setAttribute('data-theme', next);
  themeBtn.textContent = next === 'dark' ? 'Sáng' : 'Tối';
});

renderBtn.addEventListener('click', () => runRender());

playBtn.addEventListener('click', () => {
  if (!currentAudioUrl) return;
  if (!audioPlayer.paused) {
    audioPlayer.pause();
    audioPlayer.currentTime = 0;
  } else {
    audioPlayer.currentTime = 0;
    audioPlayer.play().catch(() => {});
  }
});

audioPlayer.addEventListener('play', () => {
  playBtn.textContent = '■ Dừng';
});
audioPlayer.addEventListener('pause', () => {
  playBtn.textContent = '▶ Nghe lại';
});
audioPlayer.addEventListener('ended', () => {
  playBtn.textContent = '▶ Nghe lại';
});

downloadWavBtn.addEventListener('click', () => downloadResult(currentResult, 'wav'));
downloadMp3Btn.addEventListener('click', () => downloadResult(currentResult, 'mp3'));

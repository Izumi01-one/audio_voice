"""CakeByVPBank Piper TTS engine wrapper with WASM eSpeak fallback, WAV & MP3 rendering."""

from __future__ import annotations

import atexit
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

import lameenc
import numpy as np
from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice, SynthesisConfig

from normalizer import normalize_vietnamese

HF_REPO_ID = "CakeByVPBank/piper-pgl-v4-vi_VN-version39_epoch39"
MODEL_FILENAME = "vi_VN-csa-voice-piper-v3-medium.onnx"
CONFIG_FILENAME = "vi_VN-csa-voice-piper-v3-medium.onnx.json"

def get_bundle_dir() -> Path:
    """Return directory containing bundled assets (supports PyInstaller _MEIPASS)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


BASE_DIR = get_bundle_dir()
MODELS_DIR = BASE_DIR / "models"
WORKER_SCRIPT = BASE_DIR / "phonemizer_worker.mjs"


@dataclass(frozen=True)
class VoiceProfile:
    speaker_id: int
    code: str
    name: str
    gender: str
    region: str
    role: str
    description: str
    default_length_scale: float
    sample_text: str


VOICES: tuple[VoiceProfile, ...] = (
    VoiceProfile(
        speaker_id=0,
        code="femalenorth-01",
        name="Ngọc Lan",
        gender="Nữ",
        region="Miền Bắc",
        role="Phổ thông",
        description="Giọng nữ miền Bắc tự nhiên, cân bằng, phù hợp đọc tin tức và nội dung chung.",
        default_length_scale=1.0,
        sample_text="Xin chào, tôi là Ngọc Lan, giọng đọc AI của Cake by VPBank.",
    ),
    VoiceProfile(
        speaker_id=1,
        code="femalenorth-02",
        name="Minh Anh",
        gender="Nữ",
        region="Miền Bắc",
        role="Chuyên nghiệp / Dứt khoát",
        description="Giọng nữ miền Bắc rõ ràng, dứt khoát, phù hợp thông báo và hướng dẫn giao dịch.",
        default_length_scale=1.2,
        sample_text="Xin chào, tôi là Minh Anh. Quý khách vui lòng kiểm tra mã OTP trên ứng dụng.",
    ),
    VoiceProfile(
        speaker_id=2,
        code="malenorth-01",
        name="Quang Huy",
        gender="Nam",
        region="Miền Bắc",
        role="Phổ thông / Nhẹ nhàng",
        description="Giọng nam miền Bắc ấm áp, nhẹ nhàng, dễ nghe cho thuyết minh và đọc truyện.",
        default_length_scale=1.2,
        sample_text="Xin chào, tôi là Quang Huy, rất hân hạnh được đồng hành cùng bạn hôm nay.",
    ),
    VoiceProfile(
        speaker_id=3,
        code="femalenorth-03",
        name="Thu Hà",
        gender="Nữ",
        region="Miền Bắc",
        role="Chăm sóc khách hàng",
        description="Giọng nữ miền Bắc thân thiện, chuẩn tổng đài chăm sóc khách hàng.",
        default_length_scale=1.2,
        sample_text="Tổng đài Cake by VPBank xin nghe, Thu Hà có thể hỗ trợ gì cho anh chị ạ?",
    ),
    VoiceProfile(
        speaker_id=4,
        code="femalesouth-01",
        name="Yến Nhi",
        gender="Nữ",
        region="Miền Nam",
        role="Marketing / Truyền thông",
        description="Giọng nữ miền Nam truyền cảm, gần gũi, phù hợp quảng cáo và video ngắn.",
        default_length_scale=1.0,
        sample_text="Chào bạn nha, mình là Yến Nhi, giọng đọc nữ miền Nam từ Cake by VPBank.",
    ),
)

VOICE_BY_ID: dict[int, VoiceProfile] = {v.speaker_id: v for v in VOICES}


@dataclass
class SynthesisResult:
    wav_bytes: bytes
    export_bytes: bytes
    file_ext: str
    sample_rate: int
    duration_seconds: float
    speaker: VoiceProfile
    raw_text: str
    processed_text: str


class WasmEspeakPhonemizer:
    """Persistent Node.js worker running @echogarden/espeak-ng-emscripten for IPA conversion."""

    def __init__(self, script_path: Path = WORKER_SCRIPT) -> None:
        self.script_path = script_path
        self._proc: Optional[subprocess.Popen[str]] = None
        self._lock = threading.Lock()
        self._req_id = 0
        atexit.register(self.close)

    def _ensure_started(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        if not self.script_path.exists():
            raise FileNotFoundError(f"Missing phonemizer worker script: {self.script_path}")

        node_candidates = [
            BASE_DIR / "node.exe",
            Path(shutil.which("node")) if shutil.which("node") else None,
            Path(r"C:\Program Files\nodejs\node.exe"),
        ]
        node_bin = next((str(p) for p in node_candidates if p and p.exists()), "node")

        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self._proc = subprocess.Popen(
            [node_bin, str(self.script_path)],
            cwd=str(self.script_path.parent),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=creation_flags,
        )

        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline()
        if not ready_line:
            err = self._proc.stderr.read() if self._proc.stderr else ""
            self.close()
            raise RuntimeError(f"Khởi động Node eSpeak WASM thất bại: {err}")

        ready_obj = json.loads(ready_line)
        if not ready_obj.get("ready"):
            self.close()
            raise RuntimeError(f"Node eSpeak WASM không sẵn sàng: {ready_line}")
        return self._proc

    def _call_raw(self, text: str, voice: str = "vi") -> str:
        proc = self._ensure_started()
        assert proc.stdin is not None and proc.stdout is not None
        self._req_id += 1
        payload = json.dumps({"id": self._req_id, "voice": voice, "text": text}, ensure_ascii=False)
        proc.stdin.write(payload + "\n")
        proc.stdin.flush()

        resp_line = proc.stdout.readline()
        if not resp_line:
            # Restart once if the worker died unexpectedly
            self.close()
            proc = self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(payload + "\n")
            proc.stdin.flush()
            resp_line = proc.stdout.readline()

        if not resp_line:
            raise RuntimeError("Không nhận được phản hồi từ Node eSpeak WASM.")

        data = json.loads(resp_line)
        if not data.get("ok"):
            raise RuntimeError(f"eSpeak WASM lỗi: {data.get('error', data)}")
        return str(data.get("ipa", ""))

    def phonemize(self, text: str, voice: str = "vi") -> list[list[str]]:
        """Convert text into sentence-grouped NFD IPA phoneme lists matching Piper."""
        with self._lock:
            # Split into (clause, terminator) pairs so exact punctuation is preserved
            parts = re.split(r"([.!?;:,]+)", text.strip())
            clauses: list[tuple[str, str]] = []
            idx = 0
            while idx < len(parts):
                clause_txt = parts[idx].strip()
                term = ""
                if idx + 1 < len(parts):
                    raw_term = parts[idx + 1].strip()
                    if raw_term:
                        term = raw_term[0]
                if clause_txt:
                    clauses.append((clause_txt, term))
                elif term and clauses:
                    prev_txt, prev_term = clauses[-1]
                    if not prev_term:
                        clauses[-1] = (prev_txt, term)
                idx += 2

            all_sentences: list[list[str]] = []
            current_sentence: list[str] = []

            for c_idx, (clause_txt, term) in enumerate(clauses):
                raw_ipa = self._call_raw(clause_txt, voice=voice)
                # Strip language switch tags e.g. (en), (vi) and underscore phoneme ties
                clean_ipa_lines = [
                    re.sub(r"\s{2,}", " ", re.sub(r"\([^)]+\)", "", ln).replace("_", "")).strip()
                    for ln in raw_ipa.splitlines()
                    if ln.strip()
                ]
                clause_ipa = " ".join(x for x in clean_ipa_lines if x)
                if not clause_ipa:
                    continue

                is_sentence_end = term in (".", "!", "?")
                suffix = term
                if term and not is_sentence_end and c_idx < len(clauses) - 1:
                    suffix += " "
                elif not term and c_idx < len(clauses) - 1:
                    suffix = " "

                combined = clause_ipa + suffix
                current_sentence.extend(list(unicodedata.normalize("NFD", combined)))

                if is_sentence_end:
                    all_sentences.append(current_sentence)
                    current_sentence = []

            if current_sentence:
                all_sentences.append(current_sentence)

            return all_sentences

    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            finally:
                self._proc = None


def split_text_chunks(text: str, max_chars: int = 240) -> list[str]:
    """Split text on sentence/clause boundaries for stable synthesis of long texts."""
    cleaned = text.strip()
    if not cleaned:
        return []

    raw_sentences = re.split(r"(?<=[.!?;:])\s+", cleaned)
    chunks: list[str] = []
    current = ""

    for sentence in raw_sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            clauses = re.split(r"(?<=,)\s+", sentence)
            for clause in clauses:
                clause = clause.strip()
                if not clause:
                    continue
                if len(current) + len(clause) + 1 <= max_chars:
                    current = f"{current} {clause}".strip()
                else:
                    if current:
                        chunks.append(current)
                    current = clause
        elif len(current) + len(sentence) + 1 <= max_chars:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)

    return chunks


def pcm16_to_wav_bytes(pcm: np.ndarray, sample_rate: int) -> bytes:
    """Wrap mono int16 PCM samples into a WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def pcm16_to_mp3_bytes(pcm: np.ndarray, sample_rate: int, bit_rate: int = 192) -> bytes:
    """Encode mono int16 PCM samples to MP3 using LAME."""
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(bit_rate)
    encoder.set_in_sample_rate(sample_rate)
    encoder.set_channels(1)
    encoder.set_quality(2)
    mp3_data = encoder.encode(pcm.tobytes())
    mp3_data += encoder.flush()
    return bytes(mp3_data)


def wav_bytes_to_mp3_bytes(wav_bytes: bytes, bit_rate: int = 192) -> bytes:
    """Convert WAV container bytes into MP3 bytes without re-synthesizing."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sample_rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    pcm = np.frombuffer(frames, dtype=np.int16)
    return pcm16_to_mp3_bytes(pcm, sample_rate, bit_rate=bit_rate)


class CakeTTSEngine:
    """Thread-safe wrapper around the CakeByVPBank Piper TTS model."""

    def __init__(self, models_dir: Path = MODELS_DIR) -> None:
        self.models_dir = models_dir
        self._voice: Optional[PiperVoice] = None
        self._wasm_phonemizer = WasmEspeakPhonemizer()
        self._use_wasm_fallback: Optional[bool] = None
        self._lock = threading.Lock()

    def ensure_model_files(
        self, status_callback: Optional[Callable[[str], None]] = None
    ) -> tuple[Path, Path]:
        """Return local paths to ONNX & config JSON, downloading from Hugging Face if missing."""
        self.models_dir.mkdir(parents=True, exist_ok=True)
        onnx_path = self.models_dir / MODEL_FILENAME
        cfg_path = self.models_dir / CONFIG_FILENAME

        if not onnx_path.exists():
            if status_callback:
                status_callback("Đang tải model CakeByVPBank từ Hugging Face (~77 MB)...")
            hf_hub_download(
                repo_id=HF_REPO_ID,
                filename=MODEL_FILENAME,
                local_dir=str(self.models_dir),
            )
        if not cfg_path.exists():
            if status_callback:
                status_callback("Đang tải cấu hình model...")
            hf_hub_download(
                repo_id=HF_REPO_ID,
                filename=CONFIG_FILENAME,
                local_dir=str(self.models_dir),
            )
        return onnx_path, cfg_path

    def load(self, status_callback: Optional[Callable[[str], None]] = None) -> PiperVoice:
        """Load the ONNX voice model once."""
        if self._voice is None:
            with self._lock:
                if self._voice is None:
                    onnx_path, cfg_path = self.ensure_model_files(status_callback)
                    if status_callback:
                        status_callback("Đang nạp model giọng AI vào bộ nhớ...")
                    self._voice = PiperVoice.load(onnx_path, config_path=cfg_path)
        return self._voice

    def _phonemize(self, voice: PiperVoice, text: str) -> list[list[str]]:
        if self._use_wasm_fallback is None:
            try:
                res = voice.phonemize(text)
                self._use_wasm_fallback = False
                return res
            except (ImportError, OSError):
                self._use_wasm_fallback = True

        if self._use_wasm_fallback:
            return self._wasm_phonemizer.phonemize(text, voice=voice.config.espeak_voice)

        return voice.phonemize(text)

    def list_voices(self) -> list[dict]:
        return [asdict(v) for v in VOICES]

    def synthesize(
        self,
        text: str,
        speaker_id: int = 0,
        length_scale: Optional[float] = None,
        noise_scale: float = 0.667,
        noise_w_scale: float = 0.8,
        normalize: bool = True,
        audio_format: str = "wav",
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> SynthesisResult:
        """Synthesize Vietnamese text into WAV bytes (for playback) and requested export bytes."""
        clamped_id = max(0, min(4, int(speaker_id)))
        profile = VOICE_BY_ID[clamped_id]

        raw_text = (text or "").strip()
        if not raw_text:
            raise ValueError("Văn bản đầu vào không được để trống.")

        processed_text = normalize_vietnamese(raw_text) if normalize else raw_text
        if not processed_text:
            raise ValueError("Văn bản sau khi chuẩn hóa không có nội dung để đọc.")

        eff_length_scale = (
            float(length_scale)
            if length_scale is not None
            else profile.default_length_scale
        )
        eff_length_scale = max(0.4, min(2.5, eff_length_scale))
        eff_noise_scale = max(0.0, min(1.5, float(noise_scale)))
        eff_noise_w = max(0.0, min(1.5, float(noise_w_scale)))

        voice = self.load()
        sample_rate = voice.config.sample_rate
        syn_config = SynthesisConfig(
            speaker_id=clamped_id,
            length_scale=eff_length_scale,
            noise_scale=eff_noise_scale,
            noise_w_scale=eff_noise_w,
        )

        chunks = split_text_chunks(processed_text)
        pause_samples = np.zeros(int(sample_rate * 0.18), dtype=np.int16)
        pcm_parts: list[np.ndarray] = []

        with self._lock:
            total_chunks = len(chunks)
            for idx, chunk in enumerate(chunks):
                if progress_callback:
                    progress_callback(idx + 1, total_chunks)

                sentence_phonemes = self._phonemize(voice, chunk)
                for phonemes in sentence_phonemes:
                    if not phonemes:
                        continue
                    phoneme_ids = voice.phonemes_to_ids(phonemes)
                    audio_out = voice.phoneme_ids_to_audio(phoneme_ids, syn_config)
                    audio_float = (
                        audio_out[0] if isinstance(audio_out, tuple) else audio_out
                    )
                    clipped = np.clip(audio_float, -1.0, 1.0)
                    pcm_parts.append((clipped * 32767.0).astype(np.int16))

                if idx < total_chunks - 1:
                    pcm_parts.append(pause_samples)

        if not pcm_parts:
            raise RuntimeError("Không tạo được dữ liệu âm thanh từ văn bản đã nhập.")

        pcm_all = np.concatenate(pcm_parts)
        duration_seconds = round(len(pcm_all) / float(sample_rate), 2)
        wav_bytes = pcm16_to_wav_bytes(pcm_all, sample_rate)

        fmt = audio_format.lower().strip()
        if fmt == "mp3":
            export_bytes = pcm16_to_mp3_bytes(pcm_all, sample_rate)
            file_ext = "mp3"
        else:
            export_bytes = wav_bytes
            file_ext = "wav"

        return SynthesisResult(
            wav_bytes=wav_bytes,
            export_bytes=export_bytes,
            file_ext=file_ext,
            sample_rate=sample_rate,
            duration_seconds=duration_seconds,
            speaker=profile,
            raw_text=raw_text,
            processed_text=processed_text,
        )

    def shutdown(self) -> None:
        self._wasm_phonemizer.close()


engine = CakeTTSEngine()

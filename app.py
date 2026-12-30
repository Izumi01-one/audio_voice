"""CakeVoice Studio — Native Windows desktop app for CakeByVPBank AI Text-to-Speech."""

from __future__ import annotations

import atexit
import datetime as dt
import queue
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional
import winsound

import customtkinter as ctk

from normalizer import normalize_vietnamese
from tts_engine import VOICES, SynthesisResult, VoiceProfile, engine, wav_bytes_to_mp3_bytes

APP_TITLE = "CakeVoice Studio — Đọc Giọng AI CakeByVPBank"


def get_app_dir() -> Path:
    """Return writable directory next to the .exe (or script)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


OUTPUTS_DIR = get_app_dir() / "outputs"

ACCENT = "#E11D84"
ACCENT_HOVER = "#BE185D"
SECONDARY = "#334155"
SECONDARY_HOVER = "#475569"

SAMPLE_BANK_TEXT = (
    "Chào mừng bạn đến với Cake by VPBank! "
    "Ngày 15/03/2026 lúc 14:30, giao dịch chuyển khoản 8.560.000 đồng "
    "đã được xác thực bằng mã OTP 091234. Lãi suất tiết kiệm ưu đãi lên tới 6,5% mỗi năm."
)


@dataclass
class HistoryItem:
    created_at: str
    voice: VoiceProfile
    preview_text: str
    result: SynthesisResult


def format_seconds(sec: float) -> str:
    total = max(0, int(round(sec)))
    mins, rem = divmod(total, 60)
    return f"{mins:02d}:{rem:02d}"


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


class CakeVoiceApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(APP_TITLE)
        self.geometry("1100x740")
        self.minsize(940, 650)

        self.selected_speaker_id = tk.IntVar(value=0)
        self.speed_var = tk.DoubleVar(value=1.0)
        self.noise_scale_var = tk.DoubleVar(value=0.667)
        self.noise_w_var = tk.DoubleVar(value=0.8)
        self.normalize_var = tk.BooleanVar(value=True)
        self.theme_var = tk.StringVar(value="Tối")

        self._voice_cards: dict[int, ctk.CTkFrame] = {}
        self._current_result: Optional[SynthesisResult] = None
        self._temp_wavs: dict[int, Path] = {}
        self._history: list[HistoryItem] = []
        self._is_rendering = False
        self._is_playing = False
        self._play_started_at = 0.0
        self._play_duration = 0.0
        self._play_token = 0
        self._normalize_after_id: Optional[str] = None
        self._ui_queue: queue.Queue = queue.Queue()
        self._temp_dir = Path(tempfile.mkdtemp(prefix="cakevoice_tmp_"))
        self._temp_counter = 0
        atexit.register(self._cleanup_temp_dir)

        self._build_ui()
        self._select_voice(0)
        self._update_counts()
        self._schedule_normalize_preview()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Control-Return>", lambda _e: self._start_render())
        self.after(50, self._drain_ui_queue)

        # Warm up model in background so first synthesis is fast
        threading.Thread(target=self._warmup_engine, daemon=True).start()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ── Left Sidebar: Voices & Synthesis Controls ────────────────────────────
        sidebar = ctk.CTkFrame(self, width=360, corner_radius=14)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(14, 8), pady=14)
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(2, weight=1)

        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 6))
        ctk.CTkLabel(
            brand_frame,
            text="CakeVoice Studio",
            font=ctk.CTkFont(family="Segoe UI", size=21, weight="bold"),
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_frame,
            text="Model AI: CakeByVPBank Piper v3 (5 giọng tiếng Việt)",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray40", "gray70"),
        ).pack(anchor="w", pady=(2, 0))

        ctk.CTkLabel(
            sidebar,
            text="CHỌN GIỌNG ĐỌC",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=("gray45", "gray65"),
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(6, 4))

        voices_scroll = ctk.CTkScrollableFrame(sidebar, corner_radius=10, fg_color="transparent")
        voices_scroll.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        voices_scroll.grid_columnconfigure(0, weight=1)

        for idx, v in enumerate(VOICES):
            card = self._create_voice_card(voices_scroll, v)
            card.grid(row=idx, column=0, sticky="ew", padx=4, pady=4)
            self._voice_cards[v.speaker_id] = card

        # Controls card
        ctrl_frame = ctk.CTkFrame(sidebar, corner_radius=12)
        ctrl_frame.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 12))
        ctrl_frame.grid_columnconfigure(0, weight=1)

        # Speed slider
        speed_hdr = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        speed_hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))
        ctk.CTkLabel(
            speed_hdr,
            text="Tốc độ đọc",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="left")
        self.speed_value_label = ctk.CTkLabel(
            speed_hdr,
            text="1.00x (Chuẩn)",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=ACCENT,
        )
        self.speed_value_label.pack(side="right")

        self.speed_slider = ctk.CTkSlider(
            ctrl_frame,
            from_=0.6,
            to=1.8,
            number_of_steps=24,
            variable=self.speed_var,
            button_color=ACCENT,
            button_hover_color=ACCENT_HOVER,
            progress_color=ACCENT,
            command=self._on_speed_change,
        )
        self.speed_slider.grid(row=1, column=0, sticky="ew", padx=12, pady=(4, 8))

        # Expressiveness & rhythm sliders
        noise_hdr = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        noise_hdr.grid(row=2, column=0, sticky="ew", padx=12, pady=(2, 0))
        ctk.CTkLabel(
            noise_hdr,
            text="Biểu cảm / Ngữ điệu",
            font=ctk.CTkFont(family="Segoe UI", size=12),
        ).pack(side="left")
        self.noise_value_label = ctk.CTkLabel(
            noise_hdr,
            text="0.67 / 0.80",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=("gray45", "gray70"),
        )
        self.noise_value_label.pack(side="right")

        sliders_row = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        sliders_row.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 8))
        sliders_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkSlider(
            sliders_row,
            from_=0.2,
            to=1.1,
            variable=self.noise_scale_var,
            command=lambda _v: self._update_noise_label(),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkSlider(
            sliders_row,
            from_=0.2,
            to=1.1,
            variable=self.noise_w_var,
            command=lambda _v: self._update_noise_label(),
        ).grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # Normalize switch & Reset button
        opts_row = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        opts_row.grid(row=4, column=0, sticky="ew", padx=12, pady=(2, 10))
        self.normalize_switch = ctk.CTkSwitch(
            opts_row,
            text="Chuẩn hóa số, ngày, tiền tệ",
            variable=self.normalize_var,
            progress_color=ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=self._schedule_normalize_preview,
        )
        self.normalize_switch.pack(side="left")

        ctk.CTkButton(
            opts_row,
            text="Mặc định",
            width=66,
            height=26,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._reset_params,
        ).pack(side="right")

        # ── Right Workspace: Text Input, Render, Player, Export, History ─────────
        main = ctk.CTkFrame(self, corner_radius=14)
        main.grid(row=0, column=1, sticky="nsew", padx=(8, 14), pady=14)
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=3)
        main.grid_rowconfigure(2, weight=1)
        main.grid_rowconfigure(4, weight=2)

        # Top toolbar
        toolbar = ctk.CTkFrame(main, fg_color="transparent")
        toolbar.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))

        ctk.CTkLabel(
            toolbar,
            text="Văn bản đầu vào",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
        ).pack(side="left")

        self.counts_label = ctk.CTkLabel(
            toolbar,
            text="0 ký tự · 0 từ",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray45", "gray70"),
        )
        self.counts_label.pack(side="left", padx=(12, 0))

        # Right side utility buttons
        ctk.CTkSegmentedButton(
            toolbar,
            values=["Tối", "Sáng"],
            variable=self.theme_var,
            width=96,
            height=28,
            command=self._on_theme_change,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            toolbar,
            text="Xóa",
            width=54,
            height=28,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            command=self._clear_text,
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            toolbar,
            text="Mẫu Cake",
            width=82,
            height=28,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            command=self._insert_sample_text,
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            toolbar,
            text="Dán Clipboard",
            width=102,
            height=28,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            command=self._paste_clipboard,
        ).pack(side="right", padx=4)

        # Textbox
        self.text_input = ctk.CTkTextbox(
            main,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=14),
            wrap="word",
            border_width=1,
        )
        self.text_input.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 8))
        self.text_input.insert("1.0", SAMPLE_BANK_TEXT)
        self.text_input.bind("<KeyRelease>", self._on_text_edited)

        # Normalized preview panel
        norm_frame = ctk.CTkFrame(main, corner_radius=10)
        norm_frame.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 10))
        norm_frame.grid_columnconfigure(0, weight=1)
        norm_frame.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            norm_frame,
            text="Xem trước văn bản sau chuẩn hóa (cách AI sẽ đọc):",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=("gray45", "gray70"),
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(6, 2))

        self.norm_preview = ctk.CTkTextbox(
            norm_frame,
            height=64,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            wrap="word",
            fg_color="transparent",
        )
        self.norm_preview.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 6))
        self.norm_preview.configure(state="disabled")

        # Render & Player & Export Card
        action_card = ctk.CTkFrame(main, corner_radius=12)
        action_card.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 10))
        action_card.grid_columnconfigure(1, weight=1)

        top_action = ctk.CTkFrame(action_card, fg_color="transparent")
        top_action.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(10, 6))

        self.render_btn = ctk.CTkButton(
            top_action,
            text="Render Giọng AI  (Ctrl+Enter)",
            height=40,
            corner_radius=10,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            command=self._start_render,
        )
        self.render_btn.pack(side="left")

        self.play_btn = ctk.CTkButton(
            top_action,
            text="▶ Nghe thử",
            width=116,
            height=40,
            corner_radius=10,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            state="disabled",
            command=self._toggle_playback,
        )
        self.play_btn.pack(side="left", padx=(10, 6))

        self.save_wav_btn = ctk.CTkButton(
            top_action,
            text="⬇ Tải WAV",
            width=105,
            height=40,
            corner_radius=10,
            fg_color="#0F766E",
            hover_color="#0D9488",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            state="disabled",
            command=lambda: self._save_audio("wav"),
        )
        self.save_wav_btn.pack(side="right", padx=(6, 0))

        self.save_mp3_btn = ctk.CTkButton(
            top_action,
            text="⬇ Tải MP3",
            width=105,
            height=40,
            corner_radius=10,
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            state="disabled",
            command=lambda: self._save_audio("mp3"),
        )
        self.save_mp3_btn.pack(side="right", padx=(6, 0))

        # Status + playback progress bar
        status_row = ctk.CTkFrame(action_card, fg_color="transparent")
        status_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 10))
        status_row.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(
            status_row,
            text="Đang khởi tạo model CakeByVPBank...",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray40", "gray75"),
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.time_label = ctk.CTkLabel(
            status_row,
            text="00:00 / 00:00",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color=("gray40", "gray75"),
        )
        self.time_label.grid(row=0, column=1, sticky="e")

        self.progress_bar = ctk.CTkProgressBar(status_row, height=8, progress_color=ACCENT)
        self.progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.progress_bar.set(0.0)

        # Render history section
        hist_container = ctk.CTkFrame(main, corner_radius=12)
        hist_container.grid(row=4, column=0, sticky="nsew", padx=16, pady=(0, 14))
        hist_container.grid_columnconfigure(0, weight=1)
        hist_container.grid_rowconfigure(1, weight=1)

        hist_hdr = ctk.CTkFrame(hist_container, fg_color="transparent")
        hist_hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 2))
        ctk.CTkLabel(
            hist_hdr,
            text="Lịch sử Render trong phiên",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="left")
        self.history_count_label = ctk.CTkLabel(
            hist_hdr,
            text="0 bản thu",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=("gray45", "gray70"),
        )
        self.history_count_label.pack(side="right")

        self.history_scroll = ctk.CTkScrollableFrame(
            hist_container, corner_radius=8, fg_color="transparent", height=100
        )
        self.history_scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.history_scroll.grid_columnconfigure(0, weight=1)

        self.empty_history_label = ctk.CTkLabel(
            self.history_scroll,
            text="Chưa có bản thu nào. Nhập văn bản và bấm 'Render Giọng AI' để tạo audio.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray50", "gray60"),
        )
        self.empty_history_label.grid(row=0, column=0, pady=18)

    def _create_voice_card(self, parent: ctk.CTkBaseClass, voice: VoiceProfile) -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent, corner_radius=10, border_width=2, border_color=("gray80", "gray25"))
        card.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 2))

        radio = ctk.CTkRadioButton(
            top,
            text=f"{voice.name}",
            value=voice.speaker_id,
            variable=self.selected_speaker_id,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=lambda sid=voice.speaker_id: self._select_voice(sid),
        )
        radio.pack(side="left")

        ctk.CTkButton(
            top,
            text="Nghe mẫu",
            width=72,
            height=24,
            corner_radius=6,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=lambda sid=voice.speaker_id: self._preview_sample_voice(sid),
        ).pack(side="right")

        meta = ctk.CTkLabel(
            card,
            text=f"{voice.gender} · {voice.region} · {voice.role}",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=ACCENT,
            anchor="w",
        )
        meta.grid(row=1, column=0, sticky="w", padx=36, pady=(0, 2))

        desc = ctk.CTkLabel(
            card,
            text=voice.description,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=("gray40", "gray70"),
            justify="left",
            wraplength=235,
            anchor="w",
        )
        desc.grid(row=2, column=0, sticky="w", padx=36, pady=(0, 8))

        for widget in (card, meta, desc):
            widget.bind("<Button-1>", lambda _e, sid=voice.speaker_id: self._select_voice(sid))

        return card

    def _select_voice(self, speaker_id: int) -> None:
        self.selected_speaker_id.set(speaker_id)
        for sid, card in self._voice_cards.items():
            if sid == speaker_id:
                card.configure(border_color=ACCENT)
            else:
                card.configure(border_color=("gray80", "gray25"))

    def _enqueue_ui(self, fn) -> None:
        self._ui_queue.put(fn)

    def _drain_ui_queue(self) -> None:
        try:
            while True:
                fn = self._ui_queue.get_nowait()
                fn()
        except queue.Empty:
            pass
        self.after(50, self._drain_ui_queue)

    def _warmup_engine(self) -> None:
        try:
            engine.load(
                status_callback=lambda msg: self._enqueue_ui(
                    lambda m=msg: self.status_label.configure(text=m)
                )
            )
            self._enqueue_ui(
                lambda: self.status_label.configure(
                    text="Sẵn sàng · Model CakeByVPBank v3 (22,050 Hz) đã nạp"
                )
            )
        except Exception as exc:
            err_msg = str(exc)
            self._enqueue_ui(
                lambda e=err_msg: self.status_label.configure(text=f"Lỗi nạp model: {e}")
            )

    def _on_speed_change(self, val: float) -> None:
        if abs(val - 1.0) < 0.03:
            self.speed_value_label.configure(text="1.00x (Chuẩn)")
        else:
            self.speed_value_label.configure(text=f"{val:.2f}x")

    def _update_noise_label(self) -> None:
        self.noise_value_label.configure(
            text=f"{self.noise_scale_var.get():.2f} / {self.noise_w_var.get():.2f}"
        )

    def _reset_params(self) -> None:
        self.speed_var.set(1.0)
        self.noise_scale_var.set(0.667)
        self.noise_w_var.set(0.8)
        self.normalize_var.set(True)
        self._on_speed_change(1.0)
        self._update_noise_label()
        self._schedule_normalize_preview()

    def _on_theme_change(self, mode: str) -> None:
        ctk.set_appearance_mode("dark" if mode == "Tối" else "light")

    def _on_text_edited(self, _event=None) -> None:
        self._update_counts()
        self._schedule_normalize_preview()

    def _update_counts(self) -> None:
        txt = self.text_input.get("1.0", "end-1c")
        words = len(txt.split()) if txt.strip() else 0
        self.counts_label.configure(text=f"{len(txt)} ký tự · {words} từ")

    def _schedule_normalize_preview(self) -> None:
        if self._normalize_after_id is not None:
            self.after_cancel(self._normalize_after_id)
        self._normalize_after_id = self.after(150, self._refresh_normalize_preview)

    def _refresh_normalize_preview(self) -> None:
        self._normalize_after_id = None
        raw = self.text_input.get("1.0", "end-1c").strip()
        if not raw:
            preview = ""
        elif self.normalize_var.get():
            preview = normalize_vietnamese(raw)
        else:
            preview = raw

        self.norm_preview.configure(state="normal")
        self.norm_preview.delete("1.0", "end")
        self.norm_preview.insert("1.0", preview)
        self.norm_preview.configure(state="disabled")

    def _paste_clipboard(self) -> None:
        try:
            clip = self.clipboard_get()
        except tk.TclError:
            return
        self.text_input.delete("1.0", "end")
        self.text_input.insert("1.0", clip)
        self._on_text_edited()

    def _insert_sample_text(self) -> None:
        self.text_input.delete("1.0", "end")
        self.text_input.insert("1.0", SAMPLE_BANK_TEXT)
        self._on_text_edited()

    def _clear_text(self) -> None:
        self.text_input.delete("1.0", "end")
        self._on_text_edited()

    def _preview_sample_voice(self, speaker_id: int) -> None:
        self._select_voice(speaker_id)
        voice = VOICES[speaker_id]
        self._run_synthesis(
            text=voice.sample_text,
            speaker_id=speaker_id,
            save_to_history=False,
            autoplay=True,
        )

    def _start_render(self) -> None:
        text = self.text_input.get("1.0", "end-1c").strip()
        if not text:
            messagebox.showwarning("Thiếu văn bản", "Vui lòng nhập văn bản cần đọc trước khi render.")
            return
        self._run_synthesis(
            text=text,
            speaker_id=self.selected_speaker_id.get(),
            save_to_history=True,
            autoplay=True,
        )

    def _run_synthesis(
        self,
        text: str,
        speaker_id: int,
        save_to_history: bool,
        autoplay: bool,
    ) -> None:
        if self._is_rendering:
            return

        self._stop_playback()
        self._is_rendering = True
        self.render_btn.configure(state="disabled", text="Đang render...")
        self.play_btn.configure(state="disabled")
        self.save_wav_btn.configure(state="disabled")
        self.save_mp3_btn.configure(state="disabled")
        self.progress_bar.set(0.05)

        voice = VOICES[speaker_id]
        speed_mult = max(0.5, self.speed_var.get())
        eff_length_scale = voice.default_length_scale / speed_mult
        noise_scale = self.noise_scale_var.get()
        noise_w = self.noise_w_var.get()
        normalize = self.normalize_var.get()

        def worker() -> None:
            t0 = time.perf_counter()
            try:
                def on_progress(curr: int, total: int) -> None:
                    frac = max(0.1, min(0.95, curr / max(1, total)))
                    self._enqueue_ui(
                        lambda f=frac, c=curr, t=total: (
                            self.progress_bar.set(f),
                            self.status_label.configure(
                                text=f"Đang render giọng {voice.name} (đoạn {c}/{t})..."
                            ),
                        )
                    )

                res = engine.synthesize(
                    text=text,
                    speaker_id=speaker_id,
                    length_scale=eff_length_scale,
                    noise_scale=noise_scale,
                    noise_w_scale=noise_w,
                    normalize=normalize,
                    audio_format="wav",
                    progress_callback=on_progress,
                )
                elapsed = time.perf_counter() - t0
                self._enqueue_ui(
                    lambda r=res, el=elapsed: self._on_render_success(
                        r, el, save_to_history, autoplay
                    )
                )
            except Exception as exc:
                err_msg = str(exc)
                self._enqueue_ui(lambda e=err_msg: self._on_render_error(e))

        threading.Thread(target=worker, daemon=True).start()

    def _on_render_success(
        self,
        res: SynthesisResult,
        render_seconds: float,
        save_to_history: bool,
        autoplay: bool,
    ) -> None:
        self._is_rendering = False
        self._current_result = res
        self._get_or_create_temp_wav(res)

        self.render_btn.configure(state="normal", text="Render Giọng AI  (Ctrl+Enter)")
        self.play_btn.configure(state="normal")
        self.save_wav_btn.configure(state="normal")
        self.save_mp3_btn.configure(state="normal")
        self.progress_bar.set(1.0)

        size_str = format_size(len(res.wav_bytes))
        self.status_label.configure(
            text=(
                f"Xong trong {render_seconds:.2f}s · Giọng {res.speaker.name} · "
                f"{res.duration_seconds:.2f}s audio · WAV {size_str}"
            )
        )
        self.time_label.configure(text=f"00:00 / {format_seconds(res.duration_seconds)}")

        if save_to_history:
            snippet = res.raw_text.replace("\n", " ").strip()
            if len(snippet) > 68:
                snippet = snippet[:65] + "..."
            item = HistoryItem(
                created_at=dt.datetime.now().strftime("%H:%M:%S"),
                voice=res.speaker,
                preview_text=snippet,
                result=res,
            )
            self._history.insert(0, item)
            if len(self._history) > 20:
                self._history.pop()
            self._rebuild_history_list()

        if autoplay:
            self._start_playback(res)

    def _on_render_error(self, message: str) -> None:
        self._is_rendering = False
        self.render_btn.configure(state="normal", text="Render Giọng AI  (Ctrl+Enter)")
        if self._current_result is not None:
            self.play_btn.configure(state="normal")
            self.save_wav_btn.configure(state="normal")
            self.save_mp3_btn.configure(state="normal")
        self.progress_bar.set(0.0)
        self.status_label.configure(text=f"Lỗi render: {message}")
        messagebox.showerror("Không thể render audio", message)

    def _get_or_create_temp_wav(self, res: SynthesisResult) -> Path:
        key = id(res)
        existing = self._temp_wavs.get(key)
        if existing is not None and existing.exists():
            return existing
        self._temp_dir.mkdir(parents=True, exist_ok=True)
        self._temp_counter += 1
        wav_path = self._temp_dir / f"preview_{self._temp_counter}.wav"
        wav_path.write_bytes(res.wav_bytes)
        self._temp_wavs[key] = wav_path
        return wav_path

    def _toggle_playback(self) -> None:
        if self._is_playing:
            self._stop_playback()
        elif self._current_result is not None:
            self._start_playback(self._current_result)

    def _start_playback(self, res: SynthesisResult) -> None:
        self._stop_playback()
        wav_path = self._get_or_create_temp_wav(res)

        self._play_token += 1
        token = self._play_token
        self._is_playing = True
        self._play_started_at = time.perf_counter()
        self._play_duration = max(0.1, res.duration_seconds)
        self.play_btn.configure(text="■ Dừng")

        winsound.PlaySound(
            str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC
        )
        self._tick_playback(token)

    def _tick_playback(self, token: int) -> None:
        if not self._is_playing or token != self._play_token:
            return
        elapsed = time.perf_counter() - self._play_started_at
        if elapsed >= self._play_duration:
            self._is_playing = False
            self.play_btn.configure(text="▶ Nghe lại")
            self.progress_bar.set(1.0)
            self.time_label.configure(
                text=f"{format_seconds(self._play_duration)} / {format_seconds(self._play_duration)}"
            )
            return

        self.progress_bar.set(min(1.0, elapsed / self._play_duration))
        self.time_label.configure(
            text=f"{format_seconds(elapsed)} / {format_seconds(self._play_duration)}"
        )
        self.after(100, lambda: self._tick_playback(token))

    def _stop_playback(self) -> None:
        self._play_token += 1
        if self._is_playing:
            self._is_playing = False
            try:
                winsound.PlaySound(None, 0)
            except Exception:
                pass
        if self._current_result is not None:
            self.play_btn.configure(text="▶ Nghe lại")

    def _save_audio(self, fmt: str, result: Optional[SynthesisResult] = None) -> None:
        target_res = result or self._current_result
        if target_res is None:
            return

        ext = fmt.lower().strip()
        slug = target_res.speaker.code.replace("-", "_")
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"cake_ai_{target_res.speaker.name.lower().replace(' ', '_')}_{slug}_{stamp}.{ext}"

        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        file_types = (
            [("MP3 Audio (*.mp3)", "*.mp3")]
            if ext == "mp3"
            else [("WAV Audio (*.wav)", "*.wav")]
        )
        chosen = filedialog.asksaveasfilename(
            title=f"Lưu file âm thanh ({ext.upper()})",
            initialdir=str(OUTPUTS_DIR),
            initialfile=default_name,
            defaultextension=f".{ext}",
            filetypes=file_types,
        )
        if not chosen:
            return

        try:
            if ext == "mp3":
                data = wav_bytes_to_mp3_bytes(target_res.wav_bytes)
            else:
                data = target_res.wav_bytes
            Path(chosen).write_bytes(data)
            self.status_label.configure(
                text=f"Đã lưu thành công: {Path(chosen).name} ({format_size(len(data))})"
            )
        except Exception as exc:
            messagebox.showerror("Lỗi lưu file", f"Không thể ghi file audio:\n{exc}")

    def _rebuild_history_list(self) -> None:
        for child in self.history_scroll.winfo_children():
            child.destroy()

        self.history_count_label.configure(text=f"{len(self._history)} bản thu")
        if not self._history:
            return

        for idx, item in enumerate(self._history):
            row = ctk.CTkFrame(self.history_scroll, corner_radius=8)
            row.grid(row=idx, column=0, sticky="ew", padx=2, pady=3)
            row.grid_columnconfigure(0, weight=1)

            info = ctk.CTkLabel(
                row,
                text=(
                    f"[{item.created_at}] {item.voice.name} ({item.result.duration_seconds:.1f}s) — "
                    f"{item.preview_text}"
                ),
                font=ctk.CTkFont(family="Segoe UI", size=12),
                anchor="w",
            )
            info.grid(row=0, column=0, sticky="ew", padx=10, pady=6)

            ctk.CTkButton(
                row,
                text="Nghe",
                width=58,
                height=26,
                fg_color=SECONDARY,
                hover_color=SECONDARY_HOVER,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                command=lambda it=item: self._play_history_item(it),
            ).grid(row=0, column=1, padx=(4, 4), pady=4)

            ctk.CTkButton(
                row,
                text="WAV",
                width=50,
                height=26,
                fg_color="#0F766E",
                hover_color="#0D9488",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                command=lambda it=item: self._save_audio("wav", it.result),
            ).grid(row=0, column=2, padx=(2, 4), pady=4)

            ctk.CTkButton(
                row,
                text="MP3",
                width=50,
                height=26,
                fg_color="#2563EB",
                hover_color="#1D4ED8",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                command=lambda it=item: self._save_audio("mp3", it.result),
            ).grid(row=0, column=3, padx=(2, 8), pady=4)

    def _play_history_item(self, item: HistoryItem) -> None:
        self._current_result = item.result
        self.play_btn.configure(state="normal")
        self.save_wav_btn.configure(state="normal")
        self.save_mp3_btn.configure(state="normal")
        self._start_playback(item.result)

    def _cleanup_temp_dir(self) -> None:
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
        if self._temp_dir.exists():
            shutil.rmtree(self._temp_dir, ignore_errors=True)
            if self._temp_dir.exists():
                time.sleep(0.08)
                shutil.rmtree(self._temp_dir, ignore_errors=True)

    def _on_close(self) -> None:
        self._stop_playback()
        engine.shutdown()
        self._cleanup_temp_dir()
        self.destroy()


def main() -> None:
    app = CakeVoiceApp()
    app.mainloop()


if __name__ == "__main__":
    main()

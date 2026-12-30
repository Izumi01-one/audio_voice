# CakeVoice Studio — AI TTS CakeByVPBank

Ứng dụng đọc văn bản thành giọng nói tiếng Việt (**Text-to-Speech**) sử dụng model mã nguồn mở của **CakeByVPBank** (`CakeByVPBank/piper-pgl-v4-vi_VN-version39_epoch39`, 5 giọng đọc: Ngọc Lan, Minh Anh, Quang Huy, Thu Hà, Yến Nhi).

## 1. Phiên bản Web (Vercel — chạy 100% trong trình duyệt qua WebAssembly)

Nằm trong thư mục [`web/`](./web):
- Chạy bằng `onnxruntime-web` + `@echogarden/espeak-ng-emscripten` (WASM) + `@breezystack/lamejs` (xuất WAV & MP3).
- Model ONNX (~77 MB) được trình duyệt tải từ Hugging Face lần đầu và lưu vào `CacheStorage`.

### Deploy lên Vercel
- **Qua GitHub**: Kết nối repo này trên Vercel (đã cấu hình sẵn `vercel.json` ở thư mục gốc và `web/vercel.json`).
- **Qua CLI**:
  ```bash
  cd web
  npm install
  npx vercel --prod
  ```

## 2. Phiên bản Desktop Native (Windows)

- Chạy trực tiếp trên Windows bằng Python (`app.py` với `customtkinter`, `tts_engine.py`, `normalizer.py`).
- Cài đặt & chạy:
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  npm install
  .\Launch_CakeVoice.bat
  ```
- Đóng gói `.exe` bằng PyInstaller:
  ```powershell
  .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean CakeVoiceStudio.spec
  ```

# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = []
datas += collect_data_files("customtkinter")
datas += collect_data_files("piper_tts")
datas += [
    ("models/vi_VN-csa-voice-piper-v3-medium.onnx", "models"),
    ("models/vi_VN-csa-voice-piper-v3-medium.onnx.json", "models"),
    ("phonemizer_worker.mjs", "."),
    ("node_modules/@echogarden/espeak-ng-emscripten", "node_modules/@echogarden/espeak-ng-emscripten"),
]

binaries = [
    ("C:/Program Files/nodejs/node.exe", "."),
]

hiddenimports = [
    "lameenc",
    "onnxruntime",
    "piper_tts",
    "normalizer",
    "tts_engine",
] + collect_submodules("customtkinter")

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["piper_tts.espeakbridge"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CakeVoiceStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CakeVoiceStudio",
)

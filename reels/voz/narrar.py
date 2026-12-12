#!/usr/bin/env python3
"""Genera la narracion de un video con la voz guardada en config.json.
Uso: python3 narrar.py guion.txt salida.mp3
Requiere: pip install kokoro-onnx soundfile  y ffmpeg. Es gratis y corre local."""
import json, os, subprocess, sys, urllib.request
import soundfile as sf
from kokoro_onnx import Kokoro

here = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(here, "config.json")))
d = os.path.expanduser(cfg["modelo_dir"]); os.makedirs(d, exist_ok=True)
for f in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
    p = os.path.join(d, f)
    if not os.path.exists(p):
        print("Descargando", f); urllib.request.urlretrieve(f"{cfg['modelo_url']}/{f}", p)

texto = open(sys.argv[1], encoding="utf-8").read().strip()
print(f"{len(texto)} caracteres (costo: US$0, voz {cfg['voz_id']})")
k = Kokoro(os.path.join(d, "kokoro-v1.0.onnx"), os.path.join(d, "voices-v1.0.bin"))
audio, sr = k.create(texto, voice=cfg["voz_id"], speed=cfg["velocidad"], lang=cfg["idioma"])
wav = sys.argv[2] + ".wav"; sf.write(wav, audio, sr)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "192k", sys.argv[2]], check=True)
os.remove(wav); print(f"{len(audio)/sr:.1f} s -> {sys.argv[2]}")

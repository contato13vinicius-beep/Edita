"""Orquestra um trabalho completo: vídeo (loop) + áudio + montagem final."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .audio import render_audio
from .encode import render_video
from .engine import Engine
from .scene import load_scene

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"

DURATIONS = {"10s": 10, "20s": 20, "1h": 3600, "2h": 7200, "3h": 10800, "8h": 28800}

VIDEO_DEFAULTS = {"width": 3840, "height": 2160, "fps": 30, "loop_seconds": 60.0, "bitrate_mbps": 30.0, "preset": "medium"}


def estimate_size_gb(duration_s, bitrate_mbps, audio_kbps=224):
    return duration_s * (bitrate_mbps * 1e6 + audio_kbps * 1e3) / 8 / 1e9


def assemble(loop_mp4, audio_path, duration_s, out_path, loop_s):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if duration_s > loop_s + 1e-6:
        cmd += ["-stream_loop", "-1"]
    cmd += ["-i", str(loop_mp4)]
    if audio_path:
        cmd += ["-i", str(audio_path)]
    cmd += ["-map", "0:v:0"]
    if audio_path:
        cmd += ["-map", "1:a:0"]
    cmd += ["-c", "copy", "-t", f"{duration_s:.3f}", "-movflags", "+faststart", str(out_path)]
    subprocess.run(cmd, check=True)


def run_job(cfg: dict, progress=lambda stage, pct, msg="": None):
    scene = load_scene(cfg["scene"])
    v = dict(VIDEO_DEFAULTS, **(cfg.get("video") or {}))
    D = float(cfg.get("duration_seconds", 20))
    name = cfg.get("name") or f"{scene.dir.name}_{int(D)}s"
    out_dir = Path(cfg.get("out_dir") or OUTPUT / name)
    out_dir.mkdir(parents=True, exist_ok=True)
    loop_s = min(float(v["loop_seconds"]), D)
    au = cfg.get("audio") or {}
    has_audio = bool(au.get("music") or au.get("ambience"))
    final = out_dir / f"{name}.mp4"

    free = shutil.disk_usage(out_dir).free / 1e9
    need = estimate_size_gb(D, v["bitrate_mbps"]) * 1.05 + estimate_size_gb(loop_s, v["bitrate_mbps"]) + 0.5
    if need > free and not cfg.get("ignore_disk"):
        raise RuntimeError(f"Espaço em disco insuficiente: preciso de ~{need:.1f} GB e há {free:.1f} GB livres em {out_dir}")

    progress("setup", 0.0, "Carregando cena e preparando imagem 4K…")
    eng = Engine(scene, cfg.get("settings"), v["width"], v["height"], v["fps"], loop_s)
    loop_mp4 = out_dir / ("loop.mp4" if D > loop_s else f"{name}_video.mp4")
    progress("video", 0.0, f"Renderizando loop de {loop_s:.0f}s ({eng.n_frames} frames)…")
    render_video(eng, loop_mp4, v["bitrate_mbps"], v["preset"], cfg.get("workers"),
                 progress=lambda p, m: progress("video", p, m))
    audio_path = None
    if has_audio:
        audio_path = out_dir / "audio.m4a"
        progress("audio", 0.0, "Mixando áudio (crossfade + ambiências)…")
        render_audio(audio_path, D, au.get("music"), au.get("ambience"), au.get("music_db", 0.0), au.get("xfade", 6.0),
                     au.get("shuffle", False), au.get("fade_in", 3.0), au.get("fade_out", 6.0),
                     normalize=au.get("normalize", True), progress=lambda p: progress("audio", p, "Mixando áudio…"))
    progress("assemble", 0.0, f"Montando MP4 final de {D:.0f}s…")
    assemble(loop_mp4, audio_path, D, final, loop_s)
    if not cfg.get("keep_intermediate", True) and D > loop_s:
        pass
    progress("done", 1.0, str(final))
    return final

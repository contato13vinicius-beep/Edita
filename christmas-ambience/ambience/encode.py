"""Renderização do loop de vídeo: frames em paralelo (fork) → FFmpeg (H.264)."""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
from collections import deque

_ENGINE = None


def _init_engine(engine):
    global _ENGINE
    _ENGINE = engine


def _render(i):
    return _ENGINE.frame_bytes(i)


def ffmpeg_video_cmd(W, H, fps, out_path, bitrate_mbps=30.0, preset="medium", crf=None):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
           "-c:v", "libx264", "-preset", preset, "-profile:v", "high",
           "-g", str(fps), "-keyint_min", str(fps), "-sc_threshold", "0", "-bf", "2",
           "-x264-params", "open-gl=0:ref=4", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    if crf is not None:
        cmd += ["-crf", str(crf)]
    else:
        cmd += ["-b:v", f"{bitrate_mbps}M", "-maxrate", f"{bitrate_mbps * 1.3:.1f}M", "-bufsize", f"{bitrate_mbps * 2:.1f}M"]
    cmd += ["-an", "-movflags", "+faststart", str(out_path)]
    return cmd


def render_video(engine, out_path, bitrate_mbps=30.0, preset="medium", workers=None, progress=None,
                 crf=None, n_frames=None):
    """Renderiza engine.n_frames frames e grava `out_path` (mp4 sem áudio)."""
    n = n_frames or engine.n_frames
    workers = workers or max(1, (os.cpu_count() or 2))
    ctx = mp.get_context("fork")
    cmd = ffmpeg_video_cmd(engine.W, engine.H, engine.fps, out_path, bitrate_mbps, preset, crf)
    # o pool precisa nascer ANTES do FFmpeg: senão os workers herdam o pipe de stdin e o FFmpeg nunca recebe EOF
    pool = ctx.Pool(workers, initializer=_init_engine, initargs=(engine,))
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    pending = deque()
    nxt = done = 0
    inflight = workers * 2
    try:
        while done < n:
            while nxt < n and len(pending) < inflight:
                pending.append(pool.apply_async(_render, (nxt,)))
                nxt += 1
            data = pending.popleft().get()
            ff.stdin.write(data)
            done += 1
            if progress and (done % 5 == 0 or done == n):
                el = time.time() - t0
                progress(done / n, f"frame {done}/{n} · {done / max(el, 1e-6):.2f} fps · ETA {(n - done) / max(done / max(el, 1e-6), 1e-6):.0f}s")
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("FFmpeg falhou ao codificar o vídeo")
    finally:
        pool.terminate()
        pool.join()
        if ff.poll() is None:
            ff.kill()
    return out_path

"""Mixer de áudio em streaming: playlist com crossfade + camadas ambientes em loop → AAC."""
from __future__ import annotations

import json
import math
import random
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 48000
CH = 2


def probe_duration(path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception as e:
        raise RuntimeError(f"Não foi possível ler o áudio: {path}") from e


_LUFS_CACHE = {}


def measure_lufs(path) -> float:
    """Loudness integrada (EBU R128) via FFmpeg; com cache."""
    key = str(path)
    if key not in _LUFS_CACHE:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", key, "-vn", "-af", "ebur128", "-f", "null", "-"],
                           capture_output=True, text=True)
        import re
        m = re.findall(r"\n\s*I:\s*(-?\d+\.\d+) LUFS", r.stderr)
        _LUFS_CACHE[key] = float(m[-1]) if m else -23.0
    return _LUFS_CACHE[key]


class Reader:
    """Decodifica um arquivo via FFmpeg em blocos float32 estéreo 48 kHz."""

    def __init__(self, path):
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", str(CH), "-ar", str(SR), "-"],
                                  stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def read(self, n):
        need = n * CH * 4
        buf = b""
        while len(buf) < need:
            chunk = self.p.stdout.read(need - len(buf))
            if not chunk:
                break
            buf += chunk
        a = np.frombuffer(buf[: len(buf) // 8 * 8], np.float32).reshape(-1, CH)
        if len(a) < n:
            a = np.vstack([a, np.zeros((n - len(a), CH), np.float32)])
        return a

    def close(self):
        try:
            self.p.stdout.close()
            self.p.kill()
        except Exception:
            pass


@dataclass
class Entry:
    path: str
    start: int      # amostra inicial na linha do tempo
    length: int
    fi: int         # fade-in (amostras)
    fo: int         # fade-out
    gain: float
    reader: Reader | None = None
    pos: int = 0


def build_schedule(tracks, total_s, xfade_s, shuffle=False, seed=1):
    """tracks: [{path, gain_db, dur}] → lista de Entry cobrindo `total_s` segundos."""
    if not tracks:
        return []
    rnd = random.Random(seed)
    total = int(total_s * SR)
    entries, t, last = [], 0, None
    order = []
    while t < total:
        if not order:
            order = list(range(len(tracks)))
            if shuffle:
                rnd.shuffle(order)
                if len(order) > 1 and order[0] == last:
                    order.append(order.pop(0))
        i = order.pop(0)
        last = i
        tr = tracks[i]
        n = int(tr["dur"] * SR)
        xf = int(min(xfade_s, tr["dur"] / 3) * SR)
        first = not entries
        entries.append(Entry(tr["path"], t, n, 0 if first else xf, xf, 10 ** (tr.get("gain_db", 0) / 20)))
        t += n - xf
        if len(tracks) == 1 and n - xf <= 0:
            break
    return entries


class Layer:
    def __init__(self, tracks, gain_db, total_s, xfade_s, shuffle=False, seed=1, target_lufs=None, max_adj=15.0):
        probed = []
        for t in tracks:
            g = t.get("gain_db", 0.0)
            if target_lufs is not None:   # normaliza cada faixa para a mesma loudness (limitada a ±max_adj dB)
                g += max(-max_adj, min(max_adj, target_lufs - measure_lufs(t["path"])))
            probed.append(dict(t, dur=probe_duration(t["path"]), gain_db=g))
        self.entries = build_schedule(probed, total_s, xfade_s, shuffle, seed)
        self.gain = 10 ** (gain_db / 20)

    def block(self, p, n):
        out = np.zeros((n, CH), np.float32)
        for e in self.entries:
            if e.start >= p + n or e.start + e.length <= p:
                continue
            a0 = max(p, e.start)
            a1 = min(p + n, e.start + e.length)
            cnt = a1 - a0
            if e.reader is None:
                e.reader = Reader(e.path)
            seg = e.reader.read(cnt)
            k = np.arange(a0 - e.start, a1 - e.start)
            g = np.ones(cnt, np.float32)
            if e.fi:
                m = k < e.fi
                g[m] *= np.sin(0.5 * math.pi * k[m] / e.fi)
            if e.fo:
                rem = e.length - k
                m = rem < e.fo
                g[m] *= np.sin(0.5 * math.pi * rem[m] / e.fo)
            out[a0 - p:a1 - p] += seg * (g * e.gain)[:, None]
            if a1 >= e.start + e.length and e.reader:
                e.reader.close()
                e.reader = None
        return out * self.gain

    def close(self):
        for e in self.entries:
            if e.reader:
                e.reader.close()


def soft_limit(x, thr=0.82):
    ax = np.abs(x)
    m = ax > thr
    if m.any():
        x = x.copy()
        x[m] = np.sign(x[m]) * (thr + (1 - thr) * np.tanh((ax[m] - thr) / (1 - thr)))
    return x


def render_audio(out_path, total_s, music=None, ambience=None, music_db=0.0, xfade_s=6.0, shuffle=False,
                 fade_in_s=3.0, fade_out_s=6.0, bitrate="224k", progress=None, seed=1, normalize=True,
                 music_lufs=-16.0, ambience_lufs=-26.0):
    """music: [{path, gain_db}], ambience: [{path, gain_db}] (gain_db relativo à loudness-alvo). Escreve AAC (.m4a)."""
    layers = []
    if music:
        layers.append(Layer(music, music_db, total_s, xfade_s, shuffle, seed, music_lufs if normalize else None))
    for a in ambience or []:
        layers.append(Layer([dict(a, gain_db=0.0)], a.get("gain_db", 0.0), total_s, 2.5, False, seed,
                            ambience_lufs if normalize else None, max_adj=8.0))
    total = int(total_s * SR)
    ff = subprocess.Popen(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "f32le", "-ac", str(CH), "-ar", str(SR),
                           "-i", "-", "-c:a", "aac", "-b:a", bitrate, str(out_path)], stdin=subprocess.PIPE)
    B = SR * 2
    p = 0
    try:
        while p < total:
            n = min(B, total - p)
            mix = np.zeros((n, CH), np.float32)
            for ly in layers:
                mix += ly.block(p, n)
            idx = np.arange(p, p + n)
            env = np.ones(n, np.float32)
            fi, fo = int(fade_in_s * SR), int(fade_out_s * SR)
            if fi:
                m = idx < fi
                env[m] *= np.sin(0.5 * math.pi * idx[m] / fi)
            if fo:
                rem = total - idx
                m = rem < fo
                env[m] *= np.sin(0.5 * math.pi * rem[m] / fo)
            ff.stdin.write(soft_limit(mix * env[:, None]).astype("<f4").tobytes())
            p += n
            if progress and (p // B) % 10 == 0:
                progress(p / total)
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("FFmpeg falhou ao codificar o áudio")
    finally:
        for ly in layers:
            ly.close()
        if ff.poll() is None:
            ff.kill()
    return out_path

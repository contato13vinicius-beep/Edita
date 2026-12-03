"""Síntese procedural de ambiências e faixas de teste (originais, sem direitos autorais, sem rede)."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000
ASSETS = Path(__file__).resolve().parent.parent / "data" / "ambience"


def _write(path, x):
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def _shaped_noise(n, rng, lo, hi, slope=0.0):
    sp = rng.normal(size=n // 2 + 1) + 1j * rng.normal(size=n // 2 + 1)
    f = np.fft.rfftfreq(n, 1 / SR)
    sh = np.clip((f - lo) / max(lo * 0.5, 1), 0, 1) * np.clip((hi - f) / max(hi * 0.5, 1), 0, 1) / np.maximum(f, 20) ** slope
    return np.fft.irfft(sp * sh, n)


def _env(n, rng, cycles, depth):
    t = np.arange(n) / n
    e = np.zeros(n)
    for c in cycles:
        e += np.sin(2 * np.pi * (c * t + rng.random())) / len(cycles)
    return 1 - depth + depth * (0.5 + 0.5 * e / max(np.abs(e).max(), 1e-6))


def make_wind(seconds=60, seed=3):
    rng = np.random.default_rng(seed)
    n = seconds * SR
    ch = []
    for _ in range(2):
        low = _shaped_noise(n, rng, 30, 260, 0.2) * _env(n, rng, [2, 3, 5], 0.7)
        mid = _shaped_noise(n, rng, 200, 1500, 0.9) * _env(n, rng, [3, 7, 11], 0.85)
        hi = _shaped_noise(n, rng, 900, 3500, 1.2) * _env(n, rng, [5, 9, 13], 0.9)
        ch.append(low / low.std() * 0.5 + mid / mid.std() * 0.32 + hi / hi.std() * 0.07)
    x = np.stack(ch, 1)
    return x / np.abs(x).max() * 0.55


def make_fire(seconds=60, seed=5):
    rng = np.random.default_rng(seed)
    n = seconds * SR
    x = np.zeros((n, 2))
    base = _shaped_noise(n, rng, 40, 400, 0.4)
    x += (base / base.std() * 0.16)[:, None]
    for _ in range(int(seconds * 16)):
        pos = rng.integers(0, n)
        ln = int(rng.uniform(0.002, 0.03) * SR)
        burst = rng.normal(size=ln) * np.exp(-np.arange(ln) / (ln / rng.uniform(2.5, 6)))
        burst = np.diff(burst, prepend=0)
        amp = rng.exponential(0.20) * (2.5 if rng.random() < 0.04 else 1)
        idx = (pos + np.arange(ln)) % n
        pan = rng.random()
        x[idx, 0] += burst * amp * (1 - pan * 0.6)
        x[idx, 1] += burst * amp * (0.4 + pan * 0.6)
    return x / np.abs(x).max() * 0.6


def make_bells(seconds=60, seed=11):
    rng = np.random.default_rng(seed)
    n = seconds * SR
    x = np.zeros((n, 2))
    partials = [2350, 3180, 4310, 5620, 6890]
    pos_list = np.sort(rng.uniform(0, seconds - 4, 5)) * SR
    for P in pos_list:
        for k in range(rng.integers(9, 16)):
            t0 = int(P + rng.uniform(0, 0.9) * SR)
            ln = int(0.5 * SR)
            tt = np.arange(ln) / SR
            s = sum(np.sin(2 * np.pi * f * rng.uniform(0.985, 1.015) * tt) * rng.uniform(0.4, 1) for f in partials)
            s *= np.exp(-tt / rng.uniform(0.05, 0.14)) * 0.05 * rng.uniform(0.4, 1)
            pan = rng.random()
            idx = (t0 + np.arange(ln)) % n
            x[idx, 0] += s * (1 - pan * 0.7)
            x[idx, 1] += s * (0.3 + pan * 0.7)
    wet = np.zeros_like(x)
    for d, g in [(0.19, 0.45), (0.31, 0.35), (0.47, 0.25), (0.71, 0.15)]:
        wet += np.roll(x[:, ::-1], int(d * SR), axis=0) * g
    x = x + wet
    return x / np.abs(x).max() * 0.55


NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _f(n):
    name, octv = n[0], int(n[-1])
    semis = NOTE[name] + (1 if "#" in n else 0) + 12 * (octv - 4) - 9
    return 440 * 2 ** (semis / 12)


def _musicbox(notes, bpm, seed=0):
    beat = 60 / bpm
    total = sum(d for _, d in notes) * beat + 5
    n = int(total * SR)
    out = np.zeros(n)
    t = 0.0
    for name, d in notes:
        if name != "R":
            f = _f(name)
            ln = int(3.2 * SR)
            tt = np.arange(ln) / SR
            s = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2.0 * tt) * np.exp(-tt / 0.3)
                 + 0.18 * np.sin(2 * np.pi * f * 3.01 * tt) * np.exp(-tt / 0.15) + 0.08 * np.sin(2 * np.pi * f * 5.4 * tt) * np.exp(-tt / 0.06))
            s *= np.minimum(tt / 0.003, 1) * np.exp(-tt / 0.85) * 0.22
            i0 = int(t * SR)
            out[i0:i0 + ln] += s[: max(0, min(ln, n - i0))]
        t += d * beat
    wet = np.zeros(n)
    for d, g in [(0.067, 0.34), (0.113, 0.3), (0.171, 0.24), (0.241, 0.2), (0.337, 0.16), (0.457, 0.1)]:
        wet[int(d * SR):] += out[: n - int(d * SR)] * g
    y = out + wet
    st = np.stack([y, np.roll(y, int(0.011 * SR))], 1)
    return st / np.abs(st).max() * 0.6


def make_silent_night():
    m = []
    def add(s):
        for tok in s.split():
            n, d = tok.split(":")
            m.append((n, float(d)))
    add("G4:1.5 A4:.5 G4:1 E4:3 G4:1.5 A4:.5 G4:1 E4:3 D5:2 D5:1 B4:3 C5:2 C5:1 G4:3 "
        "A4:2 A4:1 C5:1.5 B4:.5 A4:1 G4:1.5 A4:.5 G4:1 E4:3 A4:2 A4:1 C5:1.5 B4:.5 A4:1 G4:1.5 A4:.5 G4:1 E4:3 "
        "D5:2 D5:1 F5:1.5 D5:.5 B4:1 C5:3 E5:3 C5:1 G4:1 E4:1 G4:1.5 F4:.5 D4:1 C4:3 R:3")
    add("G5:1.5 A5:.5 G5:1 E5:3 G5:1.5 A5:.5 G5:1 E5:3 D6:2 D6:1 B5:3 C6:2 C6:1 G5:3 C6:6")
    return _musicbox(m, 54)


def make_jingle():
    m = []
    for tok in ("E4:1 E4:1 E4:2 E4:1 E4:1 E4:2 E4:1 G4:1 C4:1.5 D4:.5 E4:4 F4:1 F4:1 F4:1.5 F4:.5 F4:1 E4:1 E4:1 E4:.5 E4:.5 "
                "E4:1 D4:1 D4:1 E4:1 D4:2 G4:2 E4:1 E4:1 E4:2 E4:1 E4:1 E4:2 E4:1 G4:1 C4:1.5 D4:.5 E4:4 "
                "F4:1 F4:1 F4:1 F4:1 F4:1 E4:1 E4:1 E4:.5 E4:.5 G4:1 G4:1 F4:1 D4:1 C4:4 R:2").split():
        n, d = tok.split(":")
        m.append((n, float(d)))
    return _musicbox(m, 112)


def make_rain(seconds=60, seed=21):
    rng = np.random.default_rng(seed); n = seconds * SR; ch = []
    for _ in range(2):
        a = _shaped_noise(n, rng, 600, 9000, 0.5) * _env(n, rng, [2, 4], 0.25)
        b = _shaped_noise(n, rng, 80, 500, 0.2) * 0.4
        d = np.zeros(n)
        for pos in rng.integers(0, n, seconds * 220):
            ln = int(0.012 * SR); d[(pos + np.arange(ln)) % n] += rng.normal(size=ln) * np.exp(-np.arange(ln) / (ln / 5)) * rng.uniform(0.2, 1)
        ch.append(a / a.std() * 0.5 + b / b.std() * 0.08 + d * 0.25)
    x = np.stack(ch, 1); return x / np.abs(x).max() * 0.55


def make_storm(seconds=60, seed=22):
    rng = np.random.default_rng(seed); n = seconds * SR
    x = make_wind(seconds, seed) * 1.0 + make_rain(seconds, seed) * 0.5
    for pos in np.sort(rng.integers(0, n, 4)):
        ln = int(3.5 * SR); t = np.arange(ln) / SR
        th = _shaped_noise(ln, rng, 25, 160, 0.3) * np.exp(-t / 1.1) * np.minimum(t / 0.05, 1)
        th = th / np.abs(th).max() * rng.uniform(0.35, 0.6)
        idx = (pos + np.arange(ln)) % n; x[idx, 0] += th; x[idx, 1] += np.roll(th, 400)
    return x / np.abs(x).max() * 0.6


def make_snowstorm(seconds=60, seed=23):
    rng = np.random.default_rng(seed); n = seconds * SR; ch = []
    for _ in range(2):
        low = _shaped_noise(n, rng, 40, 300, 0.2) * _env(n, rng, [1, 2, 4], 0.6)
        whistle = _shaped_noise(n, rng, 700, 2600, 0.6) * _env(n, rng, [3, 5, 8], 0.9)
        ch.append(low / low.std() * 0.6 + whistle / whistle.std() * 0.35)
    x = np.stack(ch, 1); return x / np.abs(x).max() * 0.6


def make_nature(seconds=60, seed=24):
    rng = np.random.default_rng(seed); n = seconds * SR; x = np.zeros((n, 2))
    for k in range(5):  # grilos
        f = rng.uniform(4200, 5200); ph = rng.random(); pan = rng.random()
        t = np.arange(n) / SR
        gate = (np.sin(2 * np.pi * (rng.integers(2, 4) * t / seconds * 20 + ph)) > 0.2) * (np.sin(2 * np.pi * 52 * t) > 0)
        s = np.sin(2 * np.pi * f * t) * gate * 0.025 * (0.7 + 0.3 * np.sin(2 * np.pi * (3 * t / seconds + ph)))
        x[:, 0] += s * (1 - pan); x[:, 1] += s * pan
    for _ in range(seconds // 5):  # pássaros distantes
        t0 = rng.integers(0, n - SR); ln = int(0.25 * SR); t = np.arange(ln) / SR
        f = rng.uniform(2200, 3400) + 900 * np.sin(2 * np.pi * rng.uniform(8, 14) * t)
        s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.hanning(ln) * 0.05
        idx = (t0 + np.arange(ln)) % n; x[idx, 0] += s; x[idx, 1] += s * 0.7
    w = make_wind(seconds, seed) * 0.35
    x += w; return x / np.abs(x).max() * 0.55


def make_murmur(seconds=60, seed=25):
    rng = np.random.default_rng(seed); n = seconds * SR; ch = []
    for _ in range(2):
        tot = np.zeros(n)
        for v in range(9):
            lo = rng.uniform(250, 700); hi = lo * rng.uniform(2.2, 3.5)
            body = _shaped_noise(n, rng, lo, hi, 0.0)
            env = np.clip(_env(n, rng, list(rng.integers(40, 160, 3)), 1.0) - 0.35, 0, 1) ** 1.5
            tot += body / body.std() * env * rng.uniform(0.5, 1)
        ch.append(tot)
    x = np.stack(ch, 1); return x / np.abs(x).max() * 0.5


def make_village(seconds=60, seed=26):
    x = make_murmur(seconds, seed) * 0.55 + make_bells(seconds, seed) * 0.5 + make_wind(seconds, seed) * 0.25
    return x / np.abs(x).max() * 0.55


JOBS = {"vento_suave": make_wind, "lareira": make_fire, "sinos_natalinos": make_bells, "chuva": make_rain,
        "tempestade": make_storm, "neve_tempestade": make_snowstorm, "natureza_noite": make_nature,
        "conversas_distantes": make_murmur, "vila_antiga": make_village}


def generate_assets(force=False):
    ASSETS.mkdir(parents=True, exist_ok=True)
    for name, fn in JOBS.items():
        p = ASSETS / f"{name}.wav"
        if force or not p.exists():
            _write(p, fn())
    return sorted(ASSETS.glob("*.wav"))


if __name__ == "__main__":
    for p in generate_assets(True):
        print(p)

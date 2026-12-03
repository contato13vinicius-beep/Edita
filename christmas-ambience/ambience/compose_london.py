"""Trilha ORIGINAL em loop perfeito de 20 s — "Noite de Natal em Londres" (Sol maior, 60 BPM, 5 compassos).

Como o loop é sem emenda:
  * a partitura tem exatamente 20 batidas (20 s) e é totalmente determinística (mesmas "aleatoriedades" a cada repetição);
  * renderiza-se a partitura 3× seguidas (com reverb) e extrai-se a repetição do MEIO → as caudas de notas e do reverb
    do final se somam naturalmente ao início (periodicidade exata);
  * a ambiência é gerada de forma periódica (ruído por FFT com bins múltiplos de 1/20 Hz; eventos com enrolamento circular);
  * sem fade-in/out e sem silêncios; um único ganho global (nada de dinâmica que quebre a continuidade).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from ambience.compose import Mix, piano, strings, celesta, bell, reverb, hz, _adsr, TAU
from ambience.synth import SR, ASSETS, _write

LOOP_S = 20
OUT = ASSETS / "londres"

# raiz (baixo), acorde para cordas/arpejo
CH = {"G": (31, [55, 59, 62, 67]), "Em7": (40, [55, 59, 62, 64]), "Cmaj7": (36, [55, 59, 64, 67]),
      "Am7": (33, [55, 57, 60, 64]), "D": (38, [54, 57, 62, 66])}
PROG = ["G", "Em7", "Cmaj7", "Am7", "D"]
MEL = [[(0, 1.5, 83), (1.5, .5, 81), (2, 2, 79)],
       [(0, 2, 76), (2, 1, 79), (3, 1, 83)],
       [(0, 1.5, 84), (1.5, .5, 83), (2, 2, 79)],
       [(0, 2, 81), (2, 1, 79), (3, 1, 76)],
       [(0, 1.5, 78), (1.5, .5, 81), (2, 1.5, 74), (3.5, .5, 81)]]      # termina em Lá → resolve no Si (compasso 1)


def harp(m, vel, rng):
    f0 = hz(m)
    n = int(3.4 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    sig = np.zeros(n, np.float32)
    for k in range(1, 9):
        if f0 * k > 8000:
            break
        sig += (1.0 / k ** 1.25) * np.sin(TAU * f0 * k * (1 + 0.0002 * k * k) * t + rng.uniform(0, TAU)) * np.exp(-t / (2.3 / (1 + 0.35 * (k - 1))))
    pl = rng.normal(0, 1, int(0.01 * SR)).astype(np.float32)
    sig[:len(pl)] += 0.05 * np.convolve(pl, np.ones(5) / 5, "same") * np.exp(-np.arange(len(pl)) / (0.003 * SR))
    return sig * _adsr(n, 0.003, 0.4) * vel


def _r(bar, idx, tag):
    return np.random.default_rng(10007 * (bar % 5) + 131 * idx + tag)


def make_music(seed=0):
    reps = 3
    mx = Mix(reps * LOOP_S + 6, seed)
    for g in range(reps * 5):
        b = g % 5
        t0 = 1.0 + g * 4.0
        bass, ch = CH[PROG[b]]
        # cordas: acordes sobrepostos (ataque 1,3 s, cauda 2 s) → colchão contínuo sem "pulsar"
        for i, m in enumerate([ch[0] - 12, ch[1] - 12, ch[2] - 12, ch[3] - 12]):
            mx.add(t0 - 0.9, strings(m, 4.0 + 0.9 + 0.5, 0.26, _r(b, i, 1)), pan=(-0.55, -0.15, 0.2, 0.55)[i], gain=0.9)
        # piano: baixo + arpejo contínuo em colcheias (ritmo constante, sem pausas)
        mx.add(t0, piano(bass + 12, 3.0, 0.5, _r(b, 0, 2)), pan=-0.3, gain=0.85)
        pat = [ch[0] - 12, ch[2] - 12, ch[1] - 12, ch[3] - 12, ch[1] - 12, ch[2] - 12, ch[0], ch[2] - 12]
        for k, m in enumerate(pat):
            mx.add(t0 + k * 0.5, piano(m, 0.9, 0.24 + 0.05 * (k % 2 == 0), _r(b, k, 3)), pan=-0.2 + 0.05 * k, gain=0.6)
        for j, (bt, d, m) in enumerate(MEL[b]):
            mx.add(t0 + bt, piano(m, d * 0.98, 0.6 if bt == 0 else 0.5, _r(b, j, 4)), pan=0.1, gain=1.0)
        # harpa: pequenos glissandos ascendentes no tempo 3 (colorido, suave)
        for k, m in enumerate([ch[0], ch[1], ch[2], ch[3], ch[0] + 12]):
            mx.add(t0 + 2.0 + k * 0.11, harp(m + 12 if k < 4 else m, 0.17, _r(b, k, 5)), pan=0.45 - 0.2 * k, gain=0.8)
        # celesta: ecos agudos
        if b in (0, 2, 4):
            mx.add(t0 + 1.5, celesta(ch[(b + 1) % 4] + 24, 1.0, 0.22, _r(b, 1, 6)), pan=0.6, gain=0.8)
            mx.add(t0 + 3.5, celesta(ch[(b + 2) % 4] + 24, 1.0, 0.18, _r(b, 2, 6)), pan=-0.55, gain=0.8)
        # sinos natalinos discretos
        if b == 0:
            mx.add(t0 + 0.01, bell(79 + 24, 0.14, _r(b, 0, 7)), pan=-0.35, gain=0.8)
        if b == 2:
            mx.add(t0 + 2.0, bell(76 + 24, 0.10, _r(b, 0, 8)), pan=0.4, gain=0.8)
    # reverb com cauda longa → depois extrai o período do meio (já em regime estacionário)
    L, R = reverb(mx.L, mx.R, rt=3.0, wet=0.30)
    a, z = int((1.0 + LOOP_S) * SR), int((1.0 + 2 * LOOP_S) * SR)
    x = np.stack([L[a:z], R[a:z]], 1).astype(np.float32)
    return _level(x)


def _cconv(v, win):
    k = np.zeros(len(v)); k[:win] = 1.0 / win; k = np.roll(k, -win // 2)
    return np.fft.irfft(np.fft.rfft(v) * np.fft.rfft(k), len(v))


def _level(x, win_s=2.0, power=0.8):
    """Nivelador lento CIRCULAR (periódico): volume consistente nos 20 s sem criar emenda."""
    win = int(win_s * SR)
    env = np.sqrt(np.maximum(_cconv(np.mean(x ** 2, 1), win), 1e-12))
    g = (env / env.mean()) ** -power
    g = _cconv(g, win)
    return (x * g[:, None]).astype(np.float32)


def _pnoise(lo, hi, rng, slope=0.0):
    """Ruído PERIÓDICO (exatamente LOOP_S): espectro com fases aleatórias em bins múltiplos de 1/LOOP_S Hz."""
    n = LOOP_S * SR
    f = np.fft.rfftfreq(n, 1 / SR)
    amp = ((f >= lo) & (f <= hi)).astype(np.float64) * (np.maximum(f, 1) / 1000.0) ** slope
    ph = rng.uniform(0, TAU, len(f))
    x = np.fft.irfft(amp * np.exp(1j * ph), n)
    return (x / (np.abs(x).max() + 1e-9)).astype(np.float32)


def _circ_add(buf, t0, sig, gain=1.0):
    n = len(buf)
    i = int(t0 * SR) % n
    k = min(len(sig), n)
    idx = (np.arange(k) + i) % n
    np.add.at(buf, idx, sig[:k] * gain)


def make_ambience(seed=11):
    rng = np.random.default_rng(seed)
    n = LOOP_S * SR
    t = np.arange(n) / SR
    out = np.zeros((n, 2), np.float32)
    # murmúrio distante da cidade / vento leve (contínuo, periódico)
    for c in range(2):
        out[:, c] += 0.10 * _pnoise(90, 700, rng, slope=-1.0) + 0.04 * _pnoise(700, 2500, rng, slope=-1.5)
    # passos na neve: pares de "crunch" suaves
    steps = np.zeros((n, 2), np.float32)
    for tt in [1.2, 1.78, 4.4, 5.05, 7.9, 8.46, 10.3, 10.95, 13.6, 14.2, 16.1, 16.72, 18.4, 19.0]:
        m = int(0.11 * SR)
        s = rng.normal(0, 1, m)
        s = np.convolve(s, np.ones(8) / 8, "same") - np.convolve(s, np.ones(80) / 80, "same")
        s *= np.exp(-np.arange(m) / (0.03 * SR)) * (np.arange(m) > 0)
        s = (s / (np.abs(s).max() + 1e-9)).astype(np.float32) * rng.uniform(0.5, 1.0)
        p = rng.uniform(-0.7, 0.7)
        _circ_add(steps[:, 0], tt + rng.normal(0, .03), s, np.cos((p + 1) * np.pi / 4))
        _circ_add(steps[:, 1], tt + rng.normal(0, .03), s, np.sin((p + 1) * np.pi / 4))
    out += 0.22 * steps
    # sinos distantes (badalos longínquos, passa-baixa)
    bells = np.zeros(n, np.float32)
    for tt, m in [(3.0, 55), (9.0, 55), (15.0, 55), (6.0, 62), (12.0, 62)]:
        b = bell(m + 12, 0.5, rng)
        sp = np.fft.rfft(b)
        fr = np.fft.rfftfreq(len(b), 1 / SR)
        b = np.fft.irfft(sp / (1 + (fr / 1200.0) ** 4), len(b)).astype(np.float32)
        _circ_add(bells, tt, b, 0.5)
    out += 0.28 * np.stack([bells, np.roll(bells, int(0.012 * SR))], 1)
    # carruagem passando: cascos (clop-clop) + ronco de rodas, com passagem suave (envelope periódico)
    env = 0.5 - 0.5 * np.cos(TAU * (t - 6.0) / LOOP_S)                       # máximo no meio, nunca nega
    env = 0.25 + 0.75 * env ** 1.5
    hoof = np.zeros(n, np.float32)
    for k in range(22):
        tt = 0.9 * k + (0.0 if k % 2 == 0 else 0.22)
        m = int(0.12 * SR)
        s = rng.normal(0, 1, m)
        s = np.convolve(s, np.ones(60) / 60, "same") - np.convolve(s, np.ones(700) / 700, "same")
        s *= np.exp(-np.arange(m) / (0.025 * SR))
        _circ_add(hoof, tt, (s / (np.abs(s).max() + 1e-9)).astype(np.float32), 0.6)
    rumble = _pnoise(40, 220, rng, slope=-0.5)
    car = (0.35 * hoof + 0.10 * rumble) * env
    pan = 0.5 * np.sin(TAU * t / LOOP_S)
    out[:, 0] += (car * np.cos((pan + 1) * np.pi / 4)).astype(np.float32)
    out[:, 1] += (car * np.sin((pan + 1) * np.pi / 4)).astype(np.float32)
    return out.astype(np.float32)


def _lufs(path):
    import re
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?\d+\.?\d*) LUFS", r.stderr)[-1])


def _tmp_lufs(x):
    p = OUT / "_tmp.wav"
    _write(p, x)
    v = _lufs(p)
    p.unlink()
    return v


def build(force=True):
    OUT.mkdir(parents=True, exist_ok=True)
    music = make_music()
    amb = make_ambience()
    # alvos: música −17 LUFS, ambiência −34 LUFS (≈ −17 dB abaixo) ; mix final ≈ −16 LUFS
    music *= 10 ** ((-17.0 - _tmp_lufs(music)) / 20)
    amb *= 10 ** ((-33.0 - _tmp_lufs(amb)) / 20)
    mix = music + amb
    mix *= 10 ** ((-16.0 - _tmp_lufs(mix)) / 20)
    k = 10 ** ((-16.0 - _tmp_lufs(music + amb)) / 20)      # mesmo ganho global para os stems
    music, amb = music * np.float32(k), amb * np.float32(k)
    peak = max(np.abs(music).max(), np.abs(amb).max(), np.abs(music + amb).max())
    if peak > 0.89:
        g = np.float32(0.89 / peak)
        music, amb = music * g, amb * g
    for name, x in [("musica_londres_loop_20s.wav", music), ("ambiencia_londres_loop_20s.wav", amb), ("mix_londres_loop_20s.wav", music + amb)]:
        _write(OUT / name, x)
    return OUT


if __name__ == "__main__":
    print(build())

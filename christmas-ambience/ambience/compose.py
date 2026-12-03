"""Composição ORIGINAL (autoria própria, sem samples nem gravações de terceiros): "Noite de Natal na Vila".

Ré maior, 60 BPM, 24 compassos (~96 s): piano suave, cordas, celesta e sinos, com reverb de sala.
Síntese 100 % local (NumPy) → sem direitos autorais de terceiros; pode ser usada livremente no YouTube.
"""
from __future__ import annotations

import numpy as np

from ambience.synth import SR, ASSETS, _write

BPM = 60.0
BEAT = 60.0 / BPM
TAU = 2 * np.pi


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def _adsr(n, a, r, curve=2.0):
    e = np.ones(n, np.float32)
    na, nr = int(a * SR), int(r * SR)
    if na:
        e[:na] = np.linspace(0, 1, na) ** curve
    if nr:
        nr = min(nr, n)
        e[-nr:] *= np.linspace(1, 0, nr) ** curve
    return e


class Mix:
    def __init__(self, seconds, seed=7):
        self.n = int(seconds * SR)
        self.L = np.zeros(self.n + SR * 8, np.float32)
        self.R = np.zeros_like(self.L)
        self.rng = np.random.default_rng(seed)

    def add(self, t0, sig, pan=0.0, gain=1.0):
        i = int(t0 * SR)
        sig = sig.astype(np.float32) * gain
        j = min(len(self.L), i + len(sig))
        if i >= j:
            return
        a = np.cos((pan + 1) * np.pi / 4)
        b = np.sin((pan + 1) * np.pi / 4)
        self.L[i:j] += sig[:j - i] * a
        self.R[i:j] += sig[:j - i] * b


# ----------------------------------------------------------------------------- instrumentos
def piano(m, dur, vel, rng):
    """Piano por síntese aditiva: parciais levemente inarmônicos, decaimento mais rápido nos agudos,
    ruído de martelo filtrado e ressonância longa (pedal)."""
    f0 = hz(m)
    n = int((dur + 2.4) * SR)
    t = np.arange(n, dtype=np.float32) / SR
    B = 0.00012 * (m / 60.0) ** 2
    sig = np.zeros(n, np.float32)
    decay0 = 3.2 - 0.028 * (m - 36)
    for k in range(1, 15):
        fk = f0 * k * np.sqrt(1 + B * k * k)
        if fk > 9000:
            break
        amp = (1.0 / k ** 1.15) * (0.55 + 0.45 * vel) ** (k ** 0.5) * (1.0 if k != 7 else 0.35)
        dk = max(0.25, decay0 / (1 + 0.45 * (k - 1)))
        det = 1 + rng.normal(0, 0.0004)
        sig += amp * np.sin(TAU * fk * det * t + rng.uniform(0, TAU)) * np.exp(-t / dk)
        sig += 0.35 * amp * np.sin(TAU * fk * 1.0013 * t + rng.uniform(0, TAU)) * np.exp(-t / (dk * 0.75))  # corda dupla
    # martelo: breve ruído passa-baixa
    nh = int(0.012 * SR)
    h = rng.normal(0, 1, nh).astype(np.float32)
    h = np.convolve(h, np.ones(6) / 6, "same") * np.exp(-np.arange(nh) / (0.004 * SR))
    sig[:nh] += 0.09 * vel * h
    sig *= _adsr(n, 0.004, 0.35 + (0.5 if dur > 1.0 else 0.0))
    # soltar a tecla ao fim da duração (abafador suave)
    rel = np.ones(n, np.float32)
    k0 = int(dur * SR)
    rel[k0:] = np.exp(-(np.arange(n - k0)) / (0.55 * SR))
    return sig * rel * (0.5 + 0.5 * vel)


def strings(m, dur, vel, rng):
    """Ensemble de cordas: várias vozes levemente desafinadas, vibrato lento, ataque longo, brilho suave."""
    n = int((dur + 2.2) * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f0 = hz(m)
    sig = np.zeros(n, np.float32)
    for v in range(5):
        det = 2 ** (rng.uniform(-9, 9) / 1200)
        vr = rng.uniform(4.6, 5.6)
        vib = 1 + 0.0035 * np.sin(TAU * vr * t + rng.uniform(0, TAU)) * np.clip(t / 1.2, 0, 1)
        ph = np.cumsum(f0 * det * vib) / SR * TAU
        for k in range(1, 11):
            if f0 * k > 5200:
                break
            sig += np.sin(k * ph + rng.uniform(0, TAU)) / k ** 1.35 * (1.0 if k % 2 else 0.8)
    sig /= 5
    env = _adsr(n, 1.4, 1.8, 1.6)
    k0 = int(dur * SR)
    tail = np.ones(n, np.float32)
    tail[k0:] = np.exp(-np.arange(n - k0) / (0.7 * SR))
    return sig * env * tail * vel


def celesta(m, dur, vel, rng):
    f0 = hz(m)
    n = int(3.2 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    sig = (np.sin(TAU * f0 * t) * np.exp(-t / 1.5)
           + 0.42 * np.sin(TAU * f0 * 4.0 * t + 0.4) * np.exp(-t / 0.55)
           + 0.16 * np.sin(TAU * f0 * 6.9 * t) * np.exp(-t / 0.22)
           + 0.05 * np.sin(TAU * f0 * 10.1 * t) * np.exp(-t / 0.10))
    return sig * _adsr(n, 0.002, 0.2) * vel


def bell(m, vel, rng):
    f0 = hz(m)
    n = int(6.0 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    sig = np.zeros(n, np.float32)
    for r, a, d in [(1.0, 1.0, 3.2), (2.0, 0.55, 2.4), (2.76, 0.42, 1.8), (4.07, 0.22, 1.2), (5.40, 0.14, 0.8), (8.93, 0.05, 0.4)]:
        sig += a * np.sin(TAU * f0 * r * t + rng.uniform(0, TAU)) * np.exp(-t / d)
    return sig * _adsr(n, 0.003, 1.0) * vel


# ----------------------------------------------------------------------------- reverb
def reverb(L, R, seed=3, rt=3.1, wet=0.30, predelay=0.022):
    rng = np.random.default_rng(seed)
    n = int(rt * 1.1 * SR)
    t = np.arange(n) / SR
    outs = []
    for x in (L, R):
        ir = rng.normal(0, 1, n) * np.exp(-6.9 * t / rt)
        # absorção do ar: passa-baixa progressivo (reflexões tardias mais escuras)
        sp = np.fft.rfft(ir)
        fr = np.fft.rfftfreq(n, 1 / SR)
        sp *= 1.0 / (1 + (fr / 3800.0) ** 2)
        ir = np.fft.irfft(sp, n)
        ir[: int(predelay * SR)] = 0
        ir /= np.sqrt((ir ** 2).sum()) + 1e-9
        N = len(x) + n
        N2 = 1 << (N - 1).bit_length()
        y = np.fft.irfft(np.fft.rfft(x, N2) * np.fft.rfft(ir, N2), N2)[: len(x)]
        outs.append(y.astype(np.float32))
    return (1 - wet) * L + wet * outs[0] * 1.6, (1 - wet) * R + wet * outs[1] * 1.6


# ----------------------------------------------------------------------------- partitura
CHORDS = {  # raiz (baixo), acorde (cordas/arpejo)
    "D": (38, [57, 62, 66, 69]), "Bm": (35, [54, 59, 62, 66]), "G": (31, [55, 59, 62, 67]),
    "A": (33, [57, 61, 64, 69]), "F#m": (30, [57, 61, 66, 69]), "Em": (40, [55, 59, 64, 67]),
    "A7": (33, [55, 61, 64, 69]),
}
PROG_A = ["D", "Bm", "G", "A", "D", "F#m", "G", "A7"]
PROG_B = ["Bm", "G", "D", "A", "Bm", "G", "Em", "A"]
PROG = PROG_A + PROG_B + PROG_A[:7] + ["D"]

MEL_A = [[(0, 1.5, 78), (1.5, .5, 76), (2, 2, 74)], [(0, 2, 74), (2, 1, 76), (3, 1, 78)],
         [(0, 1.5, 79), (1.5, .5, 78), (2, 2, 76)], [(0, 2, 76), (2, 2, 73)],
         [(0, 1.5, 78), (1.5, .5, 81), (2, 2, 78)], [(0, 2, 81), (2, 1, 78), (3, 1, 76)],
         [(0, 2, 79), (2, 1, 78), (3, 1, 76)], [(0, 3, 76), (3, 1, 73)]]
MEL_B = [[(0, 2, 83), (2, 2, 81)], [(0, 1.5, 79), (1.5, .5, 81), (2, 2, 83)],
         [(0, 2, 81), (2, 1, 78), (3, 1, 81)], [(0, 2, 81), (2, 2, 76)],
         [(0, 1.5, 78), (1.5, .5, 79), (2, 2, 78)], [(0, 2, 74), (2, 2, 79)],
         [(0, 2, 76), (2, 1, 79), (3, 1, 78)], [(0, 4, 76)]]
MELODY = MEL_A + MEL_B + MEL_A[:7] + [[(0, 4, 74)]]


def make_noite_de_natal(seed=7, bars=24):
    rng = np.random.default_rng(seed)
    mx = Mix(bars * 4 * BEAT + 2, seed)
    for b in range(bars):
        t0 = b * 4 * BEAT
        bass, ch = CHORDS[PROG[b]]
        sec = 0 if b < 8 else (1 if b < 16 else 2)
        vel_sc = [0.82, 1.0, 0.9][sec]
        # cordas: acorde sustentado, sobrepostas entre compassos
        for i, m in enumerate(ch[:3] + [ch[0] - 12]):
            mx.add(t0, strings(m - (12 if i == 3 else 0) + (0 if i < 3 else 0), 4 * BEAT + 0.6, 0.28 * vel_sc, rng),
                   pan=(-0.5, 0.0, 0.5, -0.2)[i], gain=1.0 if sec else 0.8)
        # piano: baixo + arpejo suave
        mx.add(t0, piano(bass + 12, 3.2, 0.55 * vel_sc, rng), pan=-0.25, gain=0.9)
        arp = [ch[0] - 12, ch[1] - 12, ch[2] - 12, ch[1] - 12] if sec != 1 else [ch[0] - 12, ch[2] - 12, ch[1] - 12, ch[3] - 12]
        for k, m in enumerate(arp):
            mx.add(t0 + (k * 1.0 + 0.5) * BEAT, piano(m, 1.1, (0.30 + 0.05 * (k % 2)) * vel_sc, rng), pan=-0.15 + 0.1 * k, gain=0.75)
        # melodia (piano)
        for bt, d, m in MELODY[b]:
            v = (0.62 if bt == 0 else 0.52) * vel_sc
            mx.add(t0 + bt * BEAT + rng.normal(0, 0.006), piano(m, d * BEAT * 0.97, v, rng), pan=0.12, gain=1.0)
        # celesta: ecos agudos na 2ª seção e na volta
        if sec >= 1 or b >= 4:
            for bt in ((1.5, 3.5) if sec == 1 else (3.5,)):
                m = ch[(int(bt * 2) + b) % 3] + 12
                mx.add(t0 + bt * BEAT, celesta(m, 1.0, 0.20 * vel_sc, rng), pan=0.55 if bt < 3 else -0.5, gain=0.9)
        # sinos suaves a cada 4 compassos + no final
        if b % 4 == 0 and b > 0 or b == bars - 1:
            mx.add(t0 + 0.01, bell(ch[0] + 24, 0.16, rng), pan=-0.35, gain=0.9)
            mx.add(t0 + 2.0 * BEAT, bell(ch[2] + 24, 0.11, rng), pan=0.4, gain=0.9)
    L, R = reverb(mx.L, mx.R)
    n = mx.n + int(3.0 * SR)
    x = np.stack([L[:n], R[:n]], 1)
    # filtro suave nos graves extremos / agudos agressivos (escuta confortável)
    # nivelador lento (evita picos/vales súbitos de volume; preserva a dinâmica natural das notas)
    mono = np.abs(x).mean(1)
    win = int(1.6 * SR)
    env = np.sqrt(np.convolve(mono ** 2, np.ones(win) / win, "same")) + 1e-4
    g = np.clip((env / env[SR * 3:-SR * 4].mean()) ** -0.55, 0.6, 1.6)
    g = np.convolve(g, np.ones(win) / win, "same")
    x = x * g[:, None]
    fade = np.ones(n, np.float32)
    k = int(2.5 * SR)
    fade[:k] = np.linspace(0, 1, k) ** 1.5
    fade[-int(3 * SR):] = np.linspace(1, 0, int(3 * SR)) ** 1.5
    x *= fade[:, None]
    x *= 0.89 / (np.abs(x).max() + 1e-9)
    return x.astype(np.float32)


def generate_music(force=False):
    p = ASSETS / "musica_noite_de_natal_na_vila.wav"
    if force or not p.exists():
        ASSETS.mkdir(parents=True, exist_ok=True)
        _write(p, make_noite_de_natal())
    return p


if __name__ == "__main__":
    print(generate_music(True))

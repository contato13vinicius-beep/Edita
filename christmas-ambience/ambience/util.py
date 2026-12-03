"""Funções numéricas auxiliares (somente numpy + Pillow)."""
from __future__ import annotations

import math
import numpy as np
from PIL import Image

LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)


def cycles(loop_seconds: float, period_seconds: float) -> int:
    """Nº inteiro de ciclos por loop para um período aproximado (garante loop perfeito)."""
    return max(1, int(round(loop_seconds / max(period_seconds, 1e-3))))


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def gblur(a: np.ndarray, sigma: float, mode: str = "constant") -> np.ndarray:
    """Blur gaussiano via FFT (float32, 2-D ou HxWxC)."""
    if sigma <= 0.05:
        return a.astype(np.float32, copy=True)
    if a.ndim == 3:
        return np.stack([gblur(a[..., c], sigma, mode) for c in range(a.shape[2])], -1)
    pad = int(3 * sigma) + 1
    p = np.pad(a.astype(np.float32), pad, mode=mode)
    fy = np.fft.fftfreq(p.shape[0])[:, None]
    fx = np.fft.rfftfreq(p.shape[1])[None, :]
    k = np.exp(-2.0 * (math.pi * sigma) ** 2 * (fx * fx + fy * fy)).astype(np.float32)
    out = np.fft.irfft2(np.fft.rfft2(p) * k, s=p.shape)
    h, w = a.shape
    return out[pad:pad + h, pad:pad + w].astype(np.float32)


def value_noise(xs, ys, cell: float, rng: np.random.Generator) -> np.ndarray:
    """Ruído de valor suave em [0,1) avaliado nos pontos (xs, ys)."""
    gw = int(np.max(xs) / cell) + 3
    gh = int(np.max(ys) / cell) + 3
    grid = rng.random((gh, gw)).astype(np.float32)
    fx = xs / cell
    fy = ys / cell
    ix = fx.astype(np.int32)
    iy = fy.astype(np.int32)
    tx = smoothstep(fx - ix).astype(np.float32)
    ty = smoothstep(fy - iy).astype(np.float32)
    a = grid[iy, ix] * (1 - tx) + grid[iy, ix + 1] * tx
    b = grid[iy + 1, ix] * (1 - tx) + grid[iy + 1, ix + 1] * tx
    return a * (1 - ty) + b * ty


def fbm(size: int, rng: np.random.Generator, octaves: int = 5, first: int = 2) -> np.ndarray:
    """Ruído fractal quadrado (size x size) em [0,1]."""
    out = np.zeros((size, size), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        n = 2 ** (o + first)
        g = Image.fromarray((rng.random((n, n)) * 255).astype(np.uint8))
        g = g.resize((size, size), Image.BICUBIC)
        out += np.asarray(g, np.float32) / 255.0 * amp
        tot += amp
        amp *= 0.55
    out /= tot
    out -= out.min()
    out /= max(out.max(), 1e-6)
    return out


def pil_from(arr: np.ndarray) -> Image.Image:
    return Image.fromarray(np.ascontiguousarray(arr))

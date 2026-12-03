"""Efeitos animados. Todos são funções periódicas de t com nº INTEIRO de ciclos por loop,
portanto o frame em t = loop_seconds é idêntico ao frame em t = 0 (loop perfeito)."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

from .util import LUMA, cycles, fbm, gblur, smoothstep, value_noise

TAU = 2.0 * math.pi
GOLD = np.array([255, 196, 96], np.float32) / 255.0


@dataclass
class Ctx:
    W: int
    H: int
    L: float            # duração do loop em segundos
    fps: int
    base: np.ndarray    # frame base uint8 HxWx3
    mapper: object
    scene: dict
    S: dict             # configurações
    seed: int = 7

    @property
    def u(self):        # fator de escala em relação a 4K
        return self.W / 3840.0

    def rng(self, salt):
        return np.random.default_rng(self.seed * 1000 + salt)

    def box(self, b, pad=0):
        x0, y0, x1, y1 = self.mapper.box(b)
        return (max(0, int(x0 - pad)), max(0, int(y0 - pad)), min(self.W, int(math.ceil(x1 + pad))), min(self.H, int(math.ceil(y1 + pad))))


def _clipu8(a):
    return np.clip(a, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------------------- NEVE
class Snow:
    """Neve em 3 profundidades. Posição vertical: y = (y0 + k·P·t/L) mod P  (k inteiro ⇒ loop perfeito)."""

    LAYERS = [  # n, raio px(4K), alpha, velocidade px/s(4K), suavidade, balanço px, rajada px
        dict(n=2300, r=(1.0, 2.0), a=(0.30, 0.60), v=(70, 130), soft=0.55, sw=(3, 12), gust=8),
        dict(n=1000, r=(2.2, 3.8), a=(0.50, 0.85), v=(150, 270), soft=0.45, sw=(8, 26), gust=22),
        dict(n=240, r=(5.0, 11.0), a=(0.22, 0.48), v=(330, 560), soft=1.0, sw=(18, 60), gust=55),
    ]

    def __init__(self, c: Ctx):
        S = c.S
        self.c = c
        self.intensity = float(S.get("snow_intensity", 1.0))
        if self.intensity <= 0:
            self.n = 0
            return
        u = c.u
        size = float(S.get("snow_size", 1.0))
        speed = float(S.get("snow_speed", 1.0))
        wind = float(S.get("snow_wind", 1.0))
        opac = float(S.get("snow_opacity", 1.0))
        rng = c.rng(1)
        self.M = int(80 * u * max(size, 1.0)) + 30
        self.P = c.H + 2 * self.M
        area = c.W * c.H / (3840 * 2160)
        xs, ys, ks, sw, swc, swp, lean, gust, gph, spr = [], [], [], [], [], [], [], [], [], []
        self.sprites = []
        for li, ly in enumerate(self.LAYERS):
            n = int(ly["n"] * self.intensity * area)
            r = rng.uniform(*ly["r"], n) * u * size
            a = np.clip(rng.uniform(*ly["a"], n) * opac, 0, 1)
            v = rng.uniform(*ly["v"], n) * u * speed
            k = np.maximum(1, np.round(v * c.L / self.P)).astype(int)
            xs.append(rng.uniform(-self.M, c.W + self.M, n))
            ys.append(rng.uniform(0, self.P, n))
            ks.append(k)
            sw.append(rng.uniform(*ly["sw"], n) * u * wind)
            swc.append(rng.integers(max(1, int(c.L / 9)), max(2, int(c.L / 3)) + 1, n))
            swp.append(rng.random(n))
            lean.append(np.full(n, 0.07 * wind) + rng.normal(0, 0.012, n))
            gust.append(np.full(n, ly["gust"] * u * wind))
            gph.append(np.full(n, 0.0) + rng.normal(0, 0.03, n))
            # sprites (raio × alpha em baldes)
            rb = np.clip(np.round((r - r.min()) / max(r.max() - r.min(), 1e-6) * 5).astype(int), 0, 5)
            ab = np.clip(np.round(a * 6).astype(int), 1, 6)
            table = {}
            ids = np.zeros(n, int)
            for i in range(n):
                key = (li, rb[i], ab[i])
                if key not in table:
                    rr = r.min() + (r.max() - r.min()) * rb[i] / 5.0
                    table[key] = len(self.sprites)
                    self.sprites.append(self._sprite(rr, ab[i] / 6.0, ly["soft"]))
                ids[i] = table[key]
            spr.append(ids)
        cat = np.concatenate
        self.x0, self.y0, self.k = cat(xs), cat(ys), cat(ks)
        self.sw, self.swc, self.swp = cat(sw), cat(swc), cat(swp)
        self.lean, self.gust, self.gph = cat(lean), cat(gust), cat(gph)
        self.spr = cat(spr)
        self.n = len(self.x0)
        self.color = (255, 252, 244)

    @staticmethod
    def _sprite(R, alpha, soft):
        R = max(R, 0.6)
        h = int(math.ceil(R * (1 + soft))) + 2
        s = 2 * h + 1
        yy, xx = np.mgrid[-h:h + 1, -h:h + 1].astype(np.float32)
        d = np.sqrt(xx * xx + yy * yy)
        inner = R * (1 - soft * 0.9)
        a = np.clip(1 - (d - inner) / (R * (1 + soft) - inner + 0.7), 0, 1)
        a = a * a * (3 - 2 * a)
        return (h, Image.fromarray((a * alpha * 255).astype(np.uint8), "L"))

    def draw(self, img: Image.Image, t: float):
        if self.n == 0:
            return
        c = self.c
        ph = t / c.L
        s = self.y0 + self.k * self.P * ph
        y = np.mod(s, self.P) - self.M
        x = (self.x0 + self.lean * y + self.sw * np.sin(TAU * (self.swc * ph + self.swp))
             + self.gust * np.sin(TAU * (ph + self.gph)))
        W2 = c.W + 2 * self.M
        x = np.mod(x + self.M, W2) - self.M
        xi = np.rint(x).astype(int).tolist()
        yi = np.rint(y).astype(int).tolist()
        sp = self.spr.tolist()
        sprites, col, W, H = self.sprites, self.color, c.W, c.H
        paste = img.paste
        for i in range(self.n):
            h, m = sprites[sp[i]]
            px, py = xi[i] - h, yi[i] - h
            if px < -h * 2 or py < -h * 2 or px > W or py > H:
                continue
            paste(col, (px, py, px + 2 * h + 1, py + 2 * h + 1), m)


# ------------------------------------------------------------------------------- LUZES DA ÁRVORE
class TreeLights:
    """Detecta lâmpadas da região da árvore e as faz pulsar suavemente (grupos de fase)."""

    K = 10

    def __init__(self, c: Ctx):
        self.c = c
        self.items = []
        self.amp = float(c.S.get("tree_lights", 1.0))
        if self.amp <= 0:
            return
        u, L = c.u, c.L
        rng = c.rng(2)
        periods = np.array([3.2, 4.1, 4.9, 5.8, 7.0])
        self.cyc = np.array([cycles(L, p) for p in periods])
        self.gc = self.cyc[rng.integers(0, len(self.cyc), self.K)]
        self.gp = rng.random(self.K)
        for b in c.scene.get("light_regions", []):
            x0, y0, x1, y1 = c.box(b)
            if x1 - x0 < 20 or y1 - y0 < 20:
                continue
            reg = c.base[y0:y1, x0:x1].astype(np.float32)
            R, G, B = reg[..., 0], reg[..., 1], reg[..., 2]
            lum = reg @ LUMA
            top = lum - gblur(lum, 9 * u, "edge")
            warm = np.clip((R - B - 30) / 50, 0, 1) * np.clip((R - 185) / 40, 0, 1) * np.clip((G - 110) / 40, 0, 1)
            M = np.clip((top - 14) / 36, 0, 1) * warm
            M = np.clip(M * 1.4, 0, 1)
            bl = gblur(M, 2.2 * u)
            pk_img = Image.fromarray((np.clip(bl, 0, 1) * 255).astype(np.uint8))
            fsz = max(3, int(14 * u) | 1)
            mx = np.asarray(pk_img.filter(ImageFilter.MaxFilter(fsz)))
            pk = (np.asarray(pk_img) == mx) & (np.asarray(pk_img) > 45)
            py, px = np.nonzero(pk)
            idmap = np.zeros(M.shape, np.uint8)
            idmap[py, px] = rng.integers(1, self.K + 1, len(py)).astype(np.uint8)
            idmap = np.asarray(Image.fromarray(idmap).filter(ImageFilter.MaxFilter(max(3, int(18 * u) | 1))))
            core = (idmap > 0) & (M > 0.04)
            iy, ix = np.nonzero(core)
            ff = ((y0 + iy) * c.W + (x0 + ix)).astype(np.int64)
            w = M[iy, ix].astype(np.float32)
            gid = idmap[iy, ix].astype(np.int64) - 1
            # brilho (halo) em 1/4 de resolução por grupo
            ds = 4
            hh, ww = (M.shape[0] // ds) * ds, (M.shape[1] // ds) * ds
            glow = []
            for g in range(1, self.K + 1):
                lay = (M * (idmap == g))[:hh, :ww].reshape(hh // ds, ds, ww // ds, ds).mean((1, 3))
                glow.append(gblur(lay, 8 * u / ds) * 2.2)
            self.items.append(dict(box=(x0, y0, x1, y1), ff=ff, w=w, gid=gid, glow=np.stack(glow).astype(np.float32),
                                   size=(x1 - x0, y1 - y0), n=len(py)))

    def apply(self, arr: np.ndarray, t: float):
        if not self.items:
            return
        c = self.c
        a = 0.5 + 0.5 * np.sin(TAU * (self.gc * t / c.L + self.gp))
        a = a * a * (3 - 2 * a)
        flat = arr.reshape(-1, 3)
        for it in self.items:
            x0, y0, x1, y1 = it["box"]
            # brilho suave (halo dourado)
            g = np.tensordot(a, it["glow"], axes=(0, 0)).astype(np.float32)
            gi = Image.fromarray(g, "F").resize(it["size"], Image.BILINEAR)
            gl = np.asarray(gi, np.float32)[..., None] * (GOLD * 255.0 * 0.30 * self.amp)
            reg = arr[y0:y1, x0:x1]
            reg[:] = _clipu8(reg.astype(np.float32) + gl)
            # modulação do próprio bulbo
            v = flat[it["ff"]].astype(np.float32)
            m = 1.0 + (a[it["gid"]] - 0.5) * 0.9 * self.amp * it["w"]
            flat[it["ff"]] = _clipu8(v * m[:, None] + (a[it["gid"]] * it["w"] * 18.0 * self.amp)[:, None] * GOLD)


# ------------------------------------------------------------------------------- JANELAS
class Windows:
    """Cintilação quente e lenta nas janelas iluminadas (como luz de vela)."""

    def __init__(self, c: Ctx, exclude):
        self.c = c
        self.amp = float(c.S.get("window_flicker", 1.0))
        self.idx = None
        if self.amp <= 0:
            return
        u, L = c.u, c.L
        a = c.base.astype(np.float32)
        R, G, B = a[..., 0], a[..., 1], a[..., 2]
        lum = a @ LUMA
        w = np.clip((lum - 150) / 55, 0, 1) * np.clip((R - B - 60) / 45, 0, 1) * np.clip((B - 5) * 0 + 1, 0, 1)
        w[B > 175] = 0
        for e in exclude:
            w[e[1]:e[3], e[0]:e[2]] = 0
        self.idx = np.flatnonzero(w.ravel() > 0.04)
        self.w = w.ravel()[self.idx].astype(np.float32)
        rng = c.rng(3)
        self.gh, self.gw = 54, 96
        sx, sy = c.W / (self.gw - 1), c.H / (self.gh - 1)
        # campo de fases por pixel (ruído de valor em 3 escalas) → amostrado numa grade grossa
        ys, xs = np.mgrid[0:self.gh, 0:self.gw]
        xs = (xs * sx).ravel().astype(np.float32)
        ys = (ys * sy).ravel().astype(np.float32)
        self.cells = [(cycles(L, p), value_noise(xs, ys, cs * u, rng).reshape(self.gh, self.gw) * 2.4,
                       wt) for p, cs, wt in [(2.9, 150, 0.5), (4.6, 230, 0.3), (7.2, 380, 0.2)]]

    def apply(self, arr: np.ndarray, t: float):
        if self.idx is None or len(self.idx) == 0:
            return
        c = self.c
        m = np.zeros((self.gh, self.gw), np.float32)
        for cy, ph, wt in self.cells:
            m += wt * np.sin(TAU * (cy * t / c.L) + ph * TAU / 2.4)
        mi = Image.fromarray(m, "F").resize((c.W, c.H), Image.BILINEAR)
        mm = np.asarray(mi, np.float32).ravel()[self.idx]
        flat = arr.reshape(-1, 3)
        v = flat[self.idx].astype(np.float32)
        f = 1.0 + 0.085 * self.amp * self.w * mm
        flat[self.idx] = _clipu8(v * f[:, None])


# ------------------------------------------------------------------------------- ESTRELA
class Star:
    def __init__(self, c: Ctx):
        self.c = c
        self.amp = float(c.S.get("star_glow", 1.0))
        st = c.scene.get("star")
        self.ok = bool(st) and self.amp > 0
        if not self.ok:
            return
        u = c.u
        cx, cy = c.mapper.pt(st["x"], st["y"])
        R = c.mapper.length(st["r"])
        ext = int(R * 9)
        self.x0, self.y0 = int(cx - ext), int(cy - ext)
        self.x1, self.y1 = self.x0 + 2 * ext, self.y0 + 2 * ext
        yy, xx = np.mgrid[-ext:ext, -ext:ext].astype(np.float32)
        yy += 0.5
        xx += 0.5
        d = np.sqrt(xx * xx + yy * yy)
        self.halo1 = np.exp(-(d / (1.25 * R)) ** 2)
        self.halo2 = np.exp(-(d / (2.8 * R)) ** 2)
        self.win = smoothstep((ext - d) / (2.5 * R))
        ray = lambda p, q, lp, lq: np.exp(-np.abs(q) / lq) * np.exp(-(np.abs(p) / lp) ** 1.3)
        self.rays = (ray(xx, yy, 2.3 * R, 0.035 * R + 0.8) + ray(yy, xx, 2.5 * R, 0.035 * R + 0.8)
                     + 0.45 * (ray((xx + yy) * 0.7071, (xx - yy) * 0.7071, 1.9 * R, 0.03 * R + 0.8)
                               + ray((xx - yy) * 0.7071, (xx + yy) * 0.7071, 1.9 * R, 0.03 * R + 0.8)))
        # recorta se sair do quadro
        self.cyc_p = cycles(c.L, 5.5)
        self.cyc_f = cycles(c.L, 8.0)
        self.ph = c.rng(4).random(2)

    def apply(self, arr, t):
        if not self.ok:
            return
        c = self.c
        a = 0.5 + 0.5 * math.sin(TAU * (self.cyc_p * t / c.L + self.ph[0]))
        fl = max(0.0, math.sin(TAU * (self.cyc_f * t / c.L + self.ph[1]))) ** 4
        lay = (self.halo1 * (0.12 + 0.07 * a) + self.halo2 * (0.17 + 0.08 * a) + self.rays * (0.04 + 0.06 * a + 0.16 * fl)) * self.win
        x0, y0, x1, y1 = self.x0, self.y0, self.x1, self.y1
        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        dx1, dy1 = min(c.W, x1), min(c.H, y1)
        lay = lay[sy0:sy0 + dy1 - dy0, sx0:sx0 + dx1 - dx0]
        reg = arr[dy0:dy1, dx0:dx1]
        add = lay[..., None] * (GOLD * 255.0 * self.amp * 1.15)
        reg[:] = _clipu8(reg.astype(np.float32) + add)


# ------------------------------------------------------------------------------- GLINTS (brilhos nos enfeites)
class Glints:
    def __init__(self, c: Ctx):
        self.c = c
        self.amp = float(c.S.get("glints", 1.0))
        self.pts = []
        self.R = 0
        if self.amp <= 0:
            return
        u, rng = c.u, c.rng(5)
        R = max(8, int(26 * u))
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)
        d = np.sqrt(xx * xx + yy * yy)
        cross = np.exp(-np.abs(xx) / (0.07 * R + 0.5)) * np.exp(-(np.abs(yy) / (0.9 * R)) ** 1.5) + \
                np.exp(-np.abs(yy) / (0.07 * R + 0.5)) * np.exp(-(np.abs(xx) / (0.9 * R)) ** 1.5)
        self.spr = (np.exp(-(d / (0.32 * R)) ** 2) + 0.6 * cross) * np.clip(1 - d / (R * 1.4), 0, 1)
        self.R = R
        for g in c.scene.get("glints", []):
            x, y = c.mapper.pt(g["x"], g["y"])
            self.pts.append((int(x), int(y), cycles(c.L, rng.uniform(3.5, 8.0)), rng.random()))

    def apply(self, arr, t):
        c, R = self.c, self.R
        for x, y, cy, ph in self.pts:
            a = max(0.0, math.sin(TAU * (cy * t / c.L + ph))) ** 6
            if a < 0.02:
                continue
            x0, y0 = x - R, y - R
            if x0 < 0 or y0 < 0 or x0 + 2 * R + 1 > c.W or y0 + 2 * R + 1 > c.H:
                continue
            reg = arr[y0:y0 + 2 * R + 1, x0:x0 + 2 * R + 1]
            reg[:] = _clipu8(reg.astype(np.float32) + (self.spr * a * 150 * self.amp)[..., None] * np.array([1, .93, .78], np.float32))


# ------------------------------------------------------------------------------- LANTERNAS
class Lamps:
    def __init__(self, c: Ctx):
        self.c = c
        self.amp = float(c.S.get("lamp_glow", 1.0))
        self.items = []
        if self.amp <= 0:
            return
        rng = c.rng(6)
        for lp in c.scene.get("lamps", []):
            cx, cy = c.mapper.pt(lp["x"], lp["y"])
            R = c.mapper.length(lp["r"])
            ext = int(R * 6)
            x0, y0 = int(cx - ext), int(cy - ext)
            yy, xx = np.mgrid[0:2 * ext, 0:2 * ext].astype(np.float32)
            d = np.sqrt((xx - ext) ** 2 + (yy - ext) ** 2)
            halo = np.exp(-(d / (1.8 * R)) ** 1.3) * 0.55 + np.exp(-(d / (0.9 * R)) ** 2) * 0.35
            # vidro da lanterna
            gx0, gy0 = int(cx - R * 1.1), int(cy - R * 1.25)
            gx1, gy1 = int(cx + R * 1.1), int(cy + R * 1.25)
            gx0, gy0 = max(gx0, 0), max(gy0, 0)
            gx1, gy1 = min(gx1, c.W), min(gy1, c.H)
            reg = c.base[gy0:gy1, gx0:gx1].astype(np.float32)
            lum = reg @ LUMA
            gm = np.clip((lum - 150) / 60, 0, 1) * np.clip((reg[..., 0] - reg[..., 2] - 40) / 60, 0, 1)
            gy, gx = np.nonzero(gm > 0.03)
            self.items.append(dict(
                x0=x0, y0=y0, ext=ext, halo=halo.astype(np.float32),
                gff=((gy0 + gy) * c.W + gx0 + gx).astype(np.int64), gw=gm[gy, gx].astype(np.float32),
                cy=[cycles(c.L, p) for p in (1.7, 0.95, 0.55)], ph=rng.random(3)))

    def apply(self, arr, t):
        c = self.c
        flat = arr.reshape(-1, 3)
        for it in self.items:
            f = (0.62 * math.sin(TAU * (it["cy"][0] * t / c.L + it["ph"][0])) +
                 0.28 * math.sin(TAU * (it["cy"][1] * t / c.L + it["ph"][1])) +
                 0.10 * math.sin(TAU * (it["cy"][2] * t / c.L + it["ph"][2])))  # ≈ [-1,1]
            a = 1.0 + 0.16 * f * self.amp
            x0, y0, ext = it["x0"], it["y0"], it["ext"]
            sx0, sy0 = max(0, -x0), max(0, -y0)
            dx0, dy0 = max(0, x0), max(0, y0)
            dx1, dy1 = min(c.W, x0 + 2 * ext), min(c.H, y0 + 2 * ext)
            lay = it["halo"][sy0:sy0 + dy1 - dy0, sx0:sx0 + dx1 - dx0]
            reg = arr[dy0:dy1, dx0:dx1]
            reg[:] = _clipu8(reg.astype(np.float32) + (lay * (0.30 + 0.20 * f * self.amp))[..., None] * (np.array([255, 178, 70], np.float32) * 0.62 * self.amp))
            if len(it["gff"]):
                v = flat[it["gff"]].astype(np.float32)
                flat[it["gff"]] = _clipu8(v * (1.0 + (a - 1.0) * 1.1 * it["gw"])[:, None])


# ------------------------------------------------------------------------------- FUMAÇA
class Smoke:
    """Baforadas de fumaça: cada fonte emite N baforadas igualmente espaçadas em L (loop perfeito)."""

    def __init__(self, c: Ctx):
        self.c = c
        self.amp = float(c.S.get("smoke", 1.0))
        self.src = []
        if self.amp <= 0:
            return
        rng = c.rng(7)
        u = c.u
        self.life = min(c.L, 10.0)
        self.sprites = []
        for i in range(6):
            n = fbm(128, rng, 4, first=3)
            yy, xx = np.mgrid[-64:64, -64:64].astype(np.float32) / 64.0
            d = np.sqrt(xx * xx + yy * yy)
            core = smoothstep(1 - d) ** 1.3
            a = core * (0.55 + 0.9 * n)
            a = np.clip(a / a.max(), 0, 1)
            self.sprites.append(Image.fromarray((a * 255).astype(np.uint8), "L"))
        for ch in c.scene.get("chimneys", []):
            x, y = c.mapper.pt(ch["x"], ch["y"])
            npf = max(4, int(round(c.L / 0.5)))
            self.src.append(dict(x=x, y=y, n=npf, ph=rng.random(), wob=rng.uniform(0.7, 1.3), cyc=cycles(c.L, rng.uniform(7, 11)),
                                 spr=rng.integers(0, 6, npf), jit=rng.normal(0, 3 * u, npf), wp=rng.random()))

    def draw(self, img: Image.Image, t: float):
        if not self.src:
            return
        c, u = self.c, self.c.u
        paste = img.paste
        for s in self.src:
            P = c.L / s["n"]
            for j in range(s["n"]):
                age = (t - j * P) % c.L
                if age >= self.life:
                    continue
                q = age / self.life
                alpha = 0.20 * self.amp * smoothstep(q / 0.06) * (1 - q) ** 1.1
                if alpha < 0.012:
                    continue
                rad = (20 + 92 * q ** 0.75) * u
                x = (s["x"] + s["jit"][j] + (14 * age + 55 * q * q) * u * 0.9
                     + 26 * u * s["wob"] * math.sin(TAU * (s["cyc"] * age / c.L + s["wp"])) * min(1, q * 2)
                     + 70 * u * q * math.sin(TAU * (t / c.L + s["ph"])))
                y = s["y"] - (36 * age + 14 * age * q) * u - 4 * u
                size = max(4, int(2 * rad))
                m = self.sprites[s["spr"][j]].resize((size, size), Image.BILINEAR)
                m = m.point([int(i * alpha) for i in range(256)])
                warm = 0.35 * max(0.0, 1 - q * 3.0)
                col = (int(176 + 56 * warm), int(176 + 30 * warm), int(190 - 20 * warm))
                px, py = int(x - size / 2), int(y - size / 2)
                paste(col, (px, py, px + size, py + size), m)


# ------------------------------------------------------------------------------- MOVIMENTO SUTIL
class Sway:
    """Pequenos deslocamentos (cisalhamento/rotação) de pessoas, cachorro e enfeites, com bordas suaves.
    Amplitudes < 0,2 % da altura ⇒ vida sem deformar a pintura."""

    def __init__(self, c: Ctx, base_img: Image.Image):
        self.c = c
        self.reg = []
        self.a_people = float(c.S.get("people_motion", 1.0))
        self.a_decor = float(c.S.get("decor_sway", 1.0))
        rng = c.rng(8)
        u = c.u
        for s in c.scene.get("sway", []):
            kind = s["kind"]
            amp = self.a_people if kind in ("person", "tail", "head", "walker", "arm") else self.a_decor
            if amp <= 0:
                continue
            pad = max(6, int(c.mapper.length(s["pad_ref"]) if "pad_ref" in s else 10 * u))
            x0, y0, x1, y1 = c.box(s["box"], pad)
            if x1 - x0 < 8 or y1 - y0 < 8:
                continue
            w, h = x1 - x0, y1 - y0
            mg = max(8, int(16 * u))
            big = np.pad(c.base[max(0, y0 - mg):y1 + mg, max(0, x0 - mg):x1 + mg],
                         ((max(0, mg - y0), max(0, y1 + mg - c.H)), (max(0, mg - x0), max(0, x1 + mg - c.W)), (0, 0)), mode="edge")
            crop = Image.fromarray(big)       # recorte + margem replicada: rotações/cisalhamentos nunca puxam preto
            feather = pad * 0.95
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            m = (smoothstep(np.minimum(xx, w - 1 - xx) / feather) * smoothstep(np.minimum(yy, h - 1 - yy) / feather))
            mask = Image.fromarray((m * 255).astype(np.uint8), "L")
            if kind == "float":
                per = c.L
            elif kind in ("flag", "arm"):
                per = c.rng(50 + len(self.reg)).uniform(*((2.0, 3.0) if kind == "flag" else (5.0, 7.0)))
            elif kind == "walker":
                per = c.rng(40 + len(self.reg)).uniform(1.15, 1.45)          # passo lento (~1,3 s por ciclo de 2 passos)
            else:
              per = {"person": rng.uniform(3.6, 6.2), "bow": rng.uniform(3.0, 5.0), "wreath": rng.uniform(4.0, 6.5),
                   "tail": rng.uniform(0.9, 1.3), "head": rng.uniform(4.0, 6.0)}[kind]
            piv = None
            if "pivot" in s:
                px, py = c.mapper.pt(*s["pivot"])
                piv = (px - x0, py - y0)
            ph_ = rng.random()               # mantém a sequência aleatória original (fases dos demais intactas)
            if kind == "tail":
                continue                      # o rabo usa DogTail (sprite com transparência)
            fl = (c.mapper.length(s.get("ax", 0)), c.mapper.length(s.get("ay", 0))) if kind == "float" else None
            self.reg.append(dict(kind=kind, fl=fl, mg=mg, box=(x0, y0, x1, y1), crop=crop, mask=mask, w=w, h=h, amp=amp, piv=piv,
                                 cyc=cycles(c.L, per), ph=ph_, scale=s.get("scale", 1.0)))

    def _walk(self, img, r, t):
        """Caminhada sutil e cíclica: balanço do tronco (pivô nos pés), quicar a cada passo e vai-e-vem alternado
        dos pés (lado esq./dir. em oposição). Malha suave sobre o recorte com borda replicada → sem preto/recortes."""
        c = self.c
        w, h, mg = r["w"], r["h"], r["mg"]
        phi = TAU * (r["cyc"] * t / c.L + r["ph"])
        amp = r["amp"] * r["scale"] * c.S.get("walk_motion", 1.0)
        A, Bb, D = 0.016 * h * amp, 0.012 * h * amp, 0.030 * h * amp
        Wp, Hp = w + 2 * mg, h + 2 * mg
        cols, rows = 6, 12
        xs = np.round(np.linspace(0, Wp, cols + 1)).astype(int)
        ys = np.round(np.linspace(0, Hp, rows + 1)).astype(int)

        def disp(X, Y):
            x, y = X - mg, Y - mg
            f = min(max(y / h, 0.0), 1.0)
            u = min(max(x / w, 0.0), 1.0)
            g = max(0.0, (f - 0.5) / 0.5); g = g * g * (3 - 2 * g)                      # só da cintura para baixo
            s_ = math.tanh((u - 0.5) * 3.2)
            dx = A * (1 - f) * math.sin(phi) + 0.35 * D * g * s_ * math.cos(phi)       # tronco balança; pés avançam/recuam
            dy = -Bb * (0.5 - 0.5 * math.cos(2 * phi)) + D * g * s_ * math.sin(phi) * 0.9  # quica a cada passo; pé alterna
            return dx, dy

        mesh = []
        for j in range(rows):
            for i in range(cols):
                q = []
                for X, Y in ((xs[i], ys[j]), (xs[i], ys[j + 1]), (xs[i + 1], ys[j + 1]), (xs[i + 1], ys[j])):
                    dx, dy = disp(X, Y); q += [X - dx, Y - dy]
                mesh.append(((int(xs[i]), int(ys[j]), int(xs[i + 1]), int(ys[j + 1])), q))
        warped = r["crop"].transform((Wp, Hp), Image.MESH, mesh, resample=Image.BICUBIC).crop((mg, mg, mg + w, mg + h))
        img.paste(warped, r["box"][:2], r["mask"])

    def apply(self, img: Image.Image, t: float):
        c = self.c
        for r in self.reg:
            sn = math.sin(TAU * (r["cyc"] * t / c.L + r["ph"]))
            sn2 = math.sin(TAU * (2 * r["cyc"] * t / c.L + r["ph"] * 3.1))
            w, h, k = r["w"], r["h"], r["kind"]
            if k == "walker":
                self._walk(img, r, t)
                continue
            if k == "person":
                dx = 0.0052 * h * r["amp"] * r["scale"] * (0.85 * sn + 0.15 * sn2)   # px no topo
                eps = 0.0012 * r["amp"] * r["scale"] * sn2
                e = 1.0 / (1.0 + eps)
                coef = (1, dx / h, -dx, 0, e, h * (1 - e))                  # pivô na base
            elif k == "float":
                ph_ = TAU * (r["cyc"] * t / c.L + r["ph"])
                ax, ay = r["fl"]
                dx = ax * math.cos(ph_) ; dy = ay * math.sin(ph_) + 0.45 * ay * math.sin(TAU * (3 * r["cyc"] * t / c.L + 2 * r["ph"]))
                coef = (1, 0, -dx, 0, 1, -dy)
            elif k == "arm":
                th = math.radians(2.6 * r["amp"] * (0.85 * sn + 0.15 * sn2)); cs, sn_ = math.cos(th), math.sin(th)
                px, py = r["piv"]
                coef = (cs, sn_, px - cs * px - sn_ * py, -sn_, cs, py + sn_ * px - cs * py)
            elif k == "flag":
                dy = 0.035 * w * r["amp"] * (0.7 * sn + 0.3 * sn2)         # a ponta livre ondula, o mastro fica
                coef = (1, 0, 0, dy / w, 1, 0)
            elif k == "wreath":
                dx = 0.0045 * h * r["amp"] * sn
                coef = (1, dx / h * -1, 0, 0, 1, 0)                       # pivô no topo
            elif k in ("bow", "tail", "head"):
                deg = {"bow": 1.9, "tail": 11.0, "head": 2.2}[k] * r["amp"] * (sn if k != "tail" else (0.8 * sn + 0.2 * sn2))
                th = math.radians(deg)
                cs, sn_ = math.cos(th), math.sin(th)
                px, py = r["piv"] if r["piv"] else (w / 2, h * 0.22)
                coef = (cs, sn_, px - cs * px - sn_ * py, -sn_, cs, py + sn_ * px - cs * py)
            else:
                continue
            m = r["mg"]
            a, b, cc, d, e, f = coef          # coeficientes do recorte → recorte com margem
            coef = (a, b, cc - a * m - b * m + m, d, e, f - d * m - e * m + m)
            warped = r["crop"].transform((w + 2 * m, h + 2 * m), Image.AFFINE, coef, resample=Image.BICUBIC).crop((m, m, m + w, m + h))
            img.paste(warped, r["box"][:2], r["mask"])


# ------------------------------------------------------------------------------- RABO DO CACHORRO
class DogTail:
    """Segmenta o rabo por cor, reconstrói a neve que fica atrás dele (textura original) e o balança como sprite RGBA
    com dobra progressiva (a ponta se move mais que a base). Fora do sprite nada é girado → sem fundo preto/recortes."""

    def __init__(self, c: Ctx):
        self.c, self.ok = c, False
        self.amp = float(c.S.get("people_motion", 1.0))
        item = next((s for s in c.scene.get("sway", []) if s["kind"] == "tail"), None)
        if not item or self.amp <= 0:
            return
        u = c.u
        x0, y0, x1, y1 = c.box(item["box"], pad=int(16 * u) + 4)
        px, py = c.mapper.pt(*item["pivot"])
        self.box, self.piv = (x0, y0, x1, y1), (px - x0, py - y0)
        reg = c.base[y0:y1, x0:x1].astype(np.float32)
        h, w = reg.shape[:2]
        sat = (reg.max(2) - reg.min(2)) / np.maximum(reg.max(2), 1)
        lum = reg @ LUMA
        R_, G_, B_ = reg[..., 0], reg[..., 1], reg[..., 2]
        orange = np.clip((sat - 0.42) / 0.12, 0, 1) * (R_ > G_ * 1.12) * (G_ > B_ * 1.15) * (lum > 90)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        win = (xx < self.piv[0] + 4 * u) & (yy < self.piv[1] + 2 * u)
        cand = (orange > 0.5) & win
        seed = cand & (np.hypot(xx - self.piv[0], yy - self.piv[1]) < 12 * u)
        comp = seed.copy()                                   # componente conexa do rabo (dilatação restrita)
        for _ in range(int(120 * u)):
            nb = comp.copy()
            nb[1:] |= comp[:-1]; nb[:-1] |= comp[1:]; nb[:, 1:] |= comp[:, :-1]; nb[:, :-1] |= comp[:, 1:]
            nb &= cand
            if nb.sum() == comp.sum():
                break
            comp = nb
        cm = Image.fromarray((comp * 255).astype(np.uint8))
        cm = cm.filter(ImageFilter.MaxFilter(int(4 * u) | 1)).filter(ImageFilter.MinFilter(int(4 * u) | 1))   # fecha buracos/sombras internas
        core = cm.filter(ImageFilter.MaxFilter(3))
        dog = np.asarray(core.filter(ImageFilter.GaussianBlur(0.8 * u)), np.float32) / 255
        dog = np.clip(dog * 1.25, 0, 1) * (orange * 0 + 1)
        alpha = dog * smoothstep((self.piv[1] + 2 * u - yy) / (4 * u + 1)) * smoothstep((self.piv[0] + 4 * u - xx) / (3 * u + 1))
        self.alpha = alpha
        # --- fundo limpo: neve reconstruída (preenchimento por convolução normalizada + granulação da própria neve)
        blob = np.asarray(Image.fromarray((comp * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(9 * u) | 1))
                          .filter(ImageFilter.MinFilter(int(5 * u) | 1)), np.float32) / 255      # fecha o entalhe escuro do rabo
        alpha_h = np.maximum(alpha, blob * (yy < self.piv[1] + 4 * u))
        hole = np.asarray(Image.fromarray((np.clip(alpha_h * 3, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(2.2 * u) | 1)), np.float32) / 255
        hole_s = np.clip(gblur(hole, 0.9 * u + 0.3) * 1.1, 0, 1)
        known = 1 - np.clip(np.asarray(Image.fromarray((hole * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(int(9 * u) | 1)), np.float32) / 255 + (1 - smoothstep((self.piv[1] - yy) / (2 * u + 1))), 0, 1)
        sig = 6 * u
        low = gblur(reg * known[..., None], sig) / np.maximum(gblur(known, sig), 1e-3)[..., None]
        k = known > 0.99
        hp = (reg - gblur(reg, 2.2 * u))[k]
        rng = c.rng(9)
        noise = gblur(rng.normal(size=(h, w)).astype(np.float32), 0.9 * u + 0.2)
        noise *= (hp.std(0).mean() if hp.size else 2.0) / max(noise.std(), 1e-6)
        fill = low + noise[..., None] * 0.4
        clean = reg * (1 - hole_s[..., None]) + fill * hole_s[..., None]
        self.clean = Image.fromarray(np.clip(clean, 0, 255).astype(np.uint8))
        sp = np.dstack([reg, alpha * 255]).clip(0, 255).astype(np.uint8)
        self.sprite = Image.fromarray(sp, "RGBA")
        ys, xs = np.nonzero(alpha > 0.3)
        self.R = float(np.hypot(xs - self.piv[0], ys - self.piv[1]).max()) if len(xs) else 1.0
        ng = 9
        self.gx = np.linspace(0, w, ng + 1)
        self.gy = np.linspace(0, h, ng + 1)
        self.cyc = cycles(c.L, 1.5)
        self.ph = c.rng(10).random(3)
        self.ok = len(xs) > 20

    def _src(self, x, y, th0):
        dx, dy = x - self.piv[0], y - self.piv[1]
        r = math.hypot(dx, dy)
        g = min(1.0, r / self.R) ** 1.15
        th = th0 * g
        cs, sn = math.cos(th), math.sin(th)
        return self.piv[0] + cs * dx + sn * dy, self.piv[1] - sn * dx + cs * dy

    def apply(self, img: Image.Image, t: float):
        if not self.ok:
            return
        L = self.c.L
        wag = 0.8 * math.sin(TAU * (self.cyc * t / L + self.ph[0])) + 0.2 * math.sin(TAU * (2 * self.cyc * t / L + self.ph[1]))
        env = 0.8 + 0.2 * math.sin(TAU * (t / L + self.ph[2]))
        th0 = math.radians(11.0) * self.amp * wag * env
        mesh = []
        for j in range(len(self.gy) - 1):
            for i in range(len(self.gx) - 1):
                xa, xb, ya, yb = self.gx[i], self.gx[i + 1], self.gy[j], self.gy[j + 1]
                q = (*self._src(xa, ya, th0), *self._src(xa, yb, th0), *self._src(xb, yb, th0), *self._src(xb, ya, th0))
                mesh.append(((int(round(xa)), int(round(ya)), int(round(xb)), int(round(yb))), q))
        w, h = self.sprite.size
        warped = self.sprite.transform((w, h), Image.MESH, mesh, resample=Image.BICUBIC)
        out = Image.alpha_composite(self.clean.convert("RGBA"), warped).convert("RGB")
        img.paste(out, self.box[:2])


# ------------------------------------------------------------------------------- LONDON EYE (luzes em ciranda)
class EyeChase:
    """Pulsos de luz percorrem o aro rosa da roda-gigante (sensação de rotação sem mover pixels da pintura).
    Um passo de lâmpada por loop → o frame final é idêntico ao inicial."""

    def __init__(self, c: Ctx):
        self.c, self.ok = c, False
        e = c.scene.get("eye")
        self.amp = float(c.S.get("tree_lights", 1.0))
        if not e or self.amp <= 0:
            return
        cx, cy = c.mapper.pt(e["cx"], e["cy"]); R = c.mapper.length(e["r"])
        x0, y0 = int(max(0, cx - R * 1.15)), int(max(0, cy - R * 1.15)); x1, y1 = int(min(c.W, cx + R * 1.15)), int(min(c.H, cy + R * 1.15))
        reg = c.base[y0:y1, x0:x1].astype(np.float32)
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        rad = np.hypot(xx - cx, yy - cy)
        ring = ((rad > R * 0.80) & (rad < R * 1.09))
        pink = np.clip((reg[..., 0] - reg[..., 1] - 45) / 45, 0, 1) * np.clip((reg[..., 0] - 120) / 60, 0, 1)
        w = pink * ring
        self.idx = np.nonzero(w > 0.05)
        self.w = w[self.idx][:, None]
        self.phi = np.arctan2(yy - cy, xx - cx)[self.idx]
        self.n = int(e.get("n", 40)); self.box = (x0, y0, x1, y1)
        self.ok = len(self.w) > 50

    def apply(self, arr, t):
        if not self.ok:
            return
        L = self.c.L
        x0, y0, x1, y1 = self.box
        reg = arr[y0:y1, x0:x1]
        wave = 0.5 + 0.5 * np.cos(self.n * self.phi - TAU * t / L)
        v = reg[self.idx].astype(np.float32)
        gain = 1.0 + 0.34 * self.amp * (wave[:, None] - 0.4) * self.w
        add = 46.0 * self.amp * (wave[:, None] ** 2) * self.w * np.array([1.0, 0.72, 0.8], np.float32)
        reg[self.idx] = _clipu8(v * gain + add)


# ------------------------------------------------------------------------------- FARÓIS (halo que respira)
class Glows:
    def __init__(self, c: Ctx):
        self.c, self.items = c, []
        self.amp = float(c.S.get("lamp_flicker", 1.0))
        rng = c.rng(21)
        for g in c.scene.get("glows", []):
            x, y = c.mapper.pt(g["x"], g["y"]); r = int(c.mapper.length(g["r"]) * 1.7)
            yy, xx = np.mgrid[-r:r + 1, -int(r):int(r) + 1].astype(np.float32)
            d = np.hypot(xx, yy / 1.25) / r
            spr = np.exp(-(d / 0.42) ** 2) * np.clip(1 - d, 0, 1)
            self.items.append((int(x), int(y), r, spr, cycles(c.L, rng.uniform(6, 9)), rng.random(), np.array(g.get("color", [1.0, .92, .74]), np.float32)))

    def apply(self, arr, t):
        for x, y, r, spr, cy, ph, col in self.items:
            if x - r < 0 or y - r < 0 or x + r + 1 > self.c.W or y + r + 1 > self.c.H:
                continue
            a = 0.85 + 0.15 * math.sin(TAU * (cy * t / self.c.L + ph))
            reg = arr[y - r:y + r + 1, x - r:x + r + 1]
            reg[:] = _clipu8(reg.astype(np.float32) + (spr * a * 52 * self.amp)[..., None] * col)


# ------------------------------------------------------------------------------- RIO (ondulações + reflexos)
class Water:
    """Ondulação horizontal por linha (como brisa na água): deslocamentos sub-pixel periódicos, mais fortes perto da margem."""

    def __init__(self, c: Ctx):
        self.c, self.ok = c, False
        wd = c.scene.get("water")
        self.amp = float(c.S.get("water", 1.0))
        if not wd or self.amp <= 0:
            return
        x0, y0, x1, y1 = c.box(wd["box"])
        h, w = y1 - y0, x1 - x0
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        f = max(4.0, 7 * c.u * 2.3)
        wgt = smoothstep(np.minimum(yy, h - 1 - yy) / f) * smoothstep(np.minimum(xx, w - 1 - xx) / f)
        for e in wd.get("exclude", []):
            ex0, ey0, ex1, ey1 = c.mapper.box(e)
            m = np.ones((h, w), np.float32)
            m[max(0, int(ey0) - y0):max(0, int(ey1) - y0), max(0, int(ex0) - x0):max(0, int(ex1) - x0)] = 0
            wgt = wgt * gblur(m, 6 * c.u * 2.3)
        self.box, self.w, self.h, self.wgt = (x0, y0, x1, y1), w, h, wgt.astype(np.float32)
        self.yy, self.xx = yy, xx
        self.lam = c.mapper.length(13.0)
        self.ok = True

    def apply(self, arr, t):
        if not self.ok:
            return
        c = self.c
        x0, y0, x1, y1 = self.box
        reg = arr[y0:y1, x0:x1]
        ramp = 0.45 + 0.55 * self.yy / self.h
        A = c.mapper.length(1.5) * self.amp * ramp
        ph = TAU * (4 * t / c.L)
        dx = A * (np.sin(TAU * self.yy / self.lam - ph + 0.7 * np.sin(TAU * self.xx / (self.lam * 14) + ph / 4)) +
                  0.5 * np.sin(TAU * self.yy / (self.lam * 0.43) + 2 * ph + self.xx / (self.lam * 6))) * self.wgt
        xs = np.clip(self.xx + dx, 0, self.w - 1.001)
        xi = np.floor(xs).astype(np.int32)
        fr = (xs - xi)[..., None]
        rows = np.arange(self.h)[:, None]
        out = reg[rows, xi] * (1 - fr) + reg[rows, xi + 1] * fr
        reg[:] = np.clip(out, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------------------- RASTRO DOURADO DO TRENÓ
class SleighTrail:
    """Partículas douradas percorrem o rastro e somem suavemente (alpha = sin²(πu) → nasce e morre invisível: loop perfeito)."""

    def __init__(self, c: Ctx):
        self.c, self.ok = c, False
        sl = c.scene.get("sleigh")
        self.amp = float(c.S.get("sparkle", 1.0))
        if not sl or self.amp <= 0:
            return
        P = np.array([c.mapper.pt(*p) for p in sl["trail"]], np.float64)
        seg = np.hypot(*np.diff(P, axis=0).T); cum = np.r_[0, np.cumsum(seg)]
        self.P, self.cum, self.tot = P, cum, cum[-1]
        rng = c.rng(31)
        n = 70
        self.u0 = rng.random(n); self.ph = rng.random(n); self.sz = rng.uniform(0.7, 1.5, n)
        self.wob = rng.uniform(-1, 1, n); self.tw = rng.integers(2, 6, n)
        R = max(4, int(c.mapper.length(4.5)))
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)
        d = np.hypot(xx, yy) / R
        self.spr = (np.exp(-(d / 0.38) ** 2) * np.clip(1 - d, 0, 1)).astype(np.float32); self.R = R
        self.ok = True

    def apply(self, arr, t):
        if not self.ok:
            return
        c, R = self.c, self.R
        col = np.array([1.0, 0.82, 0.45], np.float32)
        for i in range(len(self.u0)):
            u = (self.u0[i] + t / c.L) % 1.0
            s = u * self.tot
            k = min(np.searchsorted(self.cum, s, side="right") - 1, len(self.P) - 2)
            f = (s - self.cum[k]) / max(self.cum[k + 1] - self.cum[k], 1e-6)
            p = self.P[k] * (1 - f) + self.P[k + 1] * f
            tg = self.P[k + 1] - self.P[k]; nrm = np.array([-tg[1], tg[0]]) / (np.hypot(*tg) + 1e-6)
            p = p + nrm * self.wob[i] * c.mapper.length(5.0) * math.sin(TAU * (2 * u + self.ph[i]))
            a = math.sin(math.pi * u) ** 2 * (0.65 + 0.35 * math.sin(TAU * (self.tw[i] * t / c.L + self.ph[i])))
            x, y = int(p[0]), int(p[1])
            if x - R < 0 or y - R < 0 or x + R + 1 > c.W or y + R + 1 > c.H:
                continue
            reg = arr[y - R:y + R + 1, x - R:x + R + 1]
            reg[:] = _clipu8(reg.astype(np.float32) + (self.spr * (a * 170 * self.amp * self.sz[i]))[..., None] * col)


# ------------------------------------------------------------------------------- ESTRELAS DO CÉU
class SkyStars:
    def __init__(self, c: Ctx):
        self.c, self.items = c, []
        self.amp = float(c.S.get("sparkle", 1.0))
        rng = c.rng(32)
        R = max(3, int(c.mapper.length(3.2)))
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)
        d = np.hypot(xx, yy) / R
        self.spr = (np.exp(-(d / 0.34) ** 2) * np.clip(1 - d, 0, 1)).astype(np.float32); self.R = R
        for s in c.scene.get("sky_stars", []):
            x, y = c.mapper.pt(s["x"], s["y"])
            self.items.append((int(x), int(y), int(rng.integers(2, 5)), rng.random(), rng.uniform(0.5, 1.0)))

    def apply(self, arr, t):
        c, R = self.c, self.R
        for x, y, cy, ph, sz in self.items:
            if x - R < 0 or y - R < 0 or x + R + 1 > c.W or y + R + 1 > c.H:
                continue
            a = math.sin(math.pi * ((cy * t / c.L + ph) % 1.0)) ** 2
            reg = arr[y - R:y + R + 1, x - R:x + R + 1]
            reg[:] = _clipu8(reg.astype(np.float32) + (self.spr * a * 105 * self.amp * sz)[..., None] * np.array([0.8, 0.88, 1.0], np.float32))

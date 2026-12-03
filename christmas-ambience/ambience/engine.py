"""Motor de frames: compõe todos os efeitos sobre a imagem de fundo (câmera 100 % estática)."""
from __future__ import annotations

import copy
import numpy as np
from PIL import Image

from .scene import Scene, load_scene, prepare_base
from .effects import Ctx, Snow, TreeLights, Windows, Star, Glints, Lamps, Smoke, Sway, DogTail, EyeChase, Glows, Water, SleighTrail, SkyStars

DEFAULTS = {
    # neve
    "snow_intensity": 1.0, "snow_speed": 1.0, "snow_size": 1.0, "snow_wind": 1.0, "snow_opacity": 1.0,
    # luzes
    "tree_lights": 1.0, "window_flicker": 1.0, "star_glow": 1.0, "lamp_glow": 1.0, "glints": 1.0,
    # efeitos
    "smoke": 1.0, "decor_sway": 1.0, "people_motion": 1.0,
    # imagem
    "clean_sky_snow": True, "sharpen": 0.3,
}


def merge_settings(s: dict | None) -> dict:
    out = dict(DEFAULTS)
    if s:
        for k, v in s.items():
            if k in DEFAULTS:
                out[k] = v
    return out


class Engine:
    def __init__(self, scene, settings=None, width=3840, height=2160, fps=30, loop_seconds=20.0, seed=7):
        self.scene: Scene = scene if isinstance(scene, Scene) else load_scene(scene)
        self.S = merge_settings(settings)
        self.W, self.H, self.fps, self.L = int(width), int(height), int(fps), float(loop_seconds)
        base, mapper = prepare_base(self.scene, self.W, self.H, bool(self.S["clean_sky_snow"]), float(self.S["sharpen"]))
        self.base = base
        self.base_img = Image.fromarray(base)
        c = Ctx(self.W, self.H, self.L, self.fps, base, mapper, self.scene.data, self.S, seed)
        self.c = c
        self.sway = Sway(c, self.base_img)
        self.tail = DogTail(c)
        self.lights = TreeLights(c)
        excl = [b["box"] for b in self.lights.items] if self.lights.items else []
        star = Star(c)
        if star.ok:
            excl.append((star.x0, star.y0, star.x1, star.y1))
        excl = [(max(0, a), max(0, b), min(self.W, cc), min(self.H, d)) for a, b, cc, d in excl]
        # lanternas também ficam fora do efeito de janelas
        for lp in self.scene.data.get("lamps", []):
            x, y = mapper.pt(lp["x"], lp["y"]); r = mapper.length(lp["r"]) * 1.6
            excl.append((max(0, int(x - r)), max(0, int(y - r * 1.3)), min(self.W, int(x + r)), min(self.H, int(y + r * 1.3))))
        for b in self.scene.data.get("window_exclude", []):
            x0, y0, x1, y1 = mapper.box(b); excl.append((max(0, int(x0)), max(0, int(y0)), min(self.W, int(x1)), min(self.H, int(y1))))
        self.eye, self.glows = EyeChase(c), Glows(c)
        self.water, self.trail, self.skystars = Water(c), SleighTrail(c), SkyStars(c)
        self.windows = Windows(c, excl)
        self.star = star
        self.glints = Glints(c)
        self.lamps = Lamps(c)
        self.smoke = Smoke(c)
        self.snow = Snow(c)

    @property
    def n_frames(self) -> int:
        return int(round(self.L * self.fps))

    def frame_image(self, t: float) -> Image.Image:
        img = self.base_img.copy()
        self.sway.apply(img, t)
        self.tail.apply(img, t)
        arr = np.array(img)
        self.water.apply(arr, t)
        self.windows.apply(arr, t)
        self.lights.apply(arr, t)
        self.lamps.apply(arr, t)
        self.eye.apply(arr, t)
        self.glows.apply(arr, t)
        self.trail.apply(arr, t)
        self.skystars.apply(arr, t)
        self.star.apply(arr, t)
        self.glints.apply(arr, t)
        img = Image.fromarray(arr)
        self.smoke.draw(img, t)
        self.snow.draw(img, t)
        return img

    def frame_bytes(self, i: int) -> bytes:
        return self.frame_image(i / self.fps).tobytes()

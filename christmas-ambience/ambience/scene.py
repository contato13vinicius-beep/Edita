"""Cena = imagem de fundo + marcações (estrela, lanternas, chaminés, regiões de movimento)."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .util import gblur, LUMA

SCENES_DIR = Path(__file__).resolve().parent.parent / "scenes"


@dataclass
class Scene:
    dir: Path
    data: dict
    name: str = ""

    @property
    def image_path(self) -> Path:
        return self.dir / self.data.get("image", "background.png")

    def save(self):
        (self.dir / "scene.json").write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


EMPTY = {
    "name": "Nova cena", "image": "background.png", "ref_size": None,
    "star": None, "lamps": [], "chimneys": [], "light_regions": [], "sway": [], "glints": [],
}


def load_scene(name_or_path) -> Scene:
    p = Path(name_or_path)
    if not p.exists():
        p = SCENES_DIR / str(name_or_path)
    data = dict(EMPTY)
    f = p / "scene.json"
    if f.exists():
        data.update(json.loads(f.read_text(encoding="utf-8")))
    sc = Scene(p, data, data.get("name", p.name))
    if not data.get("ref_size"):
        with Image.open(sc.image_path) as im:
            data["ref_size"] = list(im.size)
    return sc


def list_scenes():
    out = []
    if SCENES_DIR.exists():
        for d in sorted(SCENES_DIR.iterdir()):
            if (d / "scene.json").exists():
                s = load_scene(d)
                out.append({"id": d.name, "name": s.name})
    return out


def create_scene_from_image(raw: bytes, name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name.rsplit(".", 1)[0])[:40] or "cena"
    d = SCENES_DIR / safe
    i = 2
    while d.exists():
        d = SCENES_DIR / f"{safe}_{i}"
        i += 1
    d.mkdir(parents=True)
    tmp = d / "upload.bin"
    tmp.write_bytes(raw)
    with Image.open(tmp) as im:
        im = im.convert("RGB")
        im.save(d / "background.png")
        size = list(im.size)
    tmp.unlink()
    data = dict(EMPTY)
    data.update({"name": safe, "ref_size": size})
    Scene(d, data, safe).save()
    return d.name


# --------------------------------------------------------------------------- base image
def crop_box_for_aspect(w: int, h: int, aspect: float):
    """Recorte central para a proporção alvo (cover)."""
    if w / h > aspect:
        nw = round(h * aspect)
        x0 = (w - nw) // 2
        return (x0, 0, x0 + nw, h)
    nh = round(w / aspect)
    y0 = (h - nh) // 2
    return (0, y0, w, y0 + nh)


def remove_painted_flakes(img: Image.Image) -> Image.Image:
    """Remove flocos de neve pintados no céu escuro (a neve passa a ser 100% animada)."""
    a = np.asarray(img, np.float32)
    med_img = img.filter(ImageFilter.MedianFilter(21))
    med = np.asarray(med_img, np.float32)
    lum = a @ LUMA
    lmed = med @ LUMA
    big = gblur(lmed, 14)
    sky = (big < 95) & (med[..., 1] >= med[..., 0] - 2) & (lmed < 105)
    sky_d = np.asarray(Image.fromarray((sky * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5)), np.uint8) > 0
    flake = (lum - lmed > 20) & sky_d
    flake = np.asarray(Image.fromarray((flake * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7)), np.uint8) > 0
    flake &= sky_d
    out = a.copy()
    soft = gblur(flake.astype(np.float32), 1.2)[..., None]
    out = out * (1 - soft) + med * soft
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


@dataclass
class Mapper:
    """Converte coordenadas da imagem original (px) para pixels do frame final."""
    ox: float
    oy: float
    s: float

    def pt(self, x, y):
        return ((x - self.ox) * self.s, (y - self.oy) * self.s)

    def box(self, b):
        x0, y0 = self.pt(b[0], b[1])
        x1, y1 = self.pt(b[2], b[3])
        return (x0, y0, x1, y1)

    def length(self, v):
        return v * self.s


def prepare_base(scene: Scene, W: int, H: int, clean_sky: bool = True, sharpen: float = 0.3,
                 cache_dir: Path | None = None):
    """Devolve (frame uint8 HxWx3, Mapper). Usa cache em disco."""
    key = hashlib.md5(
        f"{scene.image_path.stat().st_mtime_ns}|{scene.image_path.stat().st_size}|{W}x{H}|{clean_sky}|{sharpen}|v2".encode()
    ).hexdigest()[:12]
    cache_dir = cache_dir or (scene.dir / ".cache")
    cache_dir.mkdir(exist_ok=True)
    cf = cache_dir / f"base_{W}x{H}_{key}.png"
    with Image.open(scene.image_path) as im0:
        im0 = im0.convert("RGB")
        cb = crop_box_for_aspect(im0.width, im0.height, W / H)
        mapper = Mapper(cb[0], cb[1], W / (cb[2] - cb[0]))
        if cf.exists():
            return np.asarray(Image.open(cf).convert("RGB")).copy(), mapper
        img = remove_painted_flakes(im0) if clean_sky else im0
        img = img.crop(cb).resize((W, H), Image.LANCZOS)
        if sharpen > 0:
            img = img.filter(ImageFilter.UnsharpMask(radius=1.6 * W / 3840 + 0.4, percent=int(60 * sharpen), threshold=2))
        img.save(cf)
        return np.asarray(img).copy(), mapper

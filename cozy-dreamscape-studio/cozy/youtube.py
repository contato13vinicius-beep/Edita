"""Ferramentas de publicação 100 % locais: capítulos, textos por modelo, thumbnail. Nada é enviado ao YouTube."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import audio as A


def fmt_ts(sec: float, long=None) -> str:
    s = int(sec)
    h, m, ss = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{ss:02d}" if (h or long) else f"{m}:{ss:02d}"


def fmt_dur(sec: float) -> str:
    h, m = int(sec // 3600), int(sec % 3600 // 60)
    return (f"{h} Hour" + ("s" if h > 1 else "") if h else "") + (f" {m} Min" if m and h else (f"{m} Minutes" if m else ""))


def track_title(path: str) -> str:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=title,artist", "-of", "default=nw=1:nk=0", path], capture_output=True, text=True)
    tags = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
    t = next((v for k, v in tags.items() if k.lower().endswith("title")), None)
    a = next((v for k, v in tags.items() if k.lower().endswith("artist")), None)
    if t:
        return f"{a} - {t}" if a else t
    return re.sub(r"[_]+", " ", re.sub(r"^\d+[\s._-]+", "", Path(path).stem)).strip()


def chapters(music, total_s, xfade_s, shuffle, first_cycle_only=True, limit=100):
    """Mesmo agendamento do mixer (seed fixa) → timestamps exatos de cada música."""
    if not music:
        return []
    tr = [{"path": m["path"], "dur": A.probe_duration(m["path"]), "gain_db": 0, "title": m.get("title") or track_title(m["path"])} for m in music]
    entries = A.build_schedule(tr, total_s, xfade_s, shuffle, 1)
    titles = {t["path"]: t["title"] for t in tr}
    out, seen = [], 0
    for e in entries:
        if first_cycle_only and seen >= len(tr):
            break
        out.append((e.start / A.SR, titles[e.path]))
        seen += 1
        if len(out) >= limit:
            break
    return out


def chapter_text(ch):
    if not ch:
        return ""
    ch = [(0.0 if i == 0 else t, n) for i, (t, n) in enumerate(ch)]
    return "\n".join(f"{fmt_ts(t, long=ch[-1][0] >= 3600)} {n}" for t, n in ch)


def render(tpl: dict, ctx: dict) -> dict:
    f = lambda s: s.format_map({k: v for k, v in ctx.items()}) if s else ""
    class D(dict):
        def __missing__(self, k): return "{" + k + "}"
    f = lambda s: (s or "").format_map(D(ctx))
    return {"title": f(tpl["title"]), "description": f(tpl["description"]), "tags": f(tpl["tags"]), "hashtags": ctx.get("hashtags", "")}


def txt(parts: dict) -> str:
    return (f"TÍTULO\n{parts['title']}\n\nDESCRIÇÃO\n{parts['description']}\n\nTAGS (copie e cole)\n{parts['tags']}\n\n"
            f"HASHTAGS\n{parts.get('hashtags', '')}\n")


def thumbnail(video, t, out, width=1280):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:-2:flags=lanczos", "-q:v", "2", str(out)], check=True)
    return out

"""Armazenamento local em JSON: projetos, playlists, presets, histórico e modelos de texto."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from .engine import DATA

PROJ, PLAY = DATA / "projects", DATA / "playlists"
HISTORY, TEMPLATES, USER_PRESETS = DATA / "history.json", DATA / "templates.json", DATA / "presets.json"

AMB = lambda *items: [{"name": n, "db": d} for n, d in items]
PRESETS = {
    "Christmas": {"ambience": AMB(("lareira", -4), ("sinos_natalinos", -8), ("vento_suave", -10)), "music_db": -2, "xfade": 6,
                  "theme": "Christmas Village", "hashtags": "#christmas #cozy #christmasambience #relaxing #christmasvillage",
                  "tags": "christmas ambience, cozy christmas, christmas village, relaxing christmas music, snow, fireplace"},
    "Winter": {"ambience": AMB(("neve_tempestade", -6), ("vento_suave", -8)), "music_db": -3, "xfade": 8, "theme": "Winter Wonderland",
               "hashtags": "#winter #snow #cozy #relaxing #winterambience", "tags": "winter ambience, snow, cozy winter, relaxing music, blizzard"},
    "Autumn": {"ambience": AMB(("vento_suave", -8), ("natureza_noite", -10)), "music_db": -2, "xfade": 8, "theme": "Autumn Evening",
               "hashtags": "#autumn #fall #cozy #relaxing #autumnambience", "tags": "autumn ambience, fall, cozy autumn, relaxing music, leaves"},
    "Rain": {"ambience": AMB(("chuva", -3), ("vento_suave", -14)), "music_db": -5, "xfade": 8, "theme": "Rainy Night",
             "hashtags": "#rain #rainsounds #cozy #sleep #relaxing", "tags": "rain ambience, rain sounds, cozy rain, sleep music, relaxing"},
    "Fireplace": {"ambience": AMB(("lareira", -2)), "music_db": -4, "xfade": 6, "theme": "Cozy Fireplace",
                  "hashtags": "#fireplace #cozy #relaxing #fire #ambience", "tags": "fireplace, crackling fire, cozy fireplace, relaxing, ambience"},
    "Storm": {"ambience": AMB(("tempestade", -3)), "music_db": -8, "xfade": 8, "theme": "Stormy Night",
              "hashtags": "#storm #thunder #rain #sleep #ambience", "tags": "thunderstorm, rain, storm ambience, sleep sounds"},
    "Old Village": {"ambience": AMB(("vila_antiga", -4), ("vento_suave", -12)), "music_db": -2, "xfade": 6, "theme": "Old Village Evening",
                    "hashtags": "#village #medieval #cozy #ambience #relaxing", "tags": "old village, medieval ambience, cozy village, relaxing"},
    "Forest Night": {"ambience": AMB(("natureza_noite", -3), ("vento_suave", -12)), "music_db": -3, "xfade": 8, "theme": "Forest Night",
                     "hashtags": "#nature #forest #sleep #relaxing #ambience", "tags": "forest ambience, night nature, crickets, sleep, relaxing"},
}
DEFAULT_TEMPLATES = {
    "title": "{theme} 🎄 {duration} of Cozy Ambience | Relaxing Instrumental Music, Snow & Fireplace",
    "description": "Welcome to {channel} ✨\n\n{theme} — {duration} of relaxing ambience for studying, working, reading or sleeping.\n\n"
                   "🎵 Tracklist\n{chapters}\n\n💬 Leave a comment and tell us where you are watching from.\n\n{hashtags}\n",
    "tags": "{tags}", "channel": "Cozy Dreamscape",
}


def _rw(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _w(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def list_dir(d: Path):
    out = []
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        j = _rw(f, {})
        out.append({"id": f.stem, "name": j.get("name", f.stem), "updated": j.get("updated", 0)})
    return sorted(out, key=lambda x: -x["updated"])


def save_item(d: Path, obj: dict, iid=None):
    iid = iid or uuid.uuid4().hex[:10]
    obj = dict(obj, updated=time.time())
    _w(d / f"{iid}.json", obj)
    return iid


def load_item(d: Path, iid):
    return _rw(d / f"{iid}.json", None)


def delete_item(d: Path, iid):
    (d / f"{iid}.json").unlink(missing_ok=True)


def duplicate_project(iid):
    p = load_item(PROJ, iid)
    p["name"] = p.get("name", "Projeto") + " (cópia)"
    return save_item(PROJ, p)


def history():
    return _rw(HISTORY, [])


def add_history(entry):
    h = history()
    h.insert(0, dict(entry, time=time.time()))
    _w(HISTORY, h[:300])


def templates():
    return dict(DEFAULT_TEMPLATES, **_rw(TEMPLATES, {}))


def save_templates(t):
    _w(TEMPLATES, t)


def presets():
    return dict(PRESETS, **_rw(USER_PRESETS, {}))


def save_user_preset(name, preset):
    u = _rw(USER_PRESETS, {})
    u[name] = preset
    _w(USER_PRESETS, u)

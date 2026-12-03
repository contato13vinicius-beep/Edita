#!/usr/bin/env python3
"""CLI do Christmas Ambience Studio.
  cli.py still  --scene praca_natal --t 3 --width 1920 --out frame.png
  cli.py demo   [--config job.json]       → vídeo de demonstração de 20 s em 4K
  cli.py render --duration 1h [--config job.json]
  cli.py ui                               → interface local (http://127.0.0.1:8765)
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ambience.pipeline import DURATIONS, run_job  # noqa: E402


def emit(stage, pct, msg=""):
    print(json.dumps({"stage": stage, "pct": round(pct, 4), "msg": msg}, ensure_ascii=False), flush=True)


def default_audio():
    from ambience.synth import generate_assets, ASSETS
    generate_assets()
    return {"music": [{"path": str(ASSETS / "teste_musicbox_noite_feliz.wav")},
                      {"path": str(ASSETS / "teste_musicbox_jingle_bells.wav")}],
            "music_db": -2, "xfade": 4.0, "normalize": True,
            "ambience": [{"path": str(ASSETS / "ambiente_vento_suave.wav"), "gain_db": 0},
                         {"path": str(ASSETS / "ambiente_lareira.wav"), "gain_db": -2},
                         {"path": str(ASSETS / "ambiente_sinos_trenos.wav"), "gain_db": -4}],
            "fade_in": 2.0, "fade_out": 3.0}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("demo", "render"):
        p = sub.add_parser(n)
        p.add_argument("--scene", default="praca_natal")
        p.add_argument("--config")
        p.add_argument("--duration", default="20s" if n == "demo" else "1h")
        p.add_argument("--name")
        p.add_argument("--width", type=int)
        p.add_argument("--height", type=int)
        p.add_argument("--loop", type=float)
        p.add_argument("--bitrate", type=float)
        p.add_argument("--preset")
        p.add_argument("--no-audio", action="store_true")
    jb = sub.add_parser("job")
    jb.add_argument("--config", required=True)
    st = sub.add_parser("still")
    st.add_argument("--scene", default="praca_natal")
    st.add_argument("--config")
    st.add_argument("--t", type=float, default=3.0)
    st.add_argument("--width", type=int, default=1920)
    st.add_argument("--loop", type=float, default=20.0)
    st.add_argument("--out", default="frame.png")
    ui = sub.add_parser("ui")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()

    if a.cmd == "ui":
        from ambience.server import serve
        serve(a.host, a.port)
        return
    if a.cmd == "job":
        run_job(json.loads(Path(a.config).read_text()), emit)
        return
    cfg = json.loads(Path(a.config).read_text()) if getattr(a, "config", None) else {}
    cfg.setdefault("scene", a.scene)
    if a.cmd == "still":
        from ambience.engine import Engine
        w = a.width
        e = Engine(cfg["scene"], cfg.get("settings"), w, w * 9 // 16, 30, a.loop)
        e.frame_image(a.t).save(a.out)
        print(a.out)
        return
    d = str(a.duration)
    cfg["duration_seconds"] = DURATIONS[d] if d in DURATIONS else float(d)
    v = cfg.setdefault("video", {})
    for k, val in (("width", a.width), ("height", a.height), ("loop_seconds", a.loop), ("bitrate_mbps", a.bitrate), ("preset", a.preset)):
        if val is not None:
            v[k] = val
    if a.name:
        cfg["name"] = a.name
    elif a.cmd == "demo":
        cfg.setdefault("name", f"demo_{cfg['scene']}_{int(cfg['duration_seconds'])}s")
    if a.cmd == "demo":
        v.setdefault("loop_seconds", cfg["duration_seconds"])
    if a.no_audio:
        cfg["audio"] = {}
    elif "audio" not in cfg:
        cfg["audio"] = default_audio()
    run_job(cfg, emit)


if __name__ == "__main__":
    main()

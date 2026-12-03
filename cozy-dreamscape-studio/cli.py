#!/usr/bin/env python3
"""Cozy Dreamscape Studio — linha de comando.
  cli.py ui [--port 8770]                       interface local
  cli.py doctor                                 verifica FFmpeg/FFprobe/GPU
  cli.py analyze VIDEO                          qualidade da emenda do loop
  cli.py export VIDEO --hours 1 --out-dir DIR --name Arquivo.mp4 [--music a.mp3 b.mp3] [--ambience lareira]
"""
import argparse, json, signal, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cozy import engine as E  # noqa: E402
from cozy.synth import ASSETS, generate_assets  # noqa: E402


def make_reporter(t0):
    def report(stage, pct, msg="", **extra):
        el = time.time() - t0
        eta = el * (1 - pct) / pct if pct > 0.02 else None
        print(json.dumps({"stage": stage, "pct": round(pct, 4), "msg": msg, "elapsed": round(el, 1),
                          "eta": round(eta, 1) if eta else None, **extra}, ensure_ascii=False), flush=True)
    return report


def run_job(cfg):
    t0 = time.time()
    rep = make_reporter(t0)
    procs = []
    def stop(*_):
        for p in procs:
            try: p.kill()
            except Exception: pass
        sys.exit(143)
    signal.signal(signal.SIGTERM, stop)
    try:
        res = E.export(cfg, rep, procs)
        print(json.dumps({"stage": "done", "pct": 1.0, "msg": res["output"], "result": res, "elapsed": round(time.time() - t0, 1)}, ensure_ascii=False), flush=True)
    except SystemExit:
        raise
    except Exception as e:
        print(json.dumps({"stage": "error", "pct": 0, "msg": f"{e}"}, ensure_ascii=False), flush=True)
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("ui"); u.add_argument("--port", type=int, default=8770); u.add_argument("--no-browser", action="store_true")
    sub.add_parser("doctor")
    a_ = sub.add_parser("analyze"); a_.add_argument("video")
    j = sub.add_parser("job"); j.add_argument("--config", required=True)
    x = sub.add_parser("export"); x.add_argument("video"); x.add_argument("--hours", type=float); x.add_argument("--seconds", type=float)
    x.add_argument("--out-dir", default="."); x.add_argument("--name", default="Cozy_Dreamscape.mp4"); x.add_argument("--music", nargs="*", default=[])
    x.add_argument("--ambience", nargs="*", default=[]); x.add_argument("--quality", default="fast", choices=["fast", "balanced", "max"])
    x.add_argument("--codec", default="h264", choices=["h264", "h265"]); x.add_argument("--res", default="original"); x.add_argument("--fps", default="original")
    x.add_argument("--xfade", type=float, default=1.5); x.add_argument("--loop-mode", default="auto", choices=["auto", "direct", "crossfade"])
    x.add_argument("--keep-audio", action="store_true")
    a = ap.parse_args()
    if a.cmd == "ui":
        from cozy.server import serve
        serve("127.0.0.1", a.port, not a.no_browser)
    elif a.cmd == "doctor":
        hw = E.detect_hw(True)
        print(json.dumps(hw, indent=1, ensure_ascii=False))
    elif a.cmd == "analyze":
        print(json.dumps({**E.probe(a.video), **E.analyze_loop(a.video)}, indent=1, ensure_ascii=False))
    elif a.cmd == "job":
        run_job(json.loads(Path(a.config).read_text()))
    elif a.cmd == "export":
        generate_assets()
        D = a.seconds or (a.hours or 1) * 3600
        cfg = {"video": {"path": a.video}, "duration_s": D, "out_dir": a.out_dir, "out_name": a.name,
               "loop": {"mode": a.loop_mode, "xfade_s": a.xfade}, "export": {"res": a.res, "fps": a.fps, "codec": a.codec, "quality": a.quality, "hw": "auto"},
               "audio": {"keep_original": a.keep_audio, "music": [{"path": m} for m in a.music],
                         "ambience": [{"path": str(ASSETS / f"{n}.wav"), "gain_db": 0} for n in a.ambience]}}
        run_job(cfg)


if __name__ == "__main__":
    main()

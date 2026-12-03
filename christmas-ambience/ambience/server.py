"""Interface local (stdlib): http://127.0.0.1:8765 — sem dependências externas, sem rede."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .engine import DEFAULTS
from .pipeline import DURATIONS, OUTPUT, ROOT, VIDEO_DEFAULTS, estimate_size_gb
from .scene import SCENES_DIR, create_scene_from_image, list_scenes, load_scene
from .synth import ASSETS, generate_assets

LIB = ROOT / "library"
JOBS_DIR = ROOT / "output" / ".jobs"
UI = ROOT / "ui"
AUDIO_EXT = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"}
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


def safe_name(n: str) -> str:
    n = os.path.basename(n)
    n = re.sub(r"[^\w.\- ]", "_", n, flags=re.UNICODE).strip() or "arquivo"
    return n[:120]


def audio_catalog():
    items = []
    for kind, d in (("music", LIB / "music"), ("ambience", LIB / "ambience")):
        if d.exists():
            for f in sorted(d.iterdir()):
                if f.suffix.lower() in AUDIO_EXT:
                    items.append({"kind": kind, "name": f.name, "path": str(f), "builtin": False})
    for f in sorted(ASSETS.glob("*.wav")):
        kind = "ambience" if f.name.startswith("ambiente_") else "music"
        items.append({"kind": kind, "name": f.name, "path": str(f), "builtin": True})
    return items


def parse_log(job):
    st = {"stage": "queued", "pct": 0.0, "msg": ""}
    try:
        for line in Path(job["log"]).read_text(errors="ignore").splitlines():
            if line.startswith("{"):
                try:
                    st = json.loads(line)
                except Exception:
                    pass
            elif line.strip() and "Traceback" not in line:
                job["last_err"] = line.strip()[-300:]
    except FileNotFoundError:
        pass
    return st


def job_view(j):
    st = parse_log(j)
    proc = j.get("proc")
    rc = proc.poll() if proc else j.get("rc")
    if rc is None:
        status = "running"
    elif j.get("cancelled"):
        status = "cancelled"
    elif rc == 0 and st["stage"] == "done":
        status = "done"
    else:
        status = "error"
    out = None
    if status == "done":
        out = "/files/" + str(Path(st["msg"]).relative_to(OUTPUT)).replace(os.sep, "/")
    err = None
    if status == "error":
        try:
            txt = Path(j["log"]).read_text(errors="ignore").strip().splitlines()
            err = next((l for l in reversed(txt) if l and not l.startswith("{")), "erro desconhecido")
        except Exception:
            err = "erro desconhecido"
    return {"id": j["id"], "mode": j["mode"], "name": j["name"], "status": status, "stage": st["stage"], "pct": st["pct"],
            "msg": st["msg"] if status != "done" else "Concluído", "output": out, "error": err, "started": j["started"],
            "hash": j.get("hash"), "duration": j.get("duration")}


def settings_hash(cfg):
    keep = {k: cfg.get(k) for k in ("scene", "settings", "video", "audio")}
    return hashlib.md5(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:10]


def start_job(cfg, mode):
    jid = uuid.uuid4().hex[:8]
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    cfg = dict(cfg)
    cfg.setdefault("name", f"{mode}_{cfg.get('scene', 'cena')}_{int(cfg.get('duration_seconds', 0))}s")
    cfg["name"] = safe_name(cfg["name"])
    cf = JOBS_DIR / f"{jid}.json"
    cf.write_text(json.dumps(cfg, ensure_ascii=False))
    log = JOBS_DIR / f"{jid}.log"
    proc = subprocess.Popen([sys.executable, str(ROOT / "cli.py"), "job", "--config", str(cf)], stdout=open(log, "w"),
                            stderr=subprocess.STDOUT, start_new_session=True)
    JOBS[jid] = {"id": jid, "mode": mode, "name": cfg["name"], "proc": proc, "log": str(log), "started": time.time(),
                 "hash": settings_hash(cfg), "duration": cfg.get("duration_seconds")}
    return jid


class Handler(BaseHTTPRequestHandler):
    server_version = "ChristmasAmbience/1.0"

    def log_message(self, fmt, *a):
        pass

    # ---------------------------------------------------------------- helpers
    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def serve_file(self, path: Path, download=False):
        if not path.is_file():
            return self.send_error(404)
        size = path.stat().st_size
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end, code = 0, size - 1, 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                end = min(end, size - 1)
                code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def save_upload(self, dest: Path):
        n = int(self.headers.get("Content-Length") or 0)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as f:
            left = n
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        u = urlparse(self.path)
        p = unquote(u.path)
        q = parse_qs(u.query)
        if p in ("/", "/index.html"):
            return self.serve_file(UI / "index.html")
        if p == "/api/state":
            free = shutil.disk_usage(OUTPUT if OUTPUT.exists() else ROOT).free / 1e9
            return self.send_json({"scenes": list_scenes(), "defaults": DEFAULTS, "video_defaults": VIDEO_DEFAULTS,
                                   "durations": DURATIONS, "audio": audio_catalog(), "free_gb": round(free, 1),
                                   "cpu": os.cpu_count()})
        m = re.fullmatch(r"/api/scene/([\w\-]+)", p)
        if m:
            return self.send_json(load_scene(m.group(1)).data)
        m = re.fullmatch(r"/scene-image/([\w\-]+)", p)
        if m:
            return self.serve_file(load_scene(m.group(1)).image_path)
        if p == "/api/jobs":
            return self.send_json([job_view(j) for j in sorted(JOBS.values(), key=lambda j: -j["started"])])
        if p.startswith("/files/"):
            f = (OUTPUT / p[7:]).resolve()
            if OUTPUT.resolve() not in f.parents:
                return self.send_error(403)
            return self.serve_file(f, download="dl" in q)
        if p.startswith("/preview/"):
            f = (OUTPUT / ".preview" / safe_name(p[9:])).resolve()
            return self.serve_file(f)
        if p.startswith("/audio/"):
            f = Path(p[7:]).resolve()
            if not any(r.resolve() in f.parents for r in (LIB, ASSETS)):
                return self.send_error(403)
            return self.serve_file(f)
        self.send_error(404)

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        u = urlparse(self.path)
        p = u.path
        q = parse_qs(u.query)
        try:
            if p == "/api/upload/scene":
                name = safe_name(q.get("name", ["cena"])[0])
                tmp = ROOT / "cache" / f"up_{uuid.uuid4().hex}"
                self.save_upload(tmp)
                sid = create_scene_from_image(tmp.read_bytes(), name)
                tmp.unlink()
                return self.send_json({"id": sid})
            if p == "/api/upload/audio":
                kind = "ambience" if q.get("kind", ["music"])[0] == "ambience" else "music"
                name = safe_name(q.get("name", ["audio"])[0])
                if Path(name).suffix.lower() not in AUDIO_EXT:
                    return self.send_json({"error": "Formato não suportado (use MP3, WAV, FLAC, M4A, OGG)"}, 400)
                dest = LIB / kind / name
                self.save_upload(dest)
                return self.send_json({"ok": True, "path": str(dest)})
            m = re.fullmatch(r"/api/scene/([\w\-]+)", p)
            if m:
                sc = load_scene(m.group(1))
                data = self.body_json()
                data["ref_size"] = sc.data["ref_size"]
                sc.data = data
                sc.save()
                return self.send_json({"ok": True})
            if p == "/api/still":
                b = self.body_json()
                PREV = OUTPUT / ".preview"
                PREV.mkdir(parents=True, exist_ok=True)
                cfgf = PREV / "still.json"
                cfgf.write_text(json.dumps({"scene": b["scene"], "settings": b.get("settings", {})}))
                out = PREV / f"still_{uuid.uuid4().hex[:6]}.png"
                for old in PREV.glob("still_*.png"):
                    old.unlink(missing_ok=True)
                r = subprocess.run([sys.executable, str(ROOT / "cli.py"), "still", "--scene", b["scene"], "--config", str(cfgf),
                                    "--t", str(b.get("t", 3.0)), "--width", str(b.get("width", 1280)), "--out", str(out)],
                                   capture_output=True, text=True)
                if r.returncode != 0:
                    return self.send_json({"error": r.stderr[-400:]}, 500)
                return self.send_json({"url": f"/preview/{out.name}"})
            if p == "/api/jobs":
                b = self.body_json()
                mode = b.get("mode", "demo")
                cfg = b["cfg"]
                if mode == "preview":
                    cfg["duration_seconds"] = 6
                    cfg["video"] = dict(cfg.get("video") or {}, width=960, height=540, loop_seconds=6, bitrate_mbps=6, preset="veryfast")
                    cfg["name"] = "previa_6s"
                    cfg["audio"] = {}
                elif mode == "demo":
                    cfg["duration_seconds"] = 20
                    cfg["video"] = dict(cfg.get("video") or {}, loop_seconds=20)
                    cfg["name"] = "demo_20s"
                else:
                    cfg["name"] = cfg.get("name") or f"video_{int(cfg['duration_seconds'])}s"
                return self.send_json({"id": start_job(cfg, mode)})
            m = re.fullmatch(r"/api/jobs/(\w+)/cancel", p)
            if m:
                j = JOBS.get(m.group(1))
                if j and j["proc"].poll() is None:
                    j["cancelled"] = True
                    os.killpg(os.getpgid(j["proc"].pid), signal.SIGTERM)
                return self.send_json({"ok": True})
            if p == "/api/hash":
                return self.send_json({"hash": settings_hash(self.body_json())})
        except Exception as e:  # noqa
            return self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)
        self.send_error(404)


def serve(host="127.0.0.1", port=8765):
    generate_assets()
    OUTPUT.mkdir(exist_ok=True)
    (ROOT / "cache").mkdir(exist_ok=True)
    srv = ThreadingHTTPServer((host, port), Handler)
    print(f"Christmas Ambience Studio → http://{host}:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

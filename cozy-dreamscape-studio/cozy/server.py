"""Interface local (stdlib). Escuta somente em 127.0.0.1 — nunca exposta à internet."""
from __future__ import annotations

import json, mimetypes, os, re, shutil, signal, subprocess, sys, threading, time, uuid, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import audio as A, engine as E, store as S, youtube as Y
from .synth import ASSETS, generate_assets

ROOT, DATA = E.ROOT, E.DATA
UP = DATA / "uploads"
JOBS_DIR = DATA / "jobs"
PREV = DATA / "previews"
AUDIO_EXT = {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".m4v", ".mkv"}
JOBS, REG = {}, set()


def safe(n):
    return re.sub(r"[^\w.\- ()]", "_", os.path.basename(n)).strip()[:150] or "arquivo"


def reg(p):
    REG.add(str(Path(p).resolve()))
    return str(p)


def allowed(p: Path):
    p = p.resolve()
    return str(p) in REG or DATA.resolve() in p.parents


def ambience_catalog():
    return [{"name": f.stem, "path": str(f)} for f in sorted(ASSETS.glob("*.wav"))]


def job_view(j):
    st = {"stage": "queued", "pct": 0.0, "msg": ""}
    try:
        for line in Path(j["log"]).read_text(errors="ignore").splitlines():
            if line.startswith("{"):
                try: st = json.loads(line)
                except Exception: pass
    except FileNotFoundError:
        pass
    rc = j["proc"].poll()
    status = "running" if rc is None else "cancelled" if j.get("cancelled") else "done" if st["stage"] == "done" else "error"
    if status == "done" and not j.get("hist"):
        j["hist"] = True
        r = st.get("result", {})
        if j["mode"] == "export":
            S.add_history({"name": j["name"], "output": r.get("output"), "size": r.get("size"), "duration_s": j["cfg"]["duration_s"], "project": j["cfg"].get("project"),
                           "ok": r.get("validation", {}).get("ok"), "encoder": r.get("encoder"), "elapsed": r.get("elapsed"), "cfg": j["cfg"]})
    out = st.get("msg") if status == "done" else None
    if out:
        reg(out)
    return {"id": j["id"], "mode": j["mode"], "name": j["name"], "status": status, "stage": st["stage"], "pct": st["pct"], "msg": st["msg"] if status != "error" else "",
            "error": st["msg"] if status == "error" or st["stage"] == "error" else None, "elapsed": st.get("elapsed"), "eta": st.get("eta"), "est": st.get("est"),
            "written": st.get("written"), "output": out, "result": st.get("result") if status == "done" else None, "started": j["started"]}


def start_job(cfg, mode):
    jid = uuid.uuid4().hex[:8]
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    cf, lg = JOBS_DIR / f"{jid}.json", JOBS_DIR / f"{jid}.log"
    cf.write_text(json.dumps(cfg, ensure_ascii=False))
    proc = subprocess.Popen([sys.executable, str(ROOT / "cli.py"), "job", "--config", str(cf)], stdout=open(lg, "w"), stderr=subprocess.STDOUT, start_new_session=True)
    JOBS[jid] = {"id": jid, "mode": mode, "name": cfg.get("out_name", "video"), "proc": proc, "log": str(lg), "started": time.time(), "cfg": cfg}
    return jid


class H(BaseHTTPRequestHandler):
    server_version = "CozyDreamscape/1.0"
    def log_message(self, *a): pass

    def js(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

    def file(self, path: Path, download=False):
        if not path.is_file(): return self.send_error(404)
        size = path.stat().st_size; start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m:
            if m.group(1): start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else end
            else: start = max(0, size - int(m.group(2)))
            end = min(end, size - 1); code = 206
        self.send_response(code); self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(end - start + 1))
        if code == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download: self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start); left = end - start + 1
                while left > 0:
                    c = f.read(min(1 << 20, left))
                    if not c: break
                    self.wfile.write(c); left -= len(c)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def upload(self, dest: Path):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest = E.unique_path(dest)  # nunca sobrescreve
        left = int(self.headers.get("Content-Length") or 0)
        with open(dest, "wb") as f:
            while left > 0:
                c = self.rfile.read(min(1 << 20, left))
                if not c: break
                f.write(c); left -= len(c)
        return dest

    def do_GET(self):
        u = urlparse(self.path); p = unquote(u.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if p in ("/", "/index.html"): return self.file(ROOT / "ui" / "index.html")
            if p in ("/logo.svg", "/app.js"): return self.file(ROOT / "ui" / p[1:])
            if p == "/api/state":
                out_dir = q.get("out_dir") or str(Path.home() / "Videos" / "CozyDreamscape")
                return self.js({"presets": S.presets(), "projects": S.list_dir(S.PROJ), "playlists": S.list_dir(S.PLAY), "history": S.history()[:60],
                                "hw": E.detect_hw(), "ambience": ambience_catalog(), "templates": S.templates(), "default_out": out_dir,
                                "free_gb": round(E.free_gb(out_dir), 1), "cpu": os.cpu_count()})
            if p == "/api/free": return self.js({"free_gb": round(E.free_gb(q["path"]), 1)})
            if p == "/api/media":
                f = Path(q["path"])
                return self.file(f) if allowed(f) else self.send_error(403)
            if p == "/api/ls":
                d = Path(q.get("path") or Path.home()).expanduser().resolve()
                dirs = sorted(x.name for x in d.iterdir() if x.is_dir() and not x.name.startswith(".")) if d.is_dir() else []
                return self.js({"path": str(d), "parent": str(d.parent), "dirs": dirs, "writable": os.access(d, os.W_OK)})
            if p == "/api/jobs": return self.js([job_view(j) for j in sorted(JOBS.values(), key=lambda j: -j["started"])])
            m = re.fullmatch(r"/api/(projects|playlists)/(\w+)", p)
            if m: return self.js(S.load_item(S.PROJ if m.group(1) == "projects" else S.PLAY, m.group(2)))
            if p == "/api/download": 
                f = Path(q["path"]); return self.file(f, True) if allowed(f) else self.send_error(403)
        except Exception as e:
            return self.js({"error": f"{type(e).__name__}: {e}"}, 500)
        self.send_error(404)

    def do_DELETE(self):
        m = re.fullmatch(r"/api/(projects|playlists)/(\w+)", urlparse(self.path).path)
        if m: S.delete_item(S.PROJ if m.group(1) == "projects" else S.PLAY, m.group(2)); return self.js({"ok": True})
        self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path); p = u.path; q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if p == "/api/upload":
                kind = q.get("kind", "video"); name = safe(q.get("name", "arquivo"))
                ext = Path(name).suffix.lower()
                if kind == "video" and ext not in VIDEO_EXT: return self.js({"error": "Formato de vídeo não suportado (use MP4, MOV ou WebM)."}, 400)
                if kind != "video" and ext not in AUDIO_EXT: return self.js({"error": "Formato de áudio não suportado (MP3, WAV, AAC, FLAC)."}, 400)
                dest = self.upload(UP / kind / name); reg(dest)
                return self.js(describe(str(dest), kind))
            if p == "/api/usepath":
                f = Path(self.body()["path"]).expanduser()
                if not f.is_file(): return self.js({"error": "Arquivo não encontrado."}, 404)
                kind = "video" if f.suffix.lower() in VIDEO_EXT else "audio"
                reg(f); return self.js(describe(str(f), kind))
            b = self.body() if int(self.headers.get("Content-Length") or 0) else {}
            if p == "/api/analyze": return self.js({**E.probe(b["path"]), **E.analyze_loop(b["path"])})
            if p == "/api/hw/refresh": return self.js(E.detect_hw(True))
            if p == "/api/jobs":
                mode, cfg = b["mode"], b["cfg"]
                if mode == "preview":
                    PREV.mkdir(parents=True, exist_ok=True)
                    cfg = dict(cfg, duration_s=min(60, float(cfg["duration_s"])), out_dir=str(PREV), out_name=f"preview_{uuid.uuid4().hex[:5]}.mp4", overwrite=False)
                return self.js({"id": start_job(cfg, mode)})
            m = re.fullmatch(r"/api/jobs/(\w+)/cancel", p)
            if m:
                j = JOBS.get(m.group(1))
                if j and j["proc"].poll() is None:
                    j["cancelled"] = True; os.killpg(os.getpgid(j["proc"].pid), signal.SIGTERM)
                return self.js({"ok": True})
            m = re.fullmatch(r"/api/(projects|playlists)(?:/(\w+))?", p)
            if m:
                d = S.PROJ if m.group(1) == "projects" else S.PLAY
                if m.group(2) == "dup" or (m.group(2) is None and b.get("dup")): return self.js({"id": S.duplicate_project(b["id"])})
                return self.js({"id": S.save_item(d, b["data"], b.get("id"))})
            if p == "/api/presets": S.save_user_preset(b["name"], b["preset"]); return self.js({"ok": True})
            if p == "/api/templates": S.save_templates(b); return self.js({"ok": True})
            if p == "/api/yt/chapters":
                ch = Y.chapters(b["music"], b["duration_s"], b.get("xfade", 6), b.get("shuffle", False), b.get("first_cycle", True))
                return self.js({"chapters": ch, "text": Y.chapter_text(ch)})
            if p == "/api/yt/generate":
                ctx = {"theme": b.get("theme", ""), "duration": Y.fmt_dur(b["duration_s"]), "channel": b["tpl"].get("channel", "Cozy Dreamscape"),
                       "chapters": b.get("chapters", ""), "hashtags": b.get("hashtags", ""), "tags": b.get("tags", "")}
                return self.js(Y.render(b["tpl"], ctx))
            if p == "/api/yt/save":
                d = Path(b["out_dir"]).expanduser(); d.mkdir(parents=True, exist_ok=True)
                f = E.unique_path(d / (safe(b["name"]) + "_youtube.txt")); f.write_text(Y.txt(b["parts"]), encoding="utf-8"); reg(f)
                return self.js({"path": str(f)})
            if p == "/api/thumbnail":
                d = Path(b["out_dir"]).expanduser()
                f = E.unique_path(d / (safe(b["name"]) + "_thumbnail.jpg")); Y.thumbnail(b["video"], b["t"], f); reg(f)
                return self.js({"path": str(f)})
        except Exception as e:
            return self.js({"error": f"{type(e).__name__}: {e}"}, 500)
        self.send_error(404)


def describe(path, kind):
    if kind == "video":
        return {"path": path, **E.probe(path), "analysis": E.analyze_loop(path)}
    return {"path": path, "name": Path(path).name, "title": Y.track_title(path), "duration": A.probe_duration(path)}


def serve(host="127.0.0.1", port=8770, browser=True):
    assert host in ("127.0.0.1", "localhost"), "Por segurança a interface só pode escutar em localhost."
    generate_assets(); E.detect_hw(); PREV.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer((host, port), H)
    url = f"http://{host}:{port}"
    print(f"Cozy Dreamscape Studio → {url}   (Ctrl+C para encerrar)", flush=True)
    if browser: threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try: srv.serve_forever()
    except KeyboardInterrupt: pass

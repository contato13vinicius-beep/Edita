"""Núcleo do Cozy Dreamscape Studio: FFprobe/FFmpeg, análise de loop, detecção de GPU e exportação.
100 % local (somente FFmpeg + Python + numpy)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import audio as A

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RES_H = {"720": 720, "1080": 1080, "1440": 1440, "2160": 2160}
AUDIO_KBPS = 224


class Cancelled(Exception):
    pass


# ----------------------------------------------------------------------------- FFprobe
def probe(path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"FFprobe não conseguiu ler: {path}")
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        raise RuntimeError("O arquivo não contém vídeo")
    fr = Fraction(v.get("avg_frame_rate") or v.get("r_frame_rate") or "30/1") if v.get("avg_frame_rate", "0/0") != "0/0" else Fraction(v["r_frame_rate"])
    dur = float(j["format"].get("duration") or v.get("duration") or 0)
    return {"path": str(path), "name": Path(path).name, "codec": v["codec_name"], "profile": v.get("profile"), "width": int(v["width"]),
            "height": int(v["height"]), "fps": float(fr), "fps_frac": f"{fr.numerator}/{fr.denominator}", "pix_fmt": v.get("pix_fmt"),
            "duration": dur, "frames": int(v["nb_frames"]) if str(v.get("nb_frames", "")).isdigit() else round(dur * float(fr)),
            "size": int(j["format"].get("size", 0)), "bitrate": int(j["format"].get("bit_rate") or 0), "container": j["format"].get("format_name"),
            "has_audio": a is not None, "audio_codec": a["codec_name"] if a else None}


# ----------------------------------------------------------------------------- hardware
HW_CANDIDATES = ["h264_nvenc", "hevc_nvenc", "h264_qsv", "hevc_qsv", "h264_videotoolbox", "hevc_videotoolbox", "h264_amf", "hevc_amf",
                 "h264_vaapi", "hevc_vaapi"]


def detect_hw(refresh=False) -> dict:
    cache = DATA / "hw.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text())
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    ok = {}
    for e in HW_CANDIDATES:
        if e not in enc:
            continue
        cmd = ["ffmpeg", "-v", "error", "-y"]
        vf = []
        if e.endswith("vaapi"):
            if not Path("/dev/dri/renderD128").exists():
                continue
            cmd += ["-vaapi_device", "/dev/dri/renderD128"]
            vf = ["-vf", "format=nv12,hwupload"]
        cmd += ["-f", "lavfi", "-i", "color=c=black:s=640x360:d=0.3:r=30"] + vf + ["-c:v", e, "-frames:v", "5", "-f", "null", "-"]
        ok[e] = subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0
    res = {"available": sorted(k for k, v in ok.items() if v), "libx264": "libx264" in enc, "libx265": "libx265" in enc,
           "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.split("\n")[0]}
    DATA.mkdir(exist_ok=True)
    cache.write_text(json.dumps(res))
    return res


# ----------------------------------------------------------------------------- análise do loop
def _gray_frames(path, ss=None, sseof=None, t=None, w=192, h=108):
    cmd = ["ffmpeg", "-v", "error"]
    if ss is not None:
        cmd += ["-ss", str(ss)]
    if sseof is not None:
        cmd += ["-sseof", str(sseof)]
    cmd += ["-i", str(path)]
    if t:
        cmd += ["-t", str(t)]
    cmd += ["-an", "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def analyze_loop(path) -> dict:
    """Compara a transição último→primeiro frame com as transições normais do próprio vídeo."""
    info = probe(path)
    head = _gray_frames(path, t=min(3, info["duration"]))
    tail = _gray_frames(path, sseof=-min(3, info["duration"]))
    if len(head) < 3 or len(tail) < 3:
        return {"verdict": "unknown", "message": "Vídeo curto demais para analisar."}
    step = lambda x: np.abs(np.diff(x, axis=0)).mean((1, 2))
    normal = float(np.median(np.concatenate([step(head), step(tail)])))
    seam = float(np.abs(tail[-1] - head[0]).mean())
    ratio = seam / max(normal, 1e-3)
    if seam < 1e-3:
        v, msg = "duplicate", "O último frame é idêntico ao primeiro: haverá uma pequena pausa a cada volta (recomendado crossfade curto)."
    elif ratio <= 1.7:
        v, msg = "perfect", "Loop perfeito: a emenda é tão suave quanto qualquer outra transição. Repetição direta, sem recompressão."
    elif ratio <= 3.5:
        v, msg = "good", "Emenda leve, quase imperceptível. Repetição direta é possível; crossfade curto deixa ainda mais suave."
    else:
        v, msg = "bad", "Há um salto visível entre o fim e o início. Recomendado crossfade (ajuste a duração)."
    return {"verdict": v, "message": msg, "seam_diff": round(seam, 3), "normal_diff": round(normal, 3), "ratio": round(ratio, 2)}


# ----------------------------------------------------------------------------- FFmpeg com progresso
def run_ffmpeg(cmd, total_s, cb, procs=None, check=True):
    """Executa FFmpeg lendo `-progress pipe:1`; cb(fração)."""
    p = subprocess.Popen(cmd + ["-progress", "pipe:1", "-nostats"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if procs is not None:
        procs.append(p)
    err = []
    import threading
    threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True).start()
    for line in p.stdout:
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                us = int(line.split("=")[1])
                cb(min(1.0, max(0.0, us / 1e6 / total_s)))
            except ValueError:
                pass
    rc = p.wait()
    if check and rc != 0:
        raise RuntimeError("FFmpeg falhou: " + (err[0][-400:] if err else str(rc)))
    return rc


# ----------------------------------------------------------------------------- encoder
def _caps(quality, w, h):
    base = {"fast": 25, "balanced": 35, "max": 50}[quality]
    return max(4.0, base * (w * h) / (3840 * 2160))


def encoder_args(codec, quality, hw_pref, hw, fps, w, h):
    """→ (args_antes_do_-i, filtro_final, args_encoder, descrição)"""
    gop = max(1, round(fps))
    cap = _caps(quality, w, h)
    use_hw = None
    if hw_pref != "off" and quality != "max":
        use_hw = next((e for e in hw.get("available", []) if e.startswith("h264" if codec == "h264" else "hevc")), None)
    common = ["-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
              "-color_primaries", "bt709", "-color_trc", "bt709"]
    if use_hw:
        pre, vf = [], ""
        q = {"fast": 24, "balanced": 21}[quality]
        if "nvenc" in use_hw:
            a = ["-c:v", use_hw, "-preset", "p5", "-rc", "vbr", "-cq", str(q), "-b:v", "0", "-maxrate", f"{cap}M", "-bufsize", f"{cap * 2}M"]
        elif "qsv" in use_hw:
            a = ["-c:v", use_hw, "-global_quality", str(q), "-preset", "medium", "-maxrate", f"{cap}M"]
        elif "videotoolbox" in use_hw:
            a = ["-c:v", use_hw, "-b:v", f"{cap * 0.7:.1f}M"]
        elif "amf" in use_hw:
            a = ["-c:v", use_hw, "-quality", "quality", "-rc", "vbr_peak", "-b:v", f"{cap * 0.7:.1f}M", "-maxrate", f"{cap}M"]
        else:  # vaapi
            pre, vf = ["-vaapi_device", "/dev/dri/renderD128"], "format=nv12,hwupload"
            a = ["-c:v", use_hw, "-qp", str(q)]
            common = [x for x in common if x not in ("-pix_fmt", "yuv420p")]
        if codec == "h265":
            a += ["-tag:v", "hvc1"]
        return pre, vf, a + common, f"aceleração por hardware ({use_hw})"
    if codec == "h264":
        crf = {"fast": 20, "balanced": 17, "max": 14}[quality]
        a = ["-c:v", "libx264", "-preset", {"fast": "veryfast", "balanced": "medium", "max": "slow"}[quality], "-crf", str(crf),
             "-profile:v", "high", "-maxrate", f"{cap}M", "-bufsize", f"{cap * 2}M", "-bf", "2"]
        return [], "", a + common, f"x264 CPU ({quality})"
    crf = {"fast": 25, "balanced": 21, "max": 18}[quality]
    a = ["-c:v", "libx265", "-preset", {"fast": "fast", "balanced": "medium", "max": "slow"}[quality], "-crf", str(crf), "-tag:v", "hvc1",
         "-x265-params", f"keyint={gop}:min-keyint={gop}:scenecut=0:open-gop=0:vbv-maxrate={int(cap * 1000)}:vbv-bufsize={int(cap * 2000)}"]
    return [], "", a + [x for x in common if x not in ("-g", str(gop), "-keyint_min", "-sc_threshold", "0") or x == "-pix_fmt"], f"x265 CPU ({quality})"


def plan_video(info, cfg, verdict):
    """Decide o que precisa mudar. Nunca faz upscale nem interpolação."""
    ex = cfg["export"]
    notes = []
    tw, th = info["width"], info["height"]
    rs = ex.get("res", "original")
    if rs != "original":
        target_h = RES_H[rs]
        if target_h > info["height"]:
            notes.append(f"Resolução {rs}p é maior que a original ({info['height']}p): mantida a original (sem upscale).")
        elif target_h < info["height"]:
            th = target_h
            tw = round(info["width"] * target_h / info["height"] / 2) * 2
    fps = info["fps"]
    fp = ex.get("fps", "original")
    if fp != "original" and abs(float(fp) - info["fps"]) > 0.01:
        if float(fp) > info["fps"] + 0.01:
            notes.append(f"{fp} FPS é maior que o original ({info['fps']:g}): frames serão repetidos, sem interpolação (não melhora a fluidez).")
        fps = float(fp)
    codec = ex.get("codec", "h264")
    src_ok = info["codec"] == ("h264" if codec == "h264" else "hevc") and info["pix_fmt"] == "yuv420p"
    changes = []
    if (tw, th) != (info["width"], info["height"]):
        changes.append("resolução")
    if abs(fps - info["fps"]) > 0.01:
        changes.append("FPS")
    if not src_ok:
        changes.append("codec/formato de pixel")
    mode = cfg.get("loop", {}).get("mode", "auto")
    need_xf = mode == "crossfade" or (mode == "auto" and verdict in ("bad", "duplicate"))
    if need_xf:
        changes.append("crossfade do loop")
    return {"w": tw, "h": th, "fps": fps, "codec": codec, "crossfade": need_xf, "changes": changes, "copy": not changes, "notes": notes}


def build_loop_clip(info, plan, cfg, hw, out, cb, procs):
    xf = float(cfg.get("loop", {}).get("xfade_s", 1.5))
    D = info["duration"]
    xf = max(0.2, min(xf, D / 3))
    f, inputs = [], ["-i", info["path"]]
    if plan["crossfade"]:
        # O = xfade(cauda[D-X..D], cabeça[0..D-X]); duas entradas com seek (memória mínima, sem buffers de split)
        inputs = ["-ss", f"{D - xf:.4f}", "-t", f"{xf:.4f}", "-i", info["path"], "-t", f"{D - xf:.4f}", "-i", info["path"]]
        f.append(f"[0:v]setpts=PTS-STARTPTS[t];[1:v]setpts=PTS-STARTPTS[h];[t][h]xfade=transition=fade:duration={xf:.4f}:offset=0[x]")
        last, dur = "[x]", D - xf
    else:
        last, dur = "[0:v]", D
    chain = []
    if (plan["w"], plan["h"]) != (info["width"], info["height"]):
        chain.append(f"scale={plan['w']}:{plan['h']}:flags=lanczos")
    if abs(plan["fps"] - info["fps"]) > 0.01:
        chain.append(f"fps={plan['fps']}")
    pre, vfx, enc, desc = encoder_args(plan["codec"], cfg["export"].get("quality", "balanced"), cfg["export"].get("hw", "auto"), hw,
                                       plan["fps"], plan["w"], plan["h"])
    if vfx:
        chain.append(vfx)
    chain.append("setsar=1") if not vfx else None
    graph = ";".join(f) + (";" if f else "") + f"{last}{','.join(chain) if chain else 'null'}[v]"
    cmd = ["ffmpeg", "-v", "error", "-y"] + pre + inputs + ["-filter_complex", graph, "-map", "[v]", "-an"] + enc + \
          ["-movflags", "+faststart", str(out)]
    run_ffmpeg(cmd, dur, cb, procs)
    return desc


# ----------------------------------------------------------------------------- exportação
def free_gb(path):
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        q = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not q.exists():
            return q
        i += 1


def estimate_size(loop_bytes, loop_dur, D, has_audio):
    return int(loop_bytes / loop_dur * D + (AUDIO_KBPS * 1000 / 8 * D if has_audio else 0))


def export(cfg: dict, report, procs=None):
    """report(stage, pct, msg, **extra). Retorna dict com caminho de saída e validação."""
    t0 = time.time()
    src = cfg["video"]["path"]
    D = float(cfg["duration_s"])
    out_dir = Path(cfg["out_dir"]).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w.\- ]", "_", cfg.get("out_name") or "Cozy_Dreamscape.mp4")
    name = name if name.lower().endswith(".mp4") else name + ".mp4"
    out = out_dir / name
    if out.exists() and not cfg.get("overwrite"):
        out = unique_path(out)
    if out.resolve() == Path(src).resolve():
        raise RuntimeError("O destino não pode ser o próprio arquivo original.")
    tmp = Path(tempfile.mkdtemp(prefix="cozy_", dir=out_dir))
    procs = procs if procs is not None else []
    try:
        report("analise", 0.0, "Analisando vídeo e loop…")
        info = probe(src)
        hw = detect_hw()
        verdict = cfg.get("loop", {}).get("verdict") or analyze_loop(src)["verdict"]
        plan = plan_video(info, cfg, verdict)
        au = cfg.get("audio") or {}
        music, amb = au.get("music") or [], list(au.get("ambience") or [])
        tmp_orig = None
        if au.get("keep_original") and info["has_audio"]:
            tmp_orig = tmp / "orig_audio.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "2", "-ar", "48000", str(tmp_orig)], check=True)
            amb.insert(0, {"path": str(tmp_orig), "gain_db": au.get("original_db", 0)})
        has_audio = bool(music or amb)
        # ---- 1) clipe de loop
        loop_file = Path(src)
        loop_dur, enc_desc = info["duration"], "cópia direta (stream copy)"
        weights = {"loop": 0.0 if plan["copy"] else 0.25, "audio": 0.30 if has_audio else 0.0}
        weights["mux"] = 1.0 - weights["loop"] - weights["audio"] - 0.03
        done = 0.03
        if not plan["copy"]:
            report("loop", done, "Preparando clipe do loop (" + ", ".join(plan["changes"]) + ")…")
            loop_file = tmp / "loop_clip.mp4"
            enc_desc = build_loop_clip(info, plan, cfg, hw, loop_file, lambda f: report("loop", done + f * weights["loop"], f"Codificando clipe do loop… {f * 100:.0f}%"), procs)
            li = probe(loop_file)
            loop_dur = li["duration"]
            done += weights["loop"]
        else:
            # remux para mp4 (sem vídeo ≠ áudio original), mantendo stream copy
            loop_file = tmp / "loop_copy.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v:0", "-c", "copy", "-an", "-movflags", "+faststart", str(loop_file)], check=True)
            if info["codec"] == "hevc":
                pass
        loop_info = probe(loop_file)
        fps = loop_info["fps"]
        est = estimate_size(loop_file.stat().st_size, loop_info["duration"], D, has_audio)
        if est * 1.02 > free_gb(out_dir) * 1e9:
            raise RuntimeError(f"Espaço insuficiente: estimado {est / 1e9:.1f} GB, livre {free_gb(out_dir):.1f} GB em {out_dir}")
        # ---- 2) áudio
        audio_file = None
        if has_audio:
            audio_file = tmp / "audio.m4a"
            report("audio", done, "Mixando áudio…", est=est)
            A.render_audio(audio_file, D, music, amb, au.get("music_db", 0.0), au.get("xfade", 6.0), au.get("shuffle", False),
                           au.get("fade_in", 3.0), au.get("fade_out", 6.0), bitrate=f"{AUDIO_KBPS}k",
                           progress=lambda p: report("audio", done + p * weights["audio"], f"Mixando áudio… {p * 100:.0f}%", est=est),
                           normalize=au.get("normalize", True))
            done += weights["audio"]
        # ---- 3) montagem: N repetições por concat + stream copy, frames exatos
        n_frames = round(D * fps)
        reps = int(D / loop_info["duration"]) + 2
        lst = tmp / "list.txt"
        lst.write_text("".join(f"file '{loop_file}'\n" for _ in range(reps)))
        part = out.with_suffix(".mp4.part")
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
        if audio_file:
            cmd += ["-i", str(audio_file)]
        cmd += ["-map", "0:v:0"] + (["-map", "1:a:0"] if audio_file else []) + ["-c", "copy", "-frames:v", str(n_frames), "-t", f"{D:.3f}",
                "-fflags", "+genpts", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", "-f", "mp4"]
        if plan["codec"] == "h265" or loop_info["codec"] == "hevc":
            cmd += ["-tag:v", "hvc1"]
        cmd += [str(part)]
        report("mux", done, "Montando vídeo final (repetição direta)…", est=est)
        run_ffmpeg(cmd, D, lambda f: report("mux", done + f * weights["mux"], f"Montando vídeo final… {f * 100:.0f}%", est=est,
                                            written=part.stat().st_size if part.exists() else 0), procs)
        part.replace(out)
        report("validate", 0.97, "Validando arquivo final…")
        val = validate(out, D, loop_info, n_frames, loop_info["duration"], has_audio)
        return {"output": str(out), "validation": val, "encoder": enc_desc, "notes": plan["notes"], "plan": plan, "elapsed": time.time() - t0,
                "size": out.stat().st_size}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        for pth in out_dir.glob("*.mp4.part"):
            pth.unlink(missing_ok=True)


def validate(path, D, loop_info, n_frames, loop_dur, audio):
    """Duração, resolução, nº de frames, decodificação de keyframes, emendas e áudio."""
    checks = []
    i = probe(path)
    chk = lambda ok, msg: checks.append({"ok": bool(ok), "msg": msg})
    chk(abs(i["duration"] - D) < 0.1, f"Duração {i['duration']:.3f}s (esperado {D:.0f}s)")
    chk((i["width"], i["height"]) == (loop_info["width"], loop_info["height"]), f"Resolução {i['width']}×{i['height']}")
    pk = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                        capture_output=True, text=True).stdout.strip()
    chk(pk.isdigit() and int(pk) == n_frames, f"{pk} frames (esperado {n_frames}) — contagem exata")
    if audio:
        chk(i["has_audio"], f"Áudio {i['audio_codec']}")
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "null", "-"], capture_output=True, text=True)
        chk(r.returncode == 0 and not r.stderr.strip(), "Áudio decodifica sem erros (arquivo inteiro)")
    r = subprocess.run(["ffmpeg", "-v", "error", "-skip_frame", "nokey", "-i", str(path), "-an", "-f", "null", "-"], capture_output=True, text=True)
    chk(r.returncode == 0 and not r.stderr.strip(), "Todos os keyframes decodificam sem erros")
    # emenda: frames em torno da 1ª volta devem coincidir com o início do arquivo
    if D > loop_dur * 1.5:
        a0 = _gray_frames(path, ss=0, t=1.0)
        a1 = _gray_frames(path, ss=loop_dur, t=1.0)
        n = min(len(a0), len(a1), 10)
        diff = float(np.abs(a0[:n] - a1[:n]).mean()) if n else 99
        chk(diff < 0.6, f"1ª emenda do loop idêntica ao início (diferença {diff:.2f})")
        mid = max(0.0, D / 2 - 1)
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(mid), "-i", str(path), "-t", "4", "-an", "-f", "null", "-"], capture_output=True, text=True)
        chk(r.returncode == 0 and not r.stderr.strip(), "Trecho do meio decodifica sem erros")
        r = subprocess.run(["ffmpeg", "-v", "error", "-sseof", "-4", "-i", str(path), "-an", "-f", "null", "-"], capture_output=True, text=True)
        chk(r.returncode == 0 and not r.stderr.strip(), "Final do arquivo decodifica sem erros")
    return {"ok": all(c["ok"] for c in checks), "checks": checks}

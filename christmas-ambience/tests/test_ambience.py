"""Testes: loop perfeito, mixer de áudio (duração + crossfade), cena e servidor. Rodar:  python3 -m unittest discover -s tests -v"""
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ambience.audio import SR, build_schedule, render_audio, probe_duration  # noqa: E402
from ambience.engine import Engine  # noqa: E402
from ambience.synth import generate_assets, ASSETS  # noqa: E402


class LoopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Engine("praca_natal", width=960, height=540, loop_seconds=4)

    def test_frame_at_loop_end_equals_frame_0(self):
        a = np.asarray(self.e.frame_image(0.0), np.int16)
        b = np.asarray(self.e.frame_image(4.0), np.int16)
        self.assertLessEqual(int(np.abs(a - b).max()), 1)

    def test_loop_is_periodic_at_random_times(self):
        for t in (0.37, 1.9, 3.11):
            a = np.asarray(self.e.frame_image(t), np.int16)
            b = np.asarray(self.e.frame_image(t + 4.0), np.int16)
            self.assertLessEqual(int(np.abs(a - b).max()), 1)

    def test_seam_is_as_smooth_as_any_other_step(self):
        f = lambda i: np.asarray(self.e.frame_image(i / 30).convert("L"), np.float32)
        seam = np.abs(f(120) - f(119)).mean()
        normal = np.abs(f(61) - f(60)).mean()
        self.assertLess(seam, normal * 1.6 + 0.2)

    def test_motion_does_not_move_camera(self):
        """Prédios (sem animação) permanecem idênticos entre frames."""
        a = np.asarray(self.e.frame_image(0.0), np.int16)[300:400, 40:200]
        b = np.asarray(self.e.frame_image(1.3), np.int16)[300:400, 40:200]
        # só neve/ruído pontual muda; a média tem de ser quase nula
        self.assertLess(float(np.abs(a - b).mean()), 3.0)

    def test_effect_sliders_disable(self):
        e = Engine("praca_natal", {"snow_intensity": 0, "smoke": 0, "tree_lights": 0, "people_motion": 0, "decor_sway": 0,
                                   "window_flicker": 0, "star_glow": 0, "lamp_glow": 0, "glints": 0}, 480, 270, 30, 2)
        a, b = np.asarray(e.frame_image(0.0)), np.asarray(e.frame_image(1.0))
        self.assertTrue((a == b).all())


class AudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        generate_assets()

    def test_schedule_crossfade_overlap(self):
        tr = [{"path": "a", "dur": 30.0}, {"path": "b", "dur": 20.0}]
        s = build_schedule(tr, 100, 5)
        self.assertEqual(s[1].start, s[0].length - 5 * SR)           # começa 5 s antes do fim
        self.assertGreaterEqual(s[-1].start + s[-1].length, 100 * SR)  # cobre toda a duração

    def test_render_duration_and_no_clipping(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "a.m4a"
            render_audio(out, 25, [{"path": str(ASSETS / "teste_musicbox_jingle_bells.wav")}, {"path": str(ASSETS / "teste_musicbox_noite_feliz.wav")}],
                         [{"path": str(ASSETS / "ambiente_vento_suave.wav"), "gain_db": -12}], xfade_s=3, fade_in_s=1, fade_out_s=2)
            self.assertAlmostEqual(probe_duration(out), 25, delta=0.1)
            pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "f32le", "-ac", "2", "-"], capture_output=True).stdout
            x = np.frombuffer(pcm, np.float32)
            self.assertLess(float(np.abs(x).max()), 1.0)
            self.assertGreater(float(np.abs(x).mean()), 1e-3)
            self.assertLess(float(np.abs(x[: SR // 50]).max()), 0.02)    # fade-in (primeiros 20 ms ≈ silêncio)
            self.assertLess(float(np.abs(x[-SR // 50:]).max()), 0.02)    # fade-out


class ServerTest(unittest.TestCase):
    def test_api(self):
        from http.server import ThreadingHTTPServer
        from ambience.server import Handler
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"
        st = json.loads(urllib.request.urlopen(base + "/api/state").read())
        self.assertIn("praca_natal", [s["id"] for s in st["scenes"]])
        self.assertIn("snow_intensity", st["defaults"])
        html = urllib.request.urlopen(base + "/").read().decode()
        self.assertIn("Christmas Ambience Studio", html)
        img = urllib.request.urlopen(base + "/scene-image/praca_natal").read()
        self.assertTrue(img.startswith(b"\x89PNG"))
        srv.shutdown()


if __name__ == "__main__":
    unittest.main()

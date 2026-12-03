import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cozy import engine as E, youtube as Y

INFO = dict(codec="h264", pix_fmt="yuv420p", width=3840, height=2160, fps=30.0)

class T(unittest.TestCase):
    def plan(self, **ex):
        return E.plan_video(INFO, {"export": ex, "loop": {"mode": "auto"}}, "perfect")
    def test_copy_when_nothing_changes(self): self.assertTrue(self.plan(res="original", fps="original", codec="h264")["copy"])
    def test_no_upscale(self):
        p = self.plan(res="2160"); self.assertTrue(p["copy"])
        p = self.plan(res="1080"); self.assertEqual((p["w"], p["h"]), (1920, 1080)); self.assertFalse(p["copy"])
    def test_codec_change_requires_encode(self): self.assertFalse(self.plan(codec="h265")["copy"])
    def test_bad_seam_triggers_crossfade(self):
        p = E.plan_video(INFO, {"export": {}, "loop": {"mode": "auto"}}, "bad"); self.assertTrue(p["crossfade"])
    def test_chapter_format(self): self.assertEqual(Y.chapter_text([(0, "A"), (125, "B")]), "0:00 A\n2:05 B")

if __name__ == "__main__": unittest.main()

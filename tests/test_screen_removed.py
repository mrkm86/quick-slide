"""外した口 `screen`（docs/adr/0067）は、1 行で断って終わる。別の物を黙って起こさない。"""

from __future__ import annotations

import subprocess
import sys
import unittest

from helpers import REPO, temp_dir

SLIDE = REPO / "skills" / "quick-slide" / "scripts" / "slide.py"

# 子プロセスを起こそうとしたら落ちるようにしてから、入口を本物と同じ形で走らせる
GUARD = """
import os, runpy, subprocess, sys, webbrowser
def refuse(*args, **kwargs):
    raise SystemExit("別のプロセスを起こそうとした")
subprocess.Popen = os.system = os.execv = os.execvp = webbrowser.open = refuse
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class ScreenRemovedTest(unittest.TestCase):
    def test_screen_refuses_in_one_line_and_starts_nothing(self) -> None:
        tmp = temp_dir(self, "qs-screen-removed-")
        for args in (["screen"], ["screen", str(tmp)], ["screen", "--help"]):
            with self.subTest(args=args):
                done = subprocess.run([sys.executable, "-B", "-c", GUARD, str(SLIDE), *args], cwd=tmp,
                                      capture_output=True, encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual(done.stdout, "")
                self.assertEqual(len(done.stderr.strip().splitlines()), 1, done.stderr)
                self.assertIn("廃止されました", done.stderr)
                self.assertIn("slide.py open-slide", done.stderr)
                self.assertEqual(list(tmp.iterdir()), [], "何も書かない")


if __name__ == "__main__":
    unittest.main()

"""`slide.py --help` の一覧に、argparse の前で振り分ける口も 1 行ずつ出る。ほかの描き方の入口には出さない。"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest

from helpers import REPO

SLIDE = REPO / "skills" / "quick-slide" / "scripts" / "slide.py"
OTHERS = ("open-slide", "open-slide-check", "export-open-slide", "video")


def help_of(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", *map(str, args), "--help"], capture_output=True,
                          encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL)


class SlideHelpTest(unittest.TestCase):
    def test_every_dispatched_command_has_its_own_line(self) -> None:
        done = help_of(SLIDE)
        self.assertEqual(done.returncode, 0, done.stderr)
        dispatched = re.findall(r'sys\.argv\[1:2\] == \["([a-z-]+)"\]', SLIDE.read_text(encoding="utf-8"))
        self.assertEqual(sorted(set(dispatched) - {"screen"}), sorted(OTHERS), "振り分けと一覧がそろっている")
        for name in OTHERS:
            with self.subTest(name=name):
                self.assertRegex(done.stdout, rf"(?m)^  {name} +\S")
        self.assertIn("<口> --help", done.stdout)
        self.assertNotRegex(done.stdout, r"(?m)^  screen ")

    def test_each_command_still_answers_its_own_help(self) -> None:
        for name in OTHERS:
            with self.subTest(name=name):
                done = help_of(SLIDE, name)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(name if name != "video" else "--out", done.stdout)

    def test_other_entries_do_not_list_them(self) -> None:
        for skill, script in (("html-slide", "html_slide.py"), ("image-slide", "image_slide.py"), ("motion-slide", "motion_slide.py")):
            with self.subTest(skill=skill):
                done = help_of(REPO / "skills" / skill / "scripts" / script)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertNotIn("export-open-slide", done.stdout)


if __name__ == "__main__":
    unittest.main()

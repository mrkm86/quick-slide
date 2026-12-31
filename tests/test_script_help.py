"""`skills/*/scripts/*.py` を、リポの直下から直に `--help` で呼んでも落ちない（`slide.py` を通さなくても芯が読める）。"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import REPO

SCRIPTS = sorted(REPO.glob("skills/*/scripts/*.py"))


class ScriptHelpTests(unittest.TestCase):
    def run_help(self, script: str, home: Path, cwd: Path = REPO) -> None:
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "QUICK_SLIDE_HOME": str(home / "qs"),
               "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)          # tests/run.sh の src を借りない
        r = subprocess.run([sys.executable, script, "--help"], cwd=cwd, env=env, capture_output=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(r.returncode, 0, f"{script}\n{r.stdout}\n{r.stderr}")
        self.assertNotIn("Traceback", r.stderr, script)

    def test_every_script_answers_help(self) -> None:
        self.assertGreater(len(SCRIPTS), 10, "スクリプトが集まっていない")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            for path in SCRIPTS:
                with self.subTest(path.relative_to(REPO).as_posix()):
                    self.run_help(path.relative_to(REPO).as_posix(), home)
            self.assertEqual([p for p in home.rglob("*") if p.is_file()], [], "--help がファイルを作った")

    @unittest.skipIf(os.name == "nt", "Windows のリンクは権限が要る")
    def test_video_through_a_linked_skill_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "motion-slide"
            link.symlink_to(REPO / "skills" / "motion-slide", target_is_directory=True)
            self.run_help(str(link / "scripts" / "video.py"), Path(tmp), cwd=Path(tmp))


if __name__ == "__main__":
    unittest.main()

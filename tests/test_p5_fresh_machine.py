"""「配った機体で動く」の通し（任意。`QUICK_SLIDE_FRESH_E2E=1` のときだけ走る。ネットワークから puppeteer-core と
Chrome の headless shell を落とすので、普段の `tests/run.sh` では飛ばす）。

プラグインを入れたときと同じく、リポジトリの丸写し（`.git`・`tmp` 抜き）を使い捨てのフォルダに置き、何も入っていない HOME と、
本物の python・node・npm だけの PATH で:

1. `--doctor`（puppeteer-core と Chrome が足りないと言う）→ `--setup --yes`（Quick Slide の置き場に入れる）→ もう一度 `--doctor`
2. 新しい資料を作り（`new`）、混ぜた見本（図解・1 枚の絵・順に出るページ）を作業フォルダに写して、PDF・画像・PPTX・HTML まで書き出す
3. 使い捨ての HOME と作業フォルダの外を読んだ・書いた跡が無いか（出力に本物の HOME の場所が出ないか・写しが変わっていないか）
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import REPO, runnable, temp_dir, windows_base_env

TEXT_SUFFIXES = {".json", ".md", ".txt", ".html", ".log", ".pptx", ".pdf"}


@unittest.skipUnless(os.environ.get("QUICK_SLIDE_FRESH_E2E") == "1", "QUICK_SLIDE_FRESH_E2E=1 のときだけ（ネットワークを使う）")
class FreshMachineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = temp_dir(self, "qs-fresh-")
        self.plugin = self.tmp / "plugin" / "quick-slide"
        shutil.copytree(REPO, self.plugin, ignore=lambda d, names: {".git", "__pycache__"} & set(names) | ({"tmp"} & set(names) if Path(d) == REPO else set()), symlinks=True)
        self.home, self.work = self.tmp / "home", self.tmp / "work"
        for d in (self.home, self.work, self.tmp / "tmp"):
            d.mkdir()
        dirs: list[str] = []
        for name in ("python3", "node", "npm"):
            p = shutil.which(name)
            self.assertIsNotNone(p, f"{name} が無い")
            if str(Path(p).parent) not in dirs:
                dirs.append(str(Path(p).parent))
        self.env = {
            **windows_base_env(),
            "HOME": str(self.home), "USERPROFILE": str(self.home), "PATH": os.pathsep.join(dirs + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]),
            "LANG": "ja_JP.UTF-8", "TMPDIR": str(self.tmp / "tmp"),
            # 絵を描く codex は偽物（本物は呼ばない）。PATH の外のよくある置き場も探させない
            "IMAGE_SLIDE_CODEX": runnable(self.plugin / "skills" / "image-slide" / "tests" / "fake_codex.py"),
            "SLIDE_CODEX": runnable(self.plugin / "tests" / "fakes" / "refuse.py"),
            "FAKE_CODEX_LOG": str(self.tmp / "codex-calls"), "QUICK_SLIDE_CLI_DIRS": "",
        }

    def run_py(self, name: str, *args: str, timeout: float = 1800) -> tuple[int, str]:
        r = subprocess.run(["python3", str(self.plugin / "skills" / "quick-slide" / "scripts" / name), *args], env=self.env, capture_output=True,
                           text=True, timeout=timeout, cwd=str(self.work), stdin=subprocess.DEVNULL, encoding="utf-8")
        return r.returncode, r.stdout + ("\n" + r.stderr if name == "slide.py" else "")

    def test_fresh_machine(self) -> None:
        before = {p: p.stat().st_mtime_ns for p in self.plugin.rglob("*") if p.is_file()}
        # 1. 足りないものを言う → 入れる
        rc, text = self.run_py("quick_slide_setup.py", "--doctor", timeout=120)
        out = json.loads(text.strip().splitlines()[-1])
        checks = {c["id"]: c for c in out["checks"]}
        self.assertEqual((rc, checks["puppeteer-core"]["level"], checks["chrome"]["level"]), (4, "ng", "ng"), text)
        rc, text = self.run_py("quick_slide_setup.py", "--setup", "--yes")
        out = json.loads(text.strip().splitlines()[-1])
        checks = {c["id"]: c for c in out["checks"]}
        self.assertEqual((rc, out["ready"]["pages"]), (0, True), text[-3000:])
        self.assertEqual((checks["puppeteer-core"]["source"], checks["chrome"]["source"]), ("quick-slide", "quick-slide"))
        # 2. 新しい資料と、混ぜた見本
        rc, text = self.run_py("slide.py", "new", "first", "--title", "窓口をひとつに")
        self.assertEqual(rc, 0, text)
        shutil.copytree(self.plugin / "samples" / "decks" / "mixed", self.work / "mixed")
        rc, text = self.run_py("slide.py", "build", "mixed", "--here", "--no-fill", "--format", "pdf,png,thumbs,pptx")
        self.assertEqual(rc, 0, text[-3000:])
        made = self.work / "mixed" / "out"
        self.assertEqual((made / "deck.pdf").read_bytes()[:4], b"%PDF")
        self.assertEqual((made / "deck.pptx").read_bytes()[:4], b"PK\x03\x04")
        self.assertTrue((made / "deck.html").is_file() and (made / "thumbs.png").is_file())
        # 3. 外を読んだ・書いた跡
        real_home = str(Path.home()).encode()
        leaks = [str(p.relative_to(self.tmp)) for base in (self.work, self.home) for p in base.rglob("*")
                 if p.is_file() and p.suffix in TEXT_SUFFIXES and not {"node_modules", "chrome"} & set(p.relative_to(base).parts) and real_home in p.read_bytes()]
        self.assertEqual(leaks, [])
        self.assertFalse((self.home / ".cache" / "puppeteer").exists())
        after = {p: p.stat().st_mtime_ns for p in self.plugin.rglob("*") if p.is_file()}
        self.assertEqual(before, after, "入れたプラグインの中に書いた")
        sys.stderr.write("\nFRESH-E2E " + " ".join(sorted(p.name for p in made.iterdir())) + "\n")


if __name__ == "__main__":
    unittest.main()

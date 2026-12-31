"""一覧のデッキのカードに、`meta.kind` があるときだけ種類の札が出る。

`QUICK_SLIDE_OPEN_SLIDE_E2E=1` のときだけ走る（ネットワーク・Node・Chrome が要る）。使い捨ての HOME・置き場・
npm のキャッシュに、標準の入口（`quick_slide_setup.py --setup --open-slide` → `slide.py open-slide`）で入れる。

`QUICK_SLIDE_SHOTS=<フォルダ>` があれば、一覧の画像を残す。
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import REPO
from live import browser

SCRIPTS = REPO / "skills" / "quick-slide" / "scripts"
# (デッキの id, 題, theme, kind)
DECKS = (("kind-themed", "架空の町の案内", "paper", "image"),
         ("kind-plain", "架空の商品の紹介", None, "image"),
         ("no-kind", "架空の会の記録", "paper", None))
# 題の行に並ぶ札（リンクでない span）の、文字と見た目の大文字化
CARDS = """Object.fromEntries(Array.from(document.querySelectorAll('h3')).map((h) => {
  const row = h.closest('a').parentElement;
  return [h.textContent, Array.from(row.querySelectorAll(':scope > span'))
    .map((el) => [el.textContent, getComputedStyle(el).textTransform])];
}))"""


def deck_source(title: str, theme: str | None, kind: str | None) -> str:
    meta = [f"title: '{title}'"]
    if theme:
        meta.append(f"theme: '{theme}'")
    if kind:
        meta.append(f"kind: '{kind}'")
    return f"""import type {{ Page, SlideMeta }} from '@open-slide/core';

const Cover: Page = () => (
  <div style={{{{ width: '100%', height: '100%', display: 'grid', placeItems: 'center', background: '#fff', color: '#111', fontSize: 96 }}}}>
    {title}
  </div>
);

export const meta: SlideMeta = {{ {', '.join(meta)} }};

export default [Cover] satisfies Page[];
"""


@unittest.skipUnless(os.environ.get("QUICK_SLIDE_OPEN_SLIDE_E2E") == "1",
                     "QUICK_SLIDE_OPEN_SLIDE_E2E=1 のときだけ（ネットワーク・Node・Chrome を使う）")
class CardKindTests(unittest.TestCase):
    def test_badge_is_shown_only_for_decks_with_kind(self) -> None:
        if not browser.available():
            self.skipTest("Chrome が無い環境")
        tmp = Path(tempfile.mkdtemp(prefix="qs-kind-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "home").mkdir()
        env = {**os.environ, "HOME": str(tmp / "home"), "USERPROFILE": str(tmp / "home"),
               "QUICK_SLIDE_HOME": str(tmp / "qs"), "npm_config_cache": str(tmp / "npm-cache"),
               "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}

        def run(script: str, *args: str) -> None:
            r = subprocess.run([sys.executable, str(SCRIPTS / script), *args], env=env, stdin=subprocess.DEVNULL,
                               capture_output=True, encoding="utf-8", errors="replace", timeout=900)
            self.assertEqual(r.returncode, 0, f"{script} {args}: {r.stdout[-2000:]}\n{r.stderr[-2000:]}")

        run("quick_slide_setup.py", "--setup", "--open-slide")
        slides = tmp / "qs" / "open-slide" / "workspace" / "slides"
        for deck, title, theme, kind in DECKS:
            (slides / deck).mkdir(parents=True)
            (slides / deck / "index.tsx").write_text(deck_source(title, theme, kind), encoding="utf-8")

        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.addCleanup(run, "slide.py", "open-slide", "--stop")
        run("slide.py", "open-slide", "--no-open", "--port", str(port))

        chrome = browser.Browser(width=1440, height=900)
        self.addCleanup(chrome.close)
        page = chrome.open("about:blank")
        page.call("Page.navigate", {"url": f"http://localhost:{port}/"})
        titles = json.dumps([title for _, title, _, _ in DECKS], ensure_ascii=False)
        # 題はモジュールを読み込むまでデッキの id が出るので、題がそろうのを待つ
        ready = f"{titles}.every((t) => Array.from(document.querySelectorAll('h3')).some((h) => h.textContent === t))"

        def wait() -> None:
            deadline = time.monotonic() + 90
            while True:
                try:
                    page.until(ready, seconds=90, what="3 つのデッキの題が出ること")
                    return
                except RuntimeError:      # 初回の依存の最適化で画面が読み直す間は、評価そのものが失敗する
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.5)

        wait()
        time.sleep(1.0)     # 読み直しが後から来る場合に備える
        wait()
        cards = page.eval(CARDS)
        for _, title, _, kind in DECKS:
            self.assertEqual(cards[title], [[kind, "uppercase"]] if kind else [], title)
        folder = os.environ.get("QUICK_SLIDE_SHOTS")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            data = page.call("Page.captureScreenshot", {"format": "png"})["data"]
            (Path(folder) / "home-card-kind.png").write_bytes(base64.b64decode(data))
        page.raise_if_broken()


if __name__ == "__main__":
    unittest.main()

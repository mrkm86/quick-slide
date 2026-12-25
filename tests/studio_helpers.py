"""言葉で直す画面（studio）の試験の道具。書き手（claude・codex）は偽物で、描くのと検査は本物の芯と本物の Chrome。"""

from __future__ import annotations

import http.client
import json
import os
import re
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import runnable, temp_dir


from quick_slide.studio.desk import Desk
from quick_slide.studio.server import serve

from slidecore import browser as core_browser

PAGES = {
    "cover": '<section data-role="cover"><h1>窓口を、<br>ひとつにする</h1><p>来年度の案</p></section>',
    "plan": '<section><h2>受付の手順は 3 つに減らせる</h2><ul><li>名前を<em>聞く</em></li><li>札を渡す</li><li>席へ案内する</li></ul></section>',
    "end": "<section><h2>来月から新しい窓口で始めることを決める</h2><ul><li>場所を決める</li><li>人を決める</li></ul></section>",
}
WIDE = '<section><h2>来月から新しい窓口で始めることを決める</h2><p style="position:absolute;left:1700px;white-space:nowrap">場所を決めてから、当番の人を決める</p></section>\n'


def make(work: Path, name: str = "desk", **more) -> Path:
    root = work / name
    (root / "pages").mkdir(parents=True)
    for k, v in PAGES.items():
        (root / "pages" / f"{k}.html").write_text(v + "\n", encoding="utf-8", newline="\n")
    raw = {"title": "窓口をひとつに", "pages": [{"id": k, "title": "", "file": f"pages/{k}.html"} for k in PAGES], **more}
    for p in raw["pages"]:
        p["title"] = {"cover": "窓口を、ひとつにする", "plan": "受付の手順は 3 つに減らせる", "end": "来月から新しい窓口で始めることを決める"}[p["id"]]
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return root


def files(root: Path) -> dict[str, bytes]:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file() and not {"out", ".slide"} & set(f.relative_to(root).parts)}


class Pen:
    """偽の書き手。頼まれた指示文を覚えておき、渡した関数か答えの並びで返す。"""

    def __init__(self, answers) -> None:
        self.answers, self.asked, self.lock = answers, [], threading.Lock()

    def __call__(self, prompt: str) -> dict:
        with self.lock:
            self.asked.append(prompt)
            got = self.answers(prompt) if callable(self.answers) else self.answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return got


def one(*ops, title: str = "短くする") -> dict:
    return {"options": [{"title": title, "ops": list(ops)}]}


class StudioCase(unittest.TestCase):
    """作業フォルダと、画面の係を 1 つ。描く道具が無い機械では skip。"""

    def setUp(self) -> None:
        found = core_browser.report()
        lack = [k for k in ("node", "node_modules", "chrome") if not found[k]["ok"]]
        if lack:
            self.skipTest(f"{'・'.join(lack)} が無い")
        env = {k: v for k, v in core_browser.child_env().items() if k.startswith("HTML_SLIDE_")}
        self.tmp = temp_dir(self)
        env |= {"QUICK_SLIDE_HOME": str(self.tmp / "home"), "SLIDE_CACHE": str(self.tmp / "cache")}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        self.work = self.tmp / "work"
        self.work.mkdir()

    def painter(self) -> str:
        """注文どおりの大きさの、模様だけの絵を描くコマンド。描いた回数は paint.log の行の数。"""
        f = self.tmp / "paint.py"
        f.write_text("#!/usr/bin/env python3\nimport json, os, sys\nfrom pathlib import Path\nfrom PIL import Image\na = json.load(sys.stdin)\n"
                     f"open({str(self.tmp / 'paint.log')!r}, 'a', encoding='utf-8').write(json.dumps(a['text']) + '\\n')\n"
                     "Image.effect_noise((1920, 1080), 90).convert('RGB').save(a['out'], 'PNG')\n", encoding="utf-8")
        f.chmod(0o755)
        return runnable(f)

    def painted(self) -> list[str]:
        f = self.tmp / "paint.log"
        return [json.loads(t) for t in f.read_text(encoding="utf-8").splitlines()] if f.is_file() else []

    def desk(self, answers=(), hand: str = "hand") -> Desk:
        d = Desk(self.work, "none", hand)
        self.addCleanup(self.shut, d)
        d.writer.ask = self.pen = Pen(answers if callable(answers) else list(answers))
        self.idle(d)
        return d

    def shut(self, d: Desk) -> None:
        d.close()
        for t in d.threads:
            t.join(60)

    def idle(self, d: Desk, told: int | None = None, seconds: float = 120) -> dict:
        """片付くまで待つ。told を渡せば、その数の答えが出るまで。"""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            s = d.state()
            settled = s["deck"] is None or s["deck"].get("wrong") or all(p["checked"] for p in s["deck"]["pages"])
            if not s["busy"] and not s["waiting"] and (len(s["told"]) >= told if told is not None else settled):
                return s
            time.sleep(0.1)
        self.fail(f"片付かない: {d.state()['told'][-3:]} {d.line}")

    def say(self, d: Desk, text: str) -> dict:
        """頼んで、その答え（{asked, said, ok}）を返す。"""
        n = len(d.told)
        d.told = d.told[-4:]
        n = len(d.told)
        d.ask("say", text=text)
        self.idle(d, n + 1)
        return d.told[-1]

    def serve(self, d: Desk) -> str:
        srv = serve(d, 0)
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        t.start()
        self.addCleanup(lambda: (d.close(), srv.shutdown(), srv.server_close(), t.join(10)))
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def hit(self, url: str, method: str, path: str, body=None, **headers) -> tuple[int, dict, bytes]:
        host = url.removeprefix("http://")
        c = http.client.HTTPConnection(host, timeout=30)
        self.addCleanup(c.close)
        send = {"Content-Type": "application/json", "X-Slide": "1", **{k.replace("_", "-"): v for k, v in headers.items()}}
        c.request(method, path, body=json.dumps(body) if isinstance(body, dict) else body, headers={k: v for k, v in send.items() if v is not None})
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read()


def page_no(prompt: str) -> int:
    """「n ページ目」を書く・直す指示文の、n。"""
    return int(re.search(r"# 資料「.*?」の (\d+) ページ目|^## (\d+) ページ目", prompt, re.M).group(1) or re.search(r"^## (\d+) ページ目", prompt, re.M).group(1))

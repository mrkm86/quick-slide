"""`slide.py export-open-slide` の本物の通し（任意。`QUICK_SLIDE_FRESH_E2E=1` のときだけ）。

`@open-slide/core` 2.6.0 を npm で入れ、Quick Slide の導入で puppeteer-core と Chrome を使い捨ての置き場に入れて、
架空の 4 ページのデッキを 3 形式に書き出し、中身を読む。画面での直し（ノート・並び）も、裏のブラウザから行う。
中身を読むのに、pdfinfo・pdftotext・pdftoppm（Poppler）と LibreOffice が要る（無ければ失敗にする）。

`QUICK_SLIDE_E2E_KEEP=<フォルダ>` を渡すと、出た PDF と PPTX をそこに写す。
"""

from __future__ import annotations

import json
import os
import posixpath
import shutil
import socket
import subprocess
import sys
import time
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from helpers import REPO, runnable, temp_dir

sys.path.insert(0, str(REPO / "core"))
from slidecore import oscompat  # noqa: E402

SLIDE = REPO / "skills" / "quick-slide" / "scripts" / "slide.py"
SETUP = REPO / "skills" / "quick-slide" / "scripts" / "quick_slide_setup.py"
CORE = "@open-slide/core@2.6.0"
NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
EDITED_NOTE = "画面で直した二ばんめの覚え書き"
# ページごとの地の色（上の端の中ほどで見分ける）と、ノート
PAGES = {"A": ((180, 40, 40), "表紙の覚え書き"), "B": ((235, 245, 255), "二ばんめの覚え書き"),
         "C": ((30, 90, 170), "三ばんめの覚え書き"), "D": ((240, 255, 235), "四ばんめの覚え書き")}
WORDS = {"B": "朝の窓口はひとつにまとめます", "D": "昼の棚は色で見分けます"}
CORNERS = ((255, 230, 0), (0, 200, 90), (0, 190, 220), (220, 0, 200))     # 左上・右上・左下・右下


def picture(path: Path, color: tuple[int, int, int]) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1920, 1080), color)
    draw = ImageDraw.Draw(im)
    for c, (x, y) in zip(CORNERS, ((0, 0), (1840, 0), (0, 1000), (1840, 1000))):
        draw.rectangle((x, y, x + 79, y + 79), fill=c)
    draw.rectangle((660, 440, 1260, 640), fill=(255, 255, 255))
    im.save(path)


def deck_source() -> str:
    def image(name: str, file: str) -> str:
        return (f"const {name}: Page = () => <img src={{{file}}} alt=\"{name}\" "
                "style={{ width: '100%', height: '100%', objectFit: 'cover' }} />;\n")

    def text(name: str) -> str:
        color = "rgb(%d,%d,%d)" % PAGES[name][0]
        return f"""const {name}: Page = () => (
  <div style={{{{ width: '100%', height: '100%', background: '{color}', color: '#111', padding: 160, fontSize: 44 }}}}>
    <h1 style={{{{ fontSize: 72, margin: 0 }}}}>{WORDS[name]}</h1>
    <p>これは架空の資料の本文です。長めの日本語の段落が、枠の中で折り返されます。</p>
    <div style={{{{ boxShadow: '0 12px 32px rgba(0,0,0,.3)', background: '#fff', padding: 24 }}}}>影のある箱</div>
    <div style={{{{ background: 'linear-gradient(90deg,#ffd36b,#ff8a8a)', padding: 24, marginTop: 24 }}}}>色が移る箱</div>
    <table style={{{{ borderCollapse: 'collapse', marginTop: 24 }}}}>
      <tbody><tr><td style={{{{ border: '2px solid #333', padding: 12 }}}}>品目</td><td style={{{{ border: '2px solid #333', padding: 12 }}}}>数</td></tr></tbody>
    </table>
  </div>
);
"""

    notes = "".join(f"  '{PAGES[n][1]}',\n" for n in "ABCD")
    return ("import type { Page } from '@open-slide/core';\nimport one from './assets/one.png';\n"
            "import three from './assets/three.png';\n\n" + image("A", "one") + text("B") + image("C", "three") + text("D")
            + f"\nexport const notes: (string | undefined)[] = [\n{notes}];\n\nexport default [A, B, C, D] satisfies Page[];\n")


@unittest.skipUnless(os.environ.get("QUICK_SLIDE_FRESH_E2E") == "1", "QUICK_SLIDE_FRESH_E2E=1 のときだけ（ネットワークを使う）")
@unittest.skipIf(os.name == "nt", "Windows では未確認（写しのリンクと子プロセスの停止は次の Issue で通す）")
class OpenSlideExportEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = temp_dir(self, "qs-open-slide-e2e-")
        for name in ("home", "ws", "tmp", "out", "lo"):
            (self.tmp / name).mkdir()
        for name in ("node", "npm", "pdfinfo", "pdftotext", "pdftoppm"):
            self.assertIsNotNone(shutil.which(name), f"{name} が無い")
        self.soffice = shutil.which("soffice") or shutil.which("libreoffice")
        self.assertIsNotNone(self.soffice, "LibreOffice（soffice）が無い")
        home = self.tmp / "home"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("HTML_SLIDE_", "SLIDE_", "XDG_"))}
        self.env.update(HOME=str(home), USERPROFILE=str(home), TMPDIR=str(self.tmp / "tmp"),
                        QUICK_SLIDE_HOME=str(home / ".quick-slide"), npm_config_cache=str(self.tmp / "npm"),
                        CODEX_HOME=str(self.tmp / "codex"), QUICK_SLIDE_CLI_DIRS="")
        refuse = runnable(REPO / "tests" / "fakes" / "refuse.py")          # 本物の codex は呼ばせない
        self.env.update(SLIDE_CODEX=refuse, HTML_SLIDE_CODEX=refuse, IMAGE_SLIDE_CODEX=refuse)
        self.ws = self.tmp / "ws"

    def run_cmd(self, cmd: list, *, cwd: Path | None = None, timeout: float = 900, env: dict | None = None) -> str:
        # 時間切れでは、node が Chrome を閉じる暇を作ってから止める（docs/adr/0068）
        r = oscompat.run_group([str(c) for c in cmd], cwd=str(cwd or self.tmp), env=env or self.env, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, encoding="utf-8", timeout=timeout)
        self.assertEqual(r.returncode, 0, f"{cmd}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
        return r.stdout

    def make_workspace(self) -> Path:
        (self.ws / "package.json").write_text(json.dumps({"private": True, "type": "module",
                                                           "dependencies": {"@open-slide/core": "2.6.0"}}), encoding="utf-8")
        (self.ws / "open-slide.config.ts").write_text(
            "import type { OpenSlideConfig } from '@open-slide/core';\n\n"
            "const config: OpenSlideConfig = { build: { allowHtmlDownload: false } };\n\nexport default config;\n", encoding="utf-8")
        deck = self.ws / "slides" / "demo"
        (deck / "assets").mkdir(parents=True)
        picture(deck / "assets" / "one.png", PAGES["A"][0])
        picture(deck / "assets" / "three.png", PAGES["C"][0])
        (deck / "index.tsx").write_text(deck_source(), encoding="utf-8")
        self.run_cmd(["npm", "install", "--no-audit", "--no-fund", CORE], cwd=self.ws)
        return deck / "index.tsx"

    def state(self) -> Path:
        """開いている画面の代わりの状態ファイル。"""
        folder = self.ws / "node_modules" / ".open-slide"
        folder.mkdir(exist_ok=True)
        (folder / "server.json").write_bytes(b'{"port": 1, "sentinel": "server"}\n')
        (folder / "current.json").write_bytes(b'{"sentinel": "current"}\n')
        return folder

    def snapshot(self) -> dict:
        files = [p for p in self.ws.rglob("*") if p.is_file() and "node_modules" not in p.relative_to(self.ws).parts]
        files += [p for p in (self.ws / "node_modules" / ".open-slide").rglob("*") if p.is_file()]
        return {str(p.relative_to(self.ws)): p.read_bytes() for p in files}

    def export(self, out: Path, *extra: str) -> None:
        self.state()
        before = self.snapshot()
        cache = (self.ws / "node_modules" / ".vite").exists()
        started = time.monotonic()
        said = self.run_cmd([sys.executable, SLIDE, "export-open-slide", "--workspace", self.ws, "--deck", "demo", "--out", out, *extra])
        print(f"\n書き出し {time.monotonic() - started:.1f} 秒: {said}", file=sys.stderr)
        self.assertEqual(self.snapshot(), before, "元の作業場所が変わった")
        self.assertEqual((self.ws / "node_modules" / ".vite").exists(), cache, "元の作業場所に Vite のキャッシュができた")

    def edit_on_screen(self, index: Path) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        info = self.ws / "node_modules" / ".open-slide" / "server.json"
        info.unlink(missing_ok=True)
        with open(self.tmp / "dev.log", "wb") as log:
            server = oscompat.popen_group(["node", "node_modules/@open-slide/core/bin.js", "dev", "-p", str(port)], cwd=self.ws,
                                          env=self.env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(300):
                if info.is_file():
                    break
                self.assertIsNone(server.poll(), (self.tmp / "dev.log").read_text(encoding="utf-8"))
                time.sleep(0.1)
            port = json.loads(info.read_text(encoding="utf-8"))["port"]
            sys.path.insert(0, str(REPO / "core"))
            from slidecore import browser
            found = json.loads(self.run_cmd([sys.executable, browser.__file__]))
            env = {**self.env, "HTML_SLIDE_NODE_MODULES": found["node_modules"]["path"], "HTML_SLIDE_CHROME": found["chrome"]["path"]}
            said = self.run_cmd(["node", REPO / "tests" / "live" / "open_slide_edit.mjs", f"http://localhost:{port}/s/demo", index,
                                 EDITED_NOTE], env=env, timeout=180)
            self.assertIn("after=A,C,D,B", said)
        finally:
            self.assertTrue(oscompat.stop_group(server))

    # --- 中身を読む ---------------------------------------------------------------------

    def page_of(self, rgb) -> str:
        name, (color, _) = min(PAGES.items(), key=lambda kv: sum((a - b) ** 2 for a, b in zip(kv[1][0], rgb)))
        self.assertLess(max(abs(a - b) for a, b in zip(color, rgb)), 14, f"どのページの地でもない色: {rgb}")
        return name

    def rasters(self, pdf: Path, tag: str) -> list:
        from PIL import Image
        base = self.tmp / "lo" / tag
        self.run_cmd(["pdftoppm", "-r", "48", "-png", pdf, base])
        return [Image.open(p).convert("RGB") for p in sorted(base.parent.glob(f"{tag}-*.png"))]

    def check_rasters(self, images: list, order: str) -> None:
        self.assertEqual("".join(self.page_of(im.getpixel((im.width // 2, im.height // 16))) for im in images), order)
        for name, im in zip(order, images):
            if name in "AC":                 # 画像のページは、四隅の目印まで欠けない
                w, h = im.size
                for want, at in zip(CORNERS, ((10, 10), (w - 11, 10), (10, h - 11), (w - 11, h - 11))):
                    self.assertLess(max(abs(a - b) for a, b in zip(want, im.getpixel(at))), 30, f"{name} の隅が欠けた")

    def check_pdf(self, pdf: Path, order: str, tag: str) -> None:
        info = self.run_cmd(["pdfinfo", pdf])
        self.assertRegex(info, r"Pages:\s+4\b")
        self.assertRegex(info, r"Page size:\s+1440(\.0+)? x 810(\.0+)? pts")
        for i, name in enumerate(order, 1):
            text = "".join(self.run_cmd(["pdftotext", "-layout", "-f", str(i), "-l", str(i), pdf, "-"]).split())
            for other, words in WORDS.items():
                (self.assertIn if other == name else self.assertNotIn)(words, text, f"{i} ページ目")
            for _, note in PAGES.values():
                self.assertNotIn(note, text, "PDF にノートが入った")
        self.check_rasters(self.rasters(pdf, tag), order)

    def check_pptx(self, pptx: Path, order: str, notes: dict, editable: bool, tag: str) -> None:
        from io import BytesIO

        from PIL import Image
        with zipfile.ZipFile(pptx) as z:
            def rels(part: str) -> dict:
                folder, name = posixpath.split(part)
                root = ET.fromstring(z.read(f"{folder}/_rels/{name}.rels"))
                return {r.get("Id"): (r.get("Type").rsplit("/", 1)[1], posixpath.normpath(posixpath.join(folder, r.get("Target"))).lstrip("/"))
                        for r in root}

            def words(part: str) -> str:
                return "".join(t.text or "" for t in ET.fromstring(z.read(part)).iter(f"{{{NS['a']}}}t"))

            deck = ET.fromstring(z.read("ppt/presentation.xml"))
            size = deck.find("p:sldSz", NS)
            self.assertEqual((int(size.get("cx")), int(size.get("cy"))), (12192000, 6858000))
            links = rels("ppt/presentation.xml")
            slides = [links[s.get(f"{{{NS['r']}}}id")][1] for s in deck.find("p:sldIdLst", NS)]
            self.assertEqual(len(slides), 4)
            for name, part in zip(order, slides):
                mine = rels(part)
                note = next(to for kind, to in mine.values() if kind == "notesSlide")
                self.assertIn(notes[name], words(note), f"{name} のノート")
                media = [to for kind, to in mine.values() if kind == "image"]
                if not editable or name in "AC":
                    self.assertEqual(len(media), 1, f"{name} の画像")
                    im = Image.open(BytesIO(z.read(media[0]))).convert("RGB")
                    self.assertEqual(self.page_of(im.getpixel((im.width // 2, im.height // 16))), name)
                if editable and name in WORDS:
                    self.assertIn(WORDS[name], "".join(words(part).split()), f"{name} が本物の文字でない")
        self.run_cmd([self.soffice, f"-env:UserInstallation={(self.tmp / 'lo' / 'profile').as_uri()}", "--headless",
                      "--convert-to", "pdf", "--outdir", self.tmp / "lo" / tag, pptx])
        self.check_rasters(self.rasters(self.tmp / "lo" / tag / (pptx.stem + ".pdf"), f"{tag}-lo"), order)

    def check_all(self, out: Path, order: str, notes: dict, tag: str) -> None:
        self.check_pdf(out / "demo.pdf", order, f"{tag}-pdf")
        self.check_pptx(out / "demo.pptx", order, notes, True, f"{tag}-pptx")
        self.check_pptx(out / "demo.image.pptx", order, notes, False, f"{tag}-image")

    def test_export_three_formats_and_reflect_screen_edits(self) -> None:
        index = self.make_workspace()
        self.run_cmd([sys.executable, SETUP, "--setup", "--yes"])
        notes = {name: note for name, (_, note) in PAGES.items()}
        first, second, single = self.tmp / "out" / "first", self.tmp / "out" / "second", self.tmp / "out" / "single"
        try:
            self.export(first)
            self.check_all(first, "ABCD", notes, "first")
            self.export(single, "--format", "pdf")
            self.assertEqual([p.name for p in single.iterdir()], ["demo.pdf"])
            self.edit_on_screen(index)
            self.export(second)
            self.check_all(second, "ACDB", {**notes, "B": EDITED_NOTE}, "second")
        finally:
            keep = os.environ.get("QUICK_SLIDE_E2E_KEEP")
            if keep and (self.tmp / "out").is_dir():
                shutil.copytree(self.tmp / "out", keep, dirs_exist_ok=True)


if __name__ == "__main__":
    unittest.main()

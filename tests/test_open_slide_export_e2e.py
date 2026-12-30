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
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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


# 架空の書体名。どの機体にも入っていないので、取り損ねると代わりの書体になり、字の幅が変わる
FICTION = "Qs Fiction"
ASSET = "Qs Asset"
LINE = "Harbor minimum illumination 0123456789"
LATE_LINE = "ĄĘŁŃŚŹŻŐŰŘ ĄĘŁŃŚŹŻŐŰŘ"     # U+0100-01FF。最後のページだけが、太さ 700 で使う


class FontOrigin(ThreadingHTTPServer):
    """外の Web フォントの配信元の代わり。/fonts.css は細かく分けた @font-face、/hang… は返事をしない（/stuck.css の書体のファイルもそこを指す）。"""

    daemon_threads = True

    def __init__(self, font: bytes, ext: bytes) -> None:
        super().__init__(("127.0.0.1", 0), FontHandler)
        self.font, self.ext = font, ext
        self.big = padded_woff2(font, 22 * 1024 * 1024)       # Chrome は 1 個が大きすぎると読まないので、3 個で超える
        self.reports: list[str] = []
        self.release = threading.Event()
        rules = []
        for weight in (400, 700):
            for i in range(254):             # 使うのは最初の 1 面（U+0-FF）だけ
                rules.append(f"@font-face{{font-family:'{FICTION}';font-weight:{weight};"
                             f"src:url(/f/{weight}-{i}.woff2) format('woff2');unicode-range:U+{i * 256:X}-{i * 256 + 255:X};}}")
        self.css = "\n".join(rules).encode()
        self.url = f"http://127.0.0.1:{self.server_address[1]}"


class FontHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.startswith("/hang"):
            self.server.release.wait(120)
            return
        if self.path.startswith("/report?"):
            self.server.reports.append(self.path.split("?", 1)[1])
            body, kind = b"ok", "text/plain"
        elif self.path == "/slow.woff2":            # 使い始めてから、書き出しが終わるより後に届く
            self.server.release.wait(5)
            body, kind = self.server.font, "font/woff2"
        elif self.path.startswith("/big.woff2"):
            body, kind = self.server.big, "font/woff2"
        elif self.path == "/stuck.css":
            body, kind = f"@font-face{{font-family:'{FICTION}';src:url(/hang.woff2)}}".encode(), "text/css"
        else:
            ext = self.path.endswith("-1.woff2")
            body, kind = ((self.server.css, "text/css") if self.path == "/fonts.css"
                          else (self.server.ext if ext else self.server.font, "font/woff2"))
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "max-age=600")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def padded_woff2(font: bytes, size: int) -> bytes:
    """中身は同じで大きい WOFF2。末尾の私用データ（private data block）で size バイト以上にする。"""
    head = bytearray(font + b"\0" * (-len(font) % 4))
    head[40:48] = len(head).to_bytes(4, "big") + size.to_bytes(4, "big")      # privOffset・privLength
    head[8:12] = (len(head) + size).to_bytes(4, "big")                        # length
    head[16:20] = head[8:12]                                                  # totalSfntSize。length より小さいと読まれない
    return bytes(head) + b"\0" * size


def font_page(name: str, body: str, effect: str = "") -> str:
    return (f"const {name}: Page = () => {{\n{effect}  return (\n  <div style={{{{ width: '100%', height: '100%', background: '#fff', "
            f"color: '#000', padding: 100, fontSize: 80 }}}}>\n    {{FONT}}\n{body}  </div>\n  );\n}};\n")


def row(family: str, text: str, style: str = "") -> str:
    return f"    <div style={{{{ fontFamily: \"'{family}'\", marginBottom: 100, width: 'max-content'{style} }}}}>{text}</div>\n"


def font_source(css: str, pages: list) -> str:
    """外の CSS を @import する <style> と、assets/ の大きさの決まった 1 個を書く <style> を、各ページが持つデッキ。"""
    return ("import type { Page } from '@open-slide/core';\nimport { useEffect, useRef, useState } from 'react';\n"
            "import asset from './assets/asset.woff2';\n\n"
            f"const FONT = <style>{{`@import url('{css}');\n@font-face{{font-family:'{ASSET}';src:url(${{asset}})}}`}}</style>;\n\n"
            + "".join(pages) + f"export default [{', '.join(f'P{i + 1}' for i in range(len(pages)))}] satisfies Page[];\n")


def font_deck(css: str) -> str:
    plain = row(FICTION, LINE) + row(ASSET, LINE)
    pages = [font_page(f"P{i}", plain) for i in range(1, 5)]
    bold = ", fontWeight: 700"
    # 5 ページ目だけが別の unicode-range と太さ。filter のある行は、編集できる PPTX でも画像になる
    pages.append(font_page("P5", row(FICTION, LATE_LINE, bold) + row(ASSET, LINE) + row(FICTION, LATE_LINE, bold + ", filter: 'blur(0px)'")))
    return font_source(css, pages)


def own_fetch_deck(origin: str) -> str:
    """デッキ自身が、書き出しの対象と同じ CSS を文字列と Request で取り、長さを配信元に知らせる。"""
    url = f"{origin}/fonts.css"
    effect = (f"  useEffect(() => {{\n    for (const [how, input] of [['text', '{url}'], ['request', new Request('{url}')]] as const)\n"
              f"      fetch(input).then((r) => r.text()).then((t) => fetch(`{origin}/report?${{how}}=${{t.length}}`));\n  }}, []);\n")
    return font_source(url, [font_page("P1", row(FICTION, LINE), effect)])


def late_deck(css: str, families: list, when: str, extra: str = "") -> str:
    """書き出しの画像化の中でだけ、when が真になってから、families の行を足すデッキ。"""
    effect = ("  const at = useRef<HTMLSpanElement>(null);\n  const [late, setLate] = useState(false);\n"
              "  useEffect(() => {\n    if (!at.current?.closest('.os-pptx-capture')) return;\n"
              f"    const timer = setInterval(() => {{ if ({when}) {{ setLate(true); clearInterval(timer); }} }}, 1);\n"
              "    return () => clearInterval(timer);\n  }, []);\n")
    lines = "".join(f"<div style={{{{ fontFamily: \"'{family}'\", fontWeight: 700 }}}}>{LATE_LINE}</div>" for family in families)
    body = (row(FICTION, LINE) + "    <span ref={at} />\n" + (f"    <style>{{`{extra}`}}</style>\n" if extra else "")
            + f"    {{late && <div>{lines}</div>}}\n")
    return font_source(css, [*[font_page(f"P{i}", row(FICTION, LINE)) for i in range(1, 12)], font_page("P12", body, effect)])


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
        r = subprocess.run([str(c) for c in cmd], cwd=str(cwd or self.tmp), env=env or self.env, stdin=subprocess.DEVNULL,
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

    def export_offline(self, out: Path) -> None:
        """外の名前が 1 つも引けない Chrome でも、Web フォントの無いデッキは 3 形式が出る。"""
        sys.path.insert(0, str(REPO / "core"))
        from slidecore import browser
        chrome = json.loads(self.run_cmd([sys.executable, browser.__file__]))["chrome"]["path"]
        wrapper = self.tmp / "offline-chrome"
        wrapper.write_text(f'#!/bin/sh\nexec "{chrome}" --host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE localhost, '
                           'EXCLUDE 127.0.0.1" "$@"\n', encoding="utf-8")
        wrapper.chmod(0o755)
        self.run_cmd([sys.executable, SLIDE, "export-open-slide", "--workspace", self.ws, "--deck", "demo", "--out", out],
                     env={**self.env, "HTML_SLIDE_CHROME": str(wrapper)})
        self.assertEqual(len(list(out.iterdir())), 3)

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

    def ink(self, image) -> list:
        """白地の上の、行ごとの字の左端と右端（幅に対する比）。"""
        from PIL import ImageOps
        dark = ImageOps.invert(image.convert("L")).point(lambda v: 255 if v > 128 else 0)
        inked = [dark.crop((0, y, image.width, y + 1)).getbbox() for y in range(image.height)]
        rows, blank = [], image.height
        for box in inked:
            if box is None:
                blank += 1
                continue
            if blank > image.height // 20:          # 行の間（アクセント記号と字の間より広い）
                rows.append([box[0], box[2]])
            else:
                rows[-1] = [min(rows[-1][0], box[0]), max(rows[-1][1], box[2])]
            blank = 0
        self.assertTrue(rows, "字が無い")
        return [[left / image.width, right / image.width] for left, right in rows]

    def assert_same_width(self, want: list, got: list, what: str) -> None:
        self.assertEqual(len(got), len(want), f"{what}: 行の数が違う")
        for w, g in zip(want, got):
            for a, b in zip(w, g):
                self.assertAlmostEqual(b, a, delta=0.006, msg=f"{what}: 字の幅が違う")

    def check_raster_line(self, pptx: Path, want: list) -> None:
        """編集できる PPTX の 5 ページ目で画像になった行が、指定の書体の幅を持つ。"""
        from io import BytesIO

        from PIL import Image
        with zipfile.ZipFile(pptx) as z:
            slide = ET.fromstring(z.read("ppt/slides/slide5.xml"))
            links = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("ppt/slides/_rels/slide5.xml.rels"))}
            pics = slide.findall(".//p:pic", NS)
            self.assertEqual(len(pics), 1, "5 ページ目の画像になった行")
            target = links[pics[0].find(".//a:blip", NS).get(f"{{{NS['r']}}}embed")]
            image = Image.open(BytesIO(z.read(posixpath.normpath(posixpath.join("ppt/slides", target))))).convert("RGBA")
            x = int(pics[0].find(".//a:xfrm/a:off", NS).get("x"))
            width = int(pics[0].find(".//a:xfrm/a:ext", NS).get("cx"))
        flat = Image.new("RGBA", image.size, "white")
        flat.alpha_composite(image)
        from PIL import ImageOps
        box = ImageOps.invert(flat.convert("L")).point(lambda v: 255 if v > 128 else 0).getbbox()      # 画像は 1 行ぶん
        self.assertIsNotNone(box, "画像の行に字が無い")
        got = [(x + edge / flat.width * width) / 12192000 for edge in (box[0], box[2])]
        self.assert_same_width([want], [got], "編集できる PPTX の画像の行")

    def font_export(self, source: str, out: Path, *extra: str) -> subprocess.CompletedProcess:
        deck = self.ws / "slides" / "fonts"
        (deck / "index.tsx").write_text(source, encoding="utf-8")
        return subprocess.run([sys.executable, str(SLIDE), "export-open-slide", "--workspace", str(self.ws), "--deck", "fonts",
                               "--out", str(out), *extra], cwd=str(self.tmp), env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding="utf-8", timeout=300)

    def test_web_fonts_export_in_time_and_dead_origin_is_refused(self) -> None:
        from io import BytesIO

        from PIL import Image
        self.make_workspace()
        self.run_cmd([sys.executable, SETUP, "--setup", "--yes"])
        files = self.ws / "node_modules" / "@fontsource-variable" / "geist" / "files"
        assets = self.ws / "slides" / "fonts" / "assets"
        assets.mkdir(parents=True)
        shutil.copyfile(files / "geist-latin-wght-normal.woff2", assets / "asset.woff2")
        origin = FontOrigin((files / "geist-latin-wght-normal.woff2").read_bytes(),
                            (files / "geist-latin-ext-wght-normal.woff2").read_bytes())
        threading.Thread(target=origin.serve_forever, daemon=True).start()
        self.addCleanup(origin.server_close)
        self.addCleanup(origin.shutdown)
        self.addCleanup(origin.release.set)

        out = self.tmp / "out" / "fonts"
        started = time.monotonic()
        r = self.font_export(font_deck(f"{origin.url}/fonts.css"), out)
        print(f"\nWeb フォントの書き出し {time.monotonic() - started:.1f} 秒", file=sys.stderr)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["fonts.image.pptx", "fonts.pdf", "fonts.pptx"])
        # PDF は指定の書体で描かれる。画像の PPTX の字が同じ位置に収まれば、代わりの書体ではない
        pdf = self.rasters(out / "fonts.pdf", "fonts-pdf")
        with zipfile.ZipFile(out / "fonts.image.pptx") as z:
            for i, page in enumerate(pdf, 1):
                image = Image.open(BytesIO(z.read(f"ppt/media/image{i}.png"))).convert("RGB")
                self.assert_same_width(self.ink(page), self.ink(image), f"{i} ページ目")
        self.check_raster_line(out / "fonts.pptx", self.ink(pdf[4])[-1])

        r = self.font_export(own_fetch_deck(origin.url), self.tmp / "out" / "own", "--format", "image-pptx")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        length = len(origin.css)
        self.assertEqual(set(origin.reports), {f"text={length}", f"request={length}"}, "デッキ自身の fetch の中身が変わった")

        css = f"{origin.url}/fonts.css"
        bigs = [f"Qs Big{i}" for i in (1, 2, 3)]
        big = "".join(f"@font-face{{font-family:'{name}';font-weight:700;src:url({origin.url}/big.woff2?{i})}}" for i, name in enumerate(bigs))
        slow = "@font-face{font-family:'Qs Slow';font-weight:700;src:url(" + origin.url + "/slow.woff2)}"
        imaging = "document.querySelector<HTMLStyleElement>('style[data-qs-fonts]')?.sheet?.cssRules.length"
        cases = (("inline", late_deck(css, ["Qs Slow"], imaging, slow), "埋め込んでいない"),
                 ("leak", late_deck(css, [FICTION], "document.querySelector<HTMLStyleElement>('style[data-qs-fonts]')?.sheet?.cssRules.length"), "埋め込んでいない"),
                 ("big", late_deck(css, bigs, "true", big), "上限の 64 MB"))
        for name, source, words in cases:
            out = self.tmp / "out" / name
            out.mkdir()
            (out / "fonts.image.pptx").write_bytes(b"old")
            r = self.font_export(source, out, "--format", "image-pptx")
            self.assertEqual(r.returncode, 1, f"{name}: {r.stdout[-2000:]}{r.stderr[-2000:]}")
            self.assertIn(words, r.stdout + r.stderr, name)
            self.assertEqual([(p.name, p.read_bytes()) for p in out.iterdir()], [("fonts.image.pptx", b"old")], name)

        out = self.tmp / "out" / "dead"
        started = time.monotonic()
        out.mkdir()
        old = {name: f"前の {name}".encode() for name in ("fonts.pdf", "fonts.pptx", "fonts.image.pptx")}
        for name, body in old.items():
            (out / name).write_bytes(body)
        r = self.font_export(font_deck(f"{origin.url}/hang.css"), out)
        took = time.monotonic() - started
        print(f"応答しない配信元を断る {took:.1f} 秒: {r.stderr[-600:]}", file=sys.stderr)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        for words in ("/hang.css", "pptx", "image-pptx", "--format pdf"):
            self.assertIn(words, r.stdout + r.stderr)
        self.assertLess(took, 90)
        self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, old, "断ったのに、前の出力が変わった")

        # 断りの文で勧める PDF は、書体のファイルが返らなくても出る（代わりの書体になることは警告する）
        out = self.tmp / "out" / "stuck"
        r = self.font_export(font_deck(f"{origin.url}/stuck.css"), out, "--format", "pdf")
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
        for words in ("警告", "/hang.woff2"):
            self.assertIn(words, r.stdout + r.stderr)
        self.assertEqual([p.name for p in out.iterdir()], ["fonts.pdf"])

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
            self.export_offline(self.tmp / "out" / "offline")
            self.edit_on_screen(index)
            self.export(second)
            self.check_all(second, "ACDB", {**notes, "B": EDITED_NOTE}, "second")
        finally:
            keep = os.environ.get("QUICK_SLIDE_E2E_KEEP")
            if keep and (self.tmp / "out").is_dir():
                shutil.copytree(self.tmp / "out", keep, dirs_exist_ok=True)


if __name__ == "__main__":
    unittest.main()

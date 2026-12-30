"""open-slide の画面が Quick Slide の名前・ロゴ・アイコンで開き、上流へ更新を確かめに行かない（docs/adr/0066）。

`QUICK_SLIDE_OPEN_SLIDE_E2E=1` のときだけ走る（ネットワーク・Node・Chrome が要る）。使い捨ての HOME・置き場・
npm のキャッシュに、標準の入口（`quick_slide_setup.py --setup --open-slide` → `slide.py open-slide`）で入れる。

通信の見方は 2 つ。
- サーバ（Node）: `NODE_OPTIONS=--require` で、localhost 以外への fetch と socket の接続を記録して断つ部品を差す。
  これは Node の JavaScript の経路の観測で、OS 全体の通信の証明ではない
- ブラウザ: DevTools の `Network.requestWillBeSent` で、要求した URL をすべて控える

`QUICK_SLIDE_SHOTS=<フォルダ>` があれば、ホーム（5 言語・明暗）とデッキの画面の画像を残す。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from helpers import REPO, temp_dir
from live import browser

SCRIPTS = REPO / "skills" / "quick-slide" / "scripts"
ICON = REPO / "web" / "assets" / "icon.svg"
PNG = REPO / "web" / "assets" / "favicon.png"
# 上流の favicon.ico・favicon.svg（ロゴも同じ中身）の SHA-256。画面の物がこれと違うことを見る
UPSTREAM_ASSETS = {"a88444edd9d27b16ade07fdae634f44db5d3225db28f804a64684a7df3ec03f5",
                   "761935b363487ac9d3ee164f0fc03d8265f4a2e1935c25325448e7f9d02e3219"}
UPSTREAM_HOSTS = ("registry.npmjs.org", "open-slide.dev")
CREDIT = "Based on open-slide"
NAME = re.compile(r"open[ -]?slide", re.I)
LOCALES = (("en", "English"), ("ja", "日本語"), ("es", "Español"), ("zh-CN", "简体中文"), ("zh-TW", "繁體中文"))
DECK_TITLE = "見本の資料"
DISABLED = {"en": "The agent panel is disabled in the config file.", "ja": "エージェントパネルは設定ファイルで無効化されています。",
            "es": "El panel del agente está desactivado en el archivo de configuración.",
            "zh-CN": "agent 面板已在配置文件中禁用。", "zh-TW": "agent 面板已在設定檔中停用。"}
PICTURE = ('<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="#1d4ed8"/></svg>')
FOLDERS = {"folders": [{"id": "f-0123abcd", "name": "見本のフォルダ", "icon": {"type": "emoji", "value": "📁"}}], "assignments": {}}
DECK = f"""import type {{ Page, SlideMeta }} from '@open-slide/core';
import picture from './assets/picture.svg';

const Cover: Page = () => (
  <div style={{{{ width: '100%', height: '100%', display: 'grid', placeItems: 'center', background: '#fff', color: '#111', fontSize: 96 }}}}>
    <h1 style={{{{ margin: 0, fontSize: 96 }}}}>{DECK_TITLE}</h1>
    <img src={{picture}} alt="" style={{{{ width: 480, height: 270 }}}} />
  </div>
);

export const meta: SlideMeta = {{ title: '{DECK_TITLE}' }};

export default [Cover] satisfies Page[];
"""

PRELOAD = r"""
const fs = require('node:fs');
const net = require('node:net');
const childProcess = require('node:child_process');
const note = (line) => fs.appendFileSync(process.env.QS_NETWORK_LOG, line + '\n');
const local = (host) => ['localhost', '127.0.0.1', '::1', '[::1]', '0.0.0.0', '::'].includes(host);
note(`loaded ${process.pid}`);
const oldFetch = globalThis.fetch;
globalThis.fetch = function (input, init) {
  const url = String((input && input.url) || input);
  if (/^https?:/i.test(url) && !local(new URL(url).hostname)) {
    note(`fetch ${url}`);
    return Promise.reject(new Error('blocked by test'));
  }
  return oldFetch.apply(this, arguments);
};
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0];
  const host = typeof first === 'object' ? first.host : args[1];
  if (typeof host === 'string' && !local(host)) {
    note(`socket ${host}`);
    throw new Error('blocked by test');
  }
  return connect.apply(this, args);
};
for (const name of ['spawn', 'exec', 'execFile', 'spawnSync', 'execSync', 'execFileSync']) {
  const real = childProcess[name];
  childProcess[name] = function (command, ...rest) {
    note(`spawn ${command} ${Array.isArray(rest[0]) ? rest[0].join(' ') : ''}`);
    return real.call(this, command, ...rest);
  };
}
"""

# 画面に見える文字と、見える要素の aria-label・title・alt・placeholder
VISIBLE = r"""(() => {
  const seen = (el) => el.checkVisibility({ checkVisibilityCSS: true });
  const out = [['title', document.title]];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const el = node.parentElement;
    const text = node.textContent.trim();
    if (text && el && !['SCRIPT', 'STYLE'].includes(el.tagName) && seen(el)) out.push(['text', text]);
  }
  for (const el of document.body.querySelectorAll('[aria-label],[title],[alt],[placeholder]')) {
    if (!seen(el)) continue;
    for (const name of ['aria-label', 'title', 'alt', 'placeholder']) {
      const value = el.getAttribute(name);
      if (value) out.push([name, value]);
    }
  }
  return out;
})()"""

# 開く物の一覧。(名前, 画面の場所, 順に押す CSS セレクタ, 開いたことを示す CSS セレクタ, 窓の幅)。
# どれも画面を読み直してから開き、1 つでも開けなければ失敗にする。セレクタは言語に依らない形（アイコンと data 属性）。
# 手順の先頭の文字: なし=左の押下 / "second:"=当てはまる 2 つ目を押す / "context:"=右クリック / "key:"=Ctrl+K / "press:x"=x のキー
WIDE, COMPACT, NARROW = 1440, 900, 560
CARD = "button[aria-haspopup=menu]:not(aside *):has(svg.lucide-ellipsis)"
ASSET_CARD = "button[aria-haspopup=menu]:has(svg.lucide-ellipsis-vertical)"
MENU, ITEMS, DIALOG, LISTBOX = "[role=menu]", "[role=menuitemradio]", "[role=dialog]", "[role=listbox]"


def item(icon: str) -> str:
    return f"[role=menuitem]:has(svg.lucide-{icon})"


NEW_FOLDER = "aside button[title]:has(svg.lucide-plus)"
HOME = (
    ("言語のメニュー", "/", ["button:has(svg.lucide-languages)"], ITEMS, WIDE),
    ("テーマ切り替えのメニュー", "/", ["button[aria-haspopup]:has(svg.lucide-moon)"], ITEMS, WIDE),
    ("コマンドのメニュー", "/", ["key:"], "[cmdk-input]", WIDE),
    ("並び順のメニュー", "/", ["button[aria-haspopup]:has(svg.lucide-clock)"], MENU, WIDE),
    ("カードの操作のメニュー", "/", [CARD], MENU, WIDE),
    ("名前の変更のダイアログ", "/", [CARD, item("pencil")], DIALOG, WIDE),
    ("フォルダへ移動のダイアログ", "/", [CARD, item("folder-input")], DIALOG, WIDE),
    ("資料の削除のダイアログ", "/", [CARD, item("trash-2")], DIALOG, WIDE),
    ("新しいフォルダの入力", "/", [NEW_FOLDER], "aside input", WIDE),
    ("新しいフォルダのアイコン選び", "/", [NEW_FOLDER, "aside div:has(> input) button[aria-haspopup]"], DIALOG, WIDE),
    ("フォルダのアイコン選び", "/", ["aside button[aria-haspopup=dialog]:not(:has(svg))"], DIALOG, WIDE),
    ("フォルダの操作のメニュー", "/", ["aside button[aria-haspopup=menu]:has(svg.lucide-ellipsis)"], MENU, WIDE),
    ("テーマの画面", "/themes", [], "header span:has(> svg.lucide-palette) + h1", WIDE),
    ("アセットの画面", "/assets", [], ASSET_CARD, WIDE),
    ("アセットの使用状況の絞り込み", "/assets", ["[role=combobox]:nth-of-type(1)"], LISTBOX, WIDE),
    ("アセットのファイル形式の絞り込み", "/assets", ["second:[role=combobox]"], LISTBOX, WIDE),
    ("アセットの並べ替えの選択", "/assets", ["[role=combobox]:has(svg.lucide-arrow-up-down)"], LISTBOX, WIDE),
    ("アセットの操作のメニュー", "/assets", [ASSET_CARD], MENU, WIDE),
    ("アセットの確認のダイアログ", "/assets", [ASSET_CARD, item("image")], DIALOG, WIDE),
    ("アセットの名前の変更の入力", "/assets", [ASSET_CARD, item("pencil")], "input:focus", WIDE),
    ("アセットの削除のダイアログ", "/assets", [ASSET_CARD, item("trash-2")], DIALOG, WIDE),
    ("ロゴ検索のダイアログ", "/assets", ["button:not(aside *):has(svg.lucide-search)"], DIALOG, WIDE),
    ("フォント検索のダイアログ", "/assets", ["button:has(svg.lucide-type)"], DIALOG, WIDE),
    ("狭い幅のフォルダの切り替え", "/", ["button[aria-haspopup]:has(svg.lucide-chevron-down):not(:has(svg.lucide-clock))"], MENU, NARROW),
    ("狭い幅の上の帯のメニュー", "/", ["button[aria-haspopup]:has(svg.lucide-menu)"], MENU, NARROW),
)

DECK_PATH = "/s/brand-check"
CANVAS_IMAGE = "main [data-osd-canvas] img"
CANVAS_TEXT = "main [data-osd-canvas] h1"
DECK_SWITCHER = "header button[aria-haspopup=dialog]:has(svg.lucide-chevron-down)"
PRESENTER_ITEMS = (
    ("発表者の画面", "/presenter", [], DECK_SWITCHER, WIDE),
    ("発表者の画面の資料の切り替え", "/presenter", [DECK_SWITCHER], DIALOG, WIDE),
)
INSPECTOR, DESIGN = "aside[data-inspector-ui]", "aside[data-design-ui]"
MORE = "header button[aria-haspopup]:has(svg.lucide-ellipsis)"
DECK_ITEMS = (
    ("共有のメニュー", "", ["header button[aria-haspopup]:has(svg.lucide-share-2)"], MENU, WIDE),
    ("ダウンロードのメニュー", "", ["header button[aria-haspopup]:has(svg.lucide-download)"], MENU, WIDE),
    ("発表のメニュー", "", ["header button[aria-haspopup]:has(svg.lucide-chevron-down)"], MENU, WIDE),
    ("コマンドのメニュー", "", ["key:"], "[cmdk-input]", WIDE),
    ("題の変更の入力", "", ["header button:not([data-slot]):not(:has(svg))"], "header input", WIDE),
    ("デザインの欄", "", ["button[data-design-ui]"], DESIGN, WIDE),
    ("デザインの欄の字体の選択", "", ["button[data-design-ui]", f"{DESIGN} [role=combobox]"], LISTBOX, WIDE),
    ("フォーマットの欄（ページの設定）", "", [], INSPECTOR, WIDE),
    ("文字を選んだ欄", "", [CANVAS_TEXT], f"{INSPECTOR} [role=combobox]", WIDE),
    ("文字の太さの選択", "", [CANVAS_TEXT, f"{INSPECTOR} [role=combobox]"], LISTBOX, WIDE),
    ("発表中のヘルプ", "", ["header button[aria-haspopup]:has(svg.lucide-chevron-down)", item("play"), "press:?"], DIALOG, WIDE),
    ("画像を選んだ欄", "", [CANVAS_IMAGE], f"{INSPECTOR} button:has(svg.lucide-crop)", WIDE),
    ("画像の配置の欄", "", [CANVAS_IMAGE, f"{INSPECTOR} [role=tab]:has(svg.lucide-move)"], f"{INSPECTOR} [role=tab][aria-selected=true]:has(svg.lucide-move)", WIDE),
    ("画像の差し替えのダイアログ", "", [CANVAS_IMAGE, f"{INSPECTOR} button[data-slot=button]:has(svg.lucide-image)"], DIALOG, WIDE),
    ("画像の切り抜きのダイアログ", "", [CANVAS_IMAGE, f"{INSPECTOR} button:has(svg.lucide-crop)"], DIALOG, WIDE),
    ("コメントの操作", "", ["button[data-inspector-mode=comment]"], "button[data-inspector-mode=comment][data-pressed]", WIDE),
    ("閲覧の操作", "", ["button[data-inspector-mode=preview]"], "button[data-inspector-mode=preview][data-pressed]", WIDE),
    ("ノートの欄", "", ["[data-notes-drawer] > button"], "[data-notes-drawer] > button[aria-expanded=true]", WIDE),
    ("ページの一覧", "", ["button:has(> svg.lucide-grid-2x2)"], DIALOG, WIDE),
    ("ページの右クリックのメニュー", "", ["context:aside button[role=button]"], MENU, WIDE),
    ("アセットのタブ", "?view=assets", [], ASSET_CARD, WIDE),
    ("中くらいの幅の、その他の操作", "", [MORE], MENU, COMPACT),
    ("狭い幅の、その他の操作", "", [MORE], MENU, NARROW),
)


def flat_svg(data: bytes) -> str:
    return re.sub(r">\s+<", "><", data.decode("utf-8").replace("'", '"')).strip()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(os.environ.get("QUICK_SLIDE_OPEN_SLIDE_E2E") == "1",
                     "QUICK_SLIDE_OPEN_SLIDE_E2E=1 のときだけ（ネットワーク・Node・Chrome を使う）")
class BrandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not browser.available():
            raise unittest.SkipTest("Chrome が無い環境")
        tmp = Path(tempfile.mkdtemp(prefix="qs-brand-")).resolve()
        cls.addClassCleanup(shutil.rmtree, tmp, ignore_errors=True)
        cls.port = free_port()
        cls.url = f"http://localhost:{cls.port}"
        cls.network = tmp / "network.log"
        cls.npm_log = tmp / "npm.log"
        cls.preload = tmp / "preload.cjs"
        cls.preload.write_text(PRELOAD, encoding="utf-8")
        for name in ("home", "fake-bin"):
            (tmp / name).mkdir()
        cls.env = {**os.environ, "HOME": str(tmp / "home"), "USERPROFILE": str(tmp / "home"),
                   "QUICK_SLIDE_HOME": str(tmp / "qs"), "npm_config_cache": str(tmp / "npm-cache"),
                   "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
        cls.ws = tmp / "qs" / "open-slide" / "workspace"

        cls.run_script("quick_slide_setup.py", "--setup", "--open-slide", env=cls.env)
        deck = cls.ws / "slides" / "brand-check"
        deck.mkdir(parents=True)
        (deck / "index.tsx").write_text(DECK, encoding="utf-8")
        for folder in (deck / "assets", cls.ws / "assets"):
            folder.mkdir(exist_ok=True)
            (folder / "picture.svg").write_text(PICTURE, encoding="utf-8")
        shutil.copytree(deck, deck.with_name("brand-check-2"))   # 発表者の画面の資料の切り替えは、2 つ以上で出る
        (cls.ws / "slides" / ".folders.json").write_text(json.dumps(FOLDERS, ensure_ascii=False), encoding="utf-8")

        # 起こすときの PATH は、node と、呼ばれたら記録する偽の npm だけ（この機体の claude・codex は見せない。
        # 見えると、エージェントの欄が開いたときに上流の部品が SDK を入れに行く）。通信を記録する部品も差す
        fake = tmp / "fake-bin" / "npm"
        fake.write_text(f"#!/bin/sh\necho \"$@\" >> '{cls.npm_log}'\nexit 1\n", encoding="utf-8")
        fake.chmod(0o755)
        (tmp / "fake-bin" / "node").symlink_to(shutil.which("node"))
        cls.served = {**cls.env, "PATH": os.pathsep.join([str(fake.parent), "/usr/bin", "/bin"]), "QUICK_SLIDE_CLI_DIRS": "",
                  "NODE_OPTIONS": f"--require={cls.preload}", "QS_NETWORK_LOG": str(cls.network)}
        cls.addClassCleanup(cls.run_script, "slide.py", "open-slide", "--stop", env=cls.env)
        cls.start()

        cls.chrome = browser.Browser(width=1440, height=900)
        cls.addClassCleanup(cls.chrome.close)
        cls.requests: list[str] = []
        cls.page = cls.chrome.open("about:blank")
        cls.watch(cls.page)

    @classmethod
    def start(cls) -> None:
        cls.run_script("slide.py", "open-slide", "--no-open", "--port", str(cls.port), env=cls.served)

    @staticmethod
    def run_script(script: str, *args: str, env: dict) -> str:
        r = subprocess.run([sys.executable, str(SCRIPTS / script), *args], env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=900)
        if r.returncode:
            raise AssertionError(f"{script} {args}: rc={r.returncode}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
        return r.stdout

    @classmethod
    def watch(cls, page) -> None:
        receive = page.ws.recv

        def recording() -> str:
            raw = receive()
            message = json.loads(raw)
            if message.get("method") == "Network.requestWillBeSent":
                cls.requests.append(message["params"]["request"]["url"])
            return raw

        page.ws.recv = recording
        page.call("Network.enable")

    # --- 画面の操作 ------------------------------------------------------------------------

    def goto(self, path: str, theme: str = "light") -> None:
        page = self.page
        page.goto(self.url + "/")
        page.eval(f"localStorage.setItem('theme', '{theme}')")
        page.goto(self.url + path)
        ready = "!!document.querySelector('aside h1')" if path == "/" else f"document.title === {json.dumps(DECK_TITLE)}"
        page.until(ready, seconds=90, what=f"{path} が描けること")
        time.sleep(1.0)     # 一覧の見本と、初回の依存の最適化による読み直しを待つ
        page.until(ready, seconds=90, what=f"{path} が描けること")

    def click_at(self, expression: str, button: str = "left") -> None:
        """要素の中心を、本物のマウスの操作で押す。"""
        box = self.page.eval(f"(() => {{ const el = {expression}; if (!el) return null; el.scrollIntoView({{block: 'center'}});"
                             " const r = el.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        self.assertIsNotNone(box, expression)
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.page.call("Input.dispatchMouseEvent",
                           {"type": kind, "x": box[0], "y": box[1], "button": button if kind != "mouseMoved" else "none",
                            "clickCount": 1})

    def choose_language(self, locale: str, label: str) -> None:
        self.goto("/")
        self.click_at("document.querySelector('svg.lucide-languages').closest('button')")
        item = ("Array.from(document.querySelectorAll('[role=menuitemradio]'))"
                f".find((el) => el.textContent.trim() === {json.dumps(label)})")
        self.page.until(f"!!{item}", what=f"言語のメニューに {label}")
        self.click_at(item)
        self.page.until(f"localStorage.getItem('open-slide:locale') === '{locale}'", what=f"{locale} に切り替わる")
        time.sleep(0.5)

    def assert_clean(self, where: str) -> list:
        found = self.page.eval(VISIBLE)
        bad = [(kind, text) for kind, text in found if NAME.search(text) and not (kind == "text" and text == CREDIT)]
        self.assertEqual(bad, [], where)
        return found

    def width(self, width: int) -> None:
        self.page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False})

    def forget(self) -> None:
        """開閉の状態（ノート・欄など）が前の操作から残らないように、言語とテーマ以外の保存を消す。"""
        self.page.eval("(() => { sessionStorage.clear(); for (const key of Object.keys(localStorage))"
                       " if (!['theme', 'open-slide:locale'].includes(key)) localStorage.removeItem(key); })()")

    def open_item(self, name: str, path: str, steps: list, marker: str, width: int, where: str) -> list[str]:
        """一覧の 1 つを開き、開いた状態の文字を調べて返す。開けなければ失敗。"""
        what = f"{where}: {name}"
        self.width(width)
        self.forget()
        self.page.goto(self.url + path)
        self.page.until("!!document.querySelector('#root button')", seconds=90, what=f"{what}（画面）")
        time.sleep(0.6)
        opened = f"Array.from(document.querySelectorAll({json.dumps(marker)})).some((el) => el.checkVisibility({{checkVisibilityCSS: true}}))"
        for n, step in enumerate(steps):
            if n == len(steps) - 1:       # 最後の手順の前から目印が出ていたら、開いたことの確かめにならない
                self.assertFalse(self.page.eval(opened), f"{what}: 押す前から目印がある")
            if step == "key:":
                self.page.eval("window.dispatchEvent(new KeyboardEvent('keydown', {key: 'k', ctrlKey: true, bubbles: true}))")
                continue
            if step.startswith("press:"):
                key = json.dumps(step.removeprefix("press:"))
                time.sleep(1.0)
                self.page.eval(f"window.dispatchEvent(new KeyboardEvent('keydown', {{key: {key}, bubbles: true}}))")
                continue
            button, index = "left", 0
            if step.startswith("second:"):
                step, index = step.removeprefix("second:"), 1
            if step.startswith("context:"):
                step, button = step.removeprefix("context:"), "right"
            found = f"Array.from(document.querySelectorAll({json.dumps(step)})).filter((el) => el.checkVisibility({{checkVisibilityCSS: true}}))[{index}]"
            self.page.until(f"!!{found}", seconds=20, what=f"{what}: {step}")
            self.click_at(found, button)
            time.sleep(0.4)
        self.page.until(opened, seconds=20, what=f"{what} が開くこと")
        if not steps:       # 手順の無い画面は、目印に加えて、その場所に居ることも見る
            self.assertEqual(self.page.eval("location.pathname + location.search"), path, what)
        texts = [text for _, text in self.assert_clean(what)]
        self.page.raise_if_broken()
        return texts

    def fetch_bytes(self, expression: str) -> bytes:
        data = self.page.eval(f"(async () => {{ const r = await fetch({expression}); const b = new Uint8Array(await r.arrayBuffer());"
                              " return btoa(String.fromCharCode(...b)); })()")
        return base64.b64decode(data)

    def shot(self, name: str) -> None:
        folder = os.environ.get("QUICK_SLIDE_SHOTS")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            data = self.page.call("Page.captureScreenshot", {"format": "png"})["data"]
            (Path(folder) / f"{name}.png").write_bytes(base64.b64decode(data))

    def assert_brand(self, where: str) -> None:
        hrefs = self.page.eval("Array.from(document.querySelectorAll('link[rel=icon]')).map((l) => l.href)")
        self.assertEqual(sorted(h.rsplit("/", 1)[1].split("?")[0] for h in hrefs), ["favicon.ico", "favicon.svg"], where)
        for href in hrefs:
            data = self.fetch_bytes(json.dumps(href))
            self.assertNotIn(hashlib.sha256(data).hexdigest(), UPSTREAM_ASSETS, href)
            if href.split("?")[0].endswith(".svg"):
                self.assertEqual(data, ICON.read_bytes(), href)
            else:       # ICO の入れ物（6 + 16 バイト）の中に、studio の PNG がそのまま入る
                self.assertEqual(data[22:], PNG.read_bytes(), href)

    def open_agent(self, locale: str) -> None:
        self.forget()
        self.goto(DECK_PATH)
        agent = "document.querySelector('button[data-agent-ui][aria-pressed]')"
        self.page.until(f"!!{agent}", what=f"デッキ {locale}: エージェントの欄の入口")
        if self.page.eval(f"{agent}.getAttribute('aria-pressed') !== 'true'"):
            self.click_at(agent)
        self.page.until(f"{agent}.getAttribute('aria-pressed') === 'true'", what=f"デッキ {locale}: エージェントの欄が開く")
        time.sleep(1.0)
        self.assert_clean(f"デッキ {locale}: エージェントの欄")

    # --- 試験 -------------------------------------------------------------------------------

    def test_brand_and_visible_text_in_five_languages(self) -> None:
        """5 言語・明暗のホームとデッキで、題・ロゴ・favicon が Quick Slide で、見える文字に上流の名前が出ない"""
        seen = {}
        for locale, label in LOCALES:
            self.choose_language(locale, label)
            for theme in ("light", "dark"):
                self.goto("/", theme)
                where = f"ホーム {locale} {theme}"
                self.assertEqual(self.page.eval("document.title"), "Quick Slide", where)
                self.assertEqual(self.page.eval("document.querySelector('aside h1').textContent"), "Quick Slide", where)
                self.assertTrue(self.page.eval("document.querySelector('aside img').naturalWidth > 0"), where)
                # Vite は小さい SVG を data: URL にして、引用符と行の区切りを詰める。そろえてから比べる
                logo = self.fetch_bytes("document.querySelector('aside img').src")
                self.assertEqual(flat_svg(logo), flat_svg(ICON.read_bytes()), where)
                self.assert_brand(where)
                found = self.assert_clean(where)
                self.assertIn(["text", CREDIT], found, where)
                self.shot(f"home-{locale}-{theme}")
            texts = []
            for name, path, steps, marker, width in HOME:
                texts += self.open_item(name, path, steps, marker, width, f"ホーム {locale}")
            seen[locale] = tuple(texts)
            self.width(WIDE)
            self.goto(DECK_PATH)
            self.assert_brand(f"デッキ {locale}")
            self.shot(f"deck-{locale}")
            for name, query, steps, marker, width in DECK_ITEMS:
                self.open_item(name, DECK_PATH + query, steps, marker, width, f"デッキ {locale}")
            for name, sub_path, steps, marker, width in PRESENTER_ITEMS:
                self.open_item(name, DECK_PATH + sub_path, steps, marker, width, f"デッキ {locale}")
            self.width(WIDE)
            # エージェントの欄は、取り込んだ版のまま開く
            self.open_agent(locale)
            self.shot(f"deck-agent-{locale}")
        self.assertEqual(len(set(seen.values())), len(LOCALES), "言語を替えても文字が変わらない")
        self.assertEqual(self.page.errors, [])

    def test_agent_disabled_text_in_five_languages(self) -> None:
        """`agent.enabled: false` の作業場所で欄を開いても、5 言語とも上流の名前も設定ファイル名も出ない"""
        config = self.ws / "open-slide.config.ts"
        before = config.read_bytes()
        changed = before.replace(b"OpenSlideConfig = {", b"OpenSlideConfig = {\n  agent: { enabled: false },", 1)
        self.assertNotEqual(changed, before)

        def restart(text: bytes) -> None:
            self.run_script("slide.py", "open-slide", "--stop", env=self.env)
            config.write_bytes(text)
            self.start()

        restart(changed)
        try:
            said = set()
            for locale, label in LOCALES:
                self.choose_language(locale, label)
                self.open_agent(locale)
                with urllib.request.urlopen(self.url + "/__agent/status", timeout=30) as r:
                    self.assertFalse(json.load(r)["enabled"], "欄が無効になっていない")
                lines = [text for _, text in self.assert_clean(f"無効 {locale}") if DISABLED[locale] == text]
                self.assertEqual(len(lines), 1, f"無効時の文が出ていない {locale}")
                said.add(lines[0])
                self.shot(f"deck-agent-disabled-{locale}")
            self.assertEqual(len(said), len(LOCALES))
        finally:
            restart(before)

    def test_no_upstream_update_checks(self) -> None:
        """画面とサーバが、上流（npm の registry と公式サイト）へ更新を確かめに行かない"""
        # 正例: 同じ部品を差した Node で上流を呼べば、記録される
        probe = self.network.with_name("probe.log")
        subprocess.run([shutil.which("node"), "-e", f"fetch('https://{UPSTREAM_HOSTS[0]}/x').catch(() => {{}})"],
                       env={**self.env, "NODE_OPTIONS": f"--require={self.preload}", "QS_NETWORK_LOG": str(probe)},
                       check=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertIn(f"fetch https://{UPSTREAM_HOSTS[0]}/x", probe.read_text(encoding="utf-8"))

        self.goto("/")
        self.goto("/s/brand-check")
        time.sleep(3.0)
        for method, path in (("GET", "/__update-check"), ("GET", "/__release-notes?to=2.6.0"),
                             ("GET", "/__update-package"), ("POST", "/__update-package")):
            request = urllib.request.Request(self.url + path, method=method, data=b"{}" if method == "POST" else None,
                                             headers={"Content-Type": "application/json", "Origin": self.url})
            try:
                with urllib.request.urlopen(request, timeout=30) as r:
                    body = r.read()
            except urllib.error.HTTPError as e:
                with e:
                    body = e.read()
            for word in (b'"latest"', b'"releases"', b'"phase"', b'"outdated"'):
                self.assertNotIn(word, body, f"{method} {path}: 更新の口が生きている")
        time.sleep(1.0)
        log = self.network.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any(line.startswith("loaded ") for line in log), "サーバに部品が差さっていない")
        outward = [line for line in log if line.startswith(("fetch ", "socket ")) and any(h in line for h in UPSTREAM_HOSTS)]
        self.assertEqual(outward, [])
        self.assertEqual([line for line in log if re.match(r"spawn (\S*/)?(npm|pnpm|yarn|bun)(\.cmd)?( |$)", line)], [])
        self.assertFalse(self.npm_log.exists(), "npm を呼んだ")
        self.assertTrue(self.requests, "ブラウザの要求を控えていない")
        self.assertEqual([u for u in self.requests if any(h in u for h in UPSTREAM_HOSTS) or "/__update" in u or "/__release" in u], [])


if __name__ == "__main__":
    unittest.main()

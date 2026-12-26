"""言葉で直す画面（studio）を**本物のブラウザ**で、読み上げの名前（役割と名前）だけで辿って使う。

画面を操作するエージェントや読み上げの道具と同じく、見た目や CSS の名前に頼らない。書き手は偽物、描くのは本物の芯。
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from studio_helpers import StudioCase, make, one  # noqa: E402
from quick_slide.studio.engine import edit  # noqa: E402

from . import browser  # noqa: E402


class ByName:
    """名前だけで押す・書く。"""

    def __init__(self, page) -> None:
        self.page = page
        page.call("Accessibility.enable")

    def nodes(self) -> list[tuple[str, str, int]]:
        got = self.page.call("Accessibility.getFullAXTree")["nodes"]
        return [(n["role"]["value"], n.get("name", {}).get("value", ""), n["backendDOMNodeId"]) for n in got if not n.get("ignored") and "backendDOMNodeId" in n and "role" in n]

    def find(self, role: str, name: str) -> str:
        hits = [b for r, n, b in self.nodes() if r == role and n == name]
        if len(hits) != 1:
            raise AssertionError(f"{role}「{name}」が {len(hits)} 個: {sorted({n for r, n, _ in self.nodes() if r == role})}")
        return self.page.call("DOM.resolveNode", {"backendNodeId": hits[0]})["object"]["objectId"]

    def _on(self, role: str, name: str, body: str, *args) -> None:
        r = self.page.call("Runtime.callFunctionOn", {"objectId": self.find(role, name), "functionDeclaration": body, "arguments": [{"value": a} for a in args]})
        if "exceptionDetails" in r:
            raise AssertionError(str(r["exceptionDetails"]))

    def choose(self, name: str) -> None:
        self._on("menuitem", name, "function () { this.click(); }")

    def press(self, name: str) -> None:
        self._on("button", name, "function () { if (this.disabled) throw new Error('押せない'); this.click(); }")

    def open(self, name: str) -> None:
        """畳んだ所を開く。"""
        self._on("DisclosureTriangle", name, "function () { this.click(); }")

    def focus(self, name: str) -> None:
        self._on("button", name, "function () { this.focus(); }")

    def write(self, name: str, text: str) -> None:
        self._on("textbox", name, "function () { this.focus(); this.select(); }")
        self.page.call("Input.insertText", {"text": text})


class StudioScreenTest(StudioCase):
    def setUp(self) -> None:
        if not browser.available():
            self.skipTest("Chrome が無い環境")
        super().setUp()

    def screen(self, desk, path: str = "slides/desk"):
        br = browser.Browser(width=1600, height=1000)
        self.addCleanup(br.close)
        page = br.open(self.serve(desk).rstrip("/") + "/" + path)
        page.until("state !== null", what="状態が届くこと")
        return page, ByName(page)

    def said(self, page, text: str) -> None:
        page.until(f"document.querySelector('[role=status]').textContent.includes({json.dumps(text)}) && !state.busy", seconds=90, what=text)

    def test_edit_by_name_only(self) -> None:
        make(self.work)

        def ask(prompt: str) -> dict:
            if "表紙だけ絵に" in prompt:
                return one({"do": "mode", "page": 1, "value": "image", "draw": {"words": ["窓口をひとつに"], "scene": "朝の受付"}})
            return {"options": [{"title": t, "ops": [{"do": "words", "page": 3, "layer": "text", "item": 1, "to": t}]} for t in ("来月から始める", "始める月を決める")]}
        page, by = self.screen(self.desk(ask, self.painter()))
        by.open("画面から頼む")
        by.write("どうするか（言葉で）", "3 ページ目の見出しを短く")
        by.press("頼む")
        self.said(page, "3 ページ目の見出しを「来月から始める」にした")
        self.assertEqual(page.eval("document.getElementById('count').textContent + ' ' + document.getElementById('count-said').textContent"), "3 / 3 3 ページ中 3 ページ目")
        self.assertTrue(page.eval("document.getElementById('checks').hidden"), "誤りも注意も無いのに、検査の欄が出ている")
        by.press("2 番の案にする: 始める月を決める")
        self.said(page, "2 番の案にした")
        by.write("どうするか（言葉で）", "表紙だけ絵に")
        by.press("頼む")
        self.said(page, "絵を描いた")
        self.assertEqual(page.eval("state.deck.pages.map((p) => p.mode).join()"), "image,html,html")
        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        page.until("state.deck.page === 'cover'")
        by.press("次のページ")
        page.until("state.deck.page === 'plan'")
        names = [n for r, n, _ in by.nodes() if r in ("button", "textbox", "link")]
        self.assertEqual([n for n in names if not n.strip()], [], "名前の無いボタン・欄がある")
        self.assertEqual(sorted(n for n in set(names) if names.count(n) > 1), [], "同じ名前が 2 つある")
        page.raise_if_broken()

    def pick(self, by, item: str) -> None:
        """上の帯のメニューから選ぶ。"""
        by.press("資料のメニュー")
        if item != "スライドショー（全画面）":
            by.choose("エクスポート")
        by.choose(item)

    def order(self, page) -> str:
        return page.eval("state.deck.order.map((x) => x.id + (x.hidden ? '(隠)' : '')).join()")

    def settled(self, page, order: str) -> None:
        page.until(f"!pending && !state.busy && !state.waiting && state.deck.order.map((x) => x.id + (x.hidden ? '(隠)' : '')).join() === {json.dumps(order)}", seconds=90, what=order)

    def key(self, page, key: str, modifiers: int = 0) -> None:
        code = {"ArrowUp": 38, "ArrowDown": 40, "ArrowLeft": 37, "ArrowRight": 39, "Escape": 27, "Enter": 13, "F10": 121}[key]
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code, "modifiers": modifiers, **({"text": "\r"} if key == "Enter" and kind == "keyDown" else {})})

    def mouse(self, page, kind: str, x: float, y: float, **more) -> None:
        page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1, **more})

    def middle(self, page, selector: str) -> list[float]:
        return page.eval(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")

    def wheel(self, page, by: int, to: str) -> None:
        """枠の上でホイールを回して、ページが替わるまで。描いた直後の枠には届かないことがあるので、替わらないときだけ回し直す。"""
        for _ in range(5):
            time.sleep(1)
            self.mouse(page, "mouseWheel", *self.middle(page, "#frame"), deltaX=0, deltaY=by)
            for _ in range(20):
                if page.eval(f"state.deck.page === '{to}'"):
                    return
                time.sleep(0.1)
        self.fail(f"ホイールで {to} へ移らない")

    def test_page_menu_on_the_thumbnail(self) -> None:
        """小さな絵の右クリックと Shift+F10 で、そのページを隠す・出す。見ているページは選び直さない。"""
        make(self.work)
        page, by = self.screen(self.desk([]))
        page.until("document.querySelectorAll('#pages li').length === 3")
        wide = page.eval("document.getElementById('pages').offsetWidth")
        self.assertTrue(160 <= wide <= 180, wide)
        x, y = self.middle(page, "#pages li:nth-child(2) img")
        self.mouse(page, "mousePressed", x, y, button="right")
        self.mouse(page, "mouseReleased", x, y, button="right")
        page.until("!document.getElementById('page-menu').hidden && document.activeElement.id === 'page-hide'", what="右クリックで開く")
        self.assertEqual(page.eval("state.deck.page"), "cover")
        by.choose("このページを隠す")
        self.settled(page, "cover,plan(隠),end")
        by.focus("隠したページ: 受付の手順は 3 つに減らせる")
        self.key(page, "F10", 8)
        page.until("document.activeElement.textContent === 'このページを出す'", what="キーで開く")
        self.key(page, "Escape")
        self.assertTrue(page.eval("document.getElementById('page-menu').hidden && document.activeElement.closest('li').dataset.id === 'plan'"))
        self.key(page, "F10", 8)
        by.choose("このページを出す")
        self.settled(page, "cover,plan,end")
        self.assertFalse(page.eval("document.querySelector('h1').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })) === false"), "小さな絵の外では、ブラウザのメニューを止めない")
        for width in (900, 600, 390):
            page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.3)
            self.assertEqual(page.eval("[document.documentElement.scrollWidth, [...document.querySelectorAll('#pages li')].every((l) => l.scrollWidth <= l.clientWidth)]"), [width, True])
        page.raise_if_broken()

    def test_wheel_keeps_going_and_keys_do_not_bounce(self) -> None:
        """回し続ければ続けて移り、惰性だけでは 1 ページ。一覧で ↓ を続けて押しても、前のページに戻されない。"""
        root = make(self.work)
        for n in range(4):                                            # 段のあるページを足して、7 ページにする
            edit.apply(root, {"do": "add", "id": f"more{n}", "title": f"足した {n}", "html": f'<section><h2>足した {n}</h2><p data-step="1">一</p><p data-step="2">二</p></section>'})
            edit.apply(root, {"do": "mode", "page": f"more{n}", "value": "motion"})
        page, by = self.screen(self.desk([]))
        page.until("state.deck.pages.every((p) => p.checked) && !state.busy", seconds=90, what="描けること")
        no = "state.deck.pages.findIndex((p) => p.id === state.deck.page) + 1"
        self.wheel(page, 120, "plan")
        time.sleep(1)
        x, y = self.middle(page, "#frame")
        for delta in (100, 80, 60, 45, 30, 20, 12, 8, 5, 3):          # 指で払ったあとの惰性
            self.mouse(page, "mouseWheel", x, y, deltaX=0, deltaY=delta)
            time.sleep(0.08)
        time.sleep(1)
        self.assertEqual(page.eval(no), 3, "惰性で 2 ページ以上進んだ")
        for _ in range(12):                                           # 回し続ける
            self.mouse(page, "mouseWheel", x, y, deltaX=0, deltaY=120)
            time.sleep(0.1)
        time.sleep(1)
        self.assertGreaterEqual(page.eval(no), 5, "回し続けても進まない")

        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        page.until("state.deck.page === 'cover'")
        time.sleep(1)
        by.focus("1 ページ目を開く: 窓口を、ひとつにする")
        for _ in range(6):
            self.key(page, "ArrowDown")
        time.sleep(3)
        self.assertEqual(page.eval(f"[{no}, shownUrl.split('#')[1]]"), [7, "7"])
        page.raise_if_broken()

    def test_order_hide_scroll_show_and_pdf(self) -> None:
        """一覧はキーとつまむ操作で並べ替えられ、隠せる。中央は押しても送らずホイールで送る。スライドショーと PDF は、隠したページを出さず、並び順のとおり。"""
        root = make(self.work)
        page, by = self.screen(self.desk([]))
        page.until("state.deck.pages.every((p) => p.checked) && !state.busy", seconds=90, what="描けること")
        on = lambda pid: page.until(f"state.deck.page === '{pid}'", what=pid)

        by.focus("1 ページ目を開く: 窓口を、ひとつにする")             # ↑↓ はページ送り
        self.key(page, "ArrowDown")
        on("plan")
        self.key(page, "ArrowDown")
        on("end")
        self.key(page, "ArrowUp")
        on("plan")
        self.assertEqual(page.eval("[scrollY, document.activeElement.closest('li').dataset.id]"), [0, "plan"])

        self.key(page, "ArrowUp")
        on("cover")
        self.key(page, "ArrowDown", 1)                                # Alt と一緒なら並べ替え。返事を待たずに 2 回
        self.key(page, "ArrowDown", 1)
        self.settled(page, "plan,end,cover")

        time.sleep(1)
        start, to = self.middle(page, "#pages li[data-id=cover] .thumb"), self.middle(page, "#pages li[data-id=plan] .thumb")
        self.mouse(page, "mousePressed", *start)                      # つまんで先頭へ
        for y in (start[1] - 30, to[1] - 10):
            self.mouse(page, "mouseMoved", to[0], y, buttons=1)
        self.mouse(page, "mouseReleased", to[0], to[1] - 10)
        self.settled(page, "cover,plan,end")

        def menu(item: str) -> None:
            by.press("このページの操作")
            by.choose(item)

        self.assertEqual(page.eval("[...document.querySelectorAll('#pages button')].filter((b) => !b.classList.contains('thumb')).length"), 0, "一覧には小さな絵のほかにボタンを置かない")
        by.press("2 ページ目を開く: 受付の手順は 3 つに減らせる")
        on("plan")
        menu("このページを隠す")
        self.settled(page, "cover,plan(隠),end")
        self.assertEqual(page.eval("state.deck.page"), "end")
        by.press("隠したページ: 受付の手順は 3 つに減らせる")           # 隠したページも選べて、中身が見える
        page.until("!document.getElementById('still').hidden && document.getElementById('still').naturalWidth > 0", what="隠したページの絵")
        self.assertEqual(page.eval("[document.getElementById('count').textContent, document.getElementById('hide-this').textContent, getComputedStyle(document.getElementById('frame')).display, document.querySelector('[aria-current=page]').closest('li').dataset.id]"),
                         ["隠したページ", "このページを出す", "none", "plan"])
        by.press("次のページ")
        on("end")
        self.assertTrue(page.eval("document.getElementById('still').hidden && getComputedStyle(document.getElementById('frame')).display !== 'none'"))
        by.focus("隠したページ: 受付の手順は 3 つに減らせる")
        self.key(page, "ArrowUp", 1)                                  # 隠したページも、キーで並べ替えられる
        self.settled(page, "plan(隠),cover,end")
        self.key(page, "ArrowDown", 1)
        self.settled(page, "cover,plan(隠),end")
        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        on("cover")
        by.focus("1 ページ目を開く: 窓口を、ひとつにする")
        self.key(page, "ArrowDown")                                   # ↑↓ は隠したページにも止まる
        page.until("!document.getElementById('still').hidden", what="矢印で隠したページ")
        menu("このページを出す")
        self.settled(page, "cover,plan,end")
        on("plan")
        self.assertTrue(page.eval("document.getElementById('still').hidden"))
        menu("このページを隠す")
        self.settled(page, "cover,plan(隠),end")

        self.pick(by, "PDF")                                    # 隠したページは入らない
        self.said(page, "書き出した")
        pdf = (root / "out" / "deck.pdf").read_bytes()
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", pdf)), 2)
        page.until("[...document.querySelectorAll('#got a')].map((a) => a.textContent).join() === 'PDF を開く,PDF を保存する'", what="PDF の入口")

        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        on("cover")
        time.sleep(2)
        x, y = self.middle(page, "#frame")
        self.wheel(page, 120, "end")                                  # ホイールで次へ。枠に届くことを先に確かめる
        self.wheel(page, -120, "cover")
        time.sleep(1)
        self.mouse(page, "mousePressed", x, y)                        # 押しても送らない
        self.mouse(page, "mouseReleased", x, y)
        time.sleep(1)
        self.assertEqual(page.eval("state.deck.page"), "cover")

        page.eval("window.blank = 0; new MutationObserver(() => { if (document.getElementById('frame').hidden) window.blank++; }).observe(document.getElementById('frame'), { attributes: true })")
        done = page.eval("state.done")
        self.pick(by, "PDF")                                           # 出来ていて古くなければ、書き出し直さずに渡す
        page.until("[...document.querySelectorAll('#got a')].map((a) => a.textContent).join() === 'PDF を開く,PDF を保存する'", what="出来ている PDF の入口")
        self.assertEqual(page.eval("state.done"), done)
        self.pick(by, "PPTX")
        page.until(f"state.done > {done} && [...document.querySelectorAll('#got a')].some((a) => a.textContent === 'PPTX を保存する')", seconds=90, what="PPTX ができる")
        self.assertTrue(page.eval("document.querySelector('[data-format=mp4]').hidden"), "動きのページが無いのに、動画がある")
        self.assertEqual(page.eval("window.blank"), 0, "書き出しの間に、中央のスライドが消えた")
        self.pick(by, "スライドショー（全画面）")
        page.until("showing !== null && showing.frame.src.endsWith('#1')", what="いまのページから始まる")
        time.sleep(1.5)
        self.key(page, "ArrowRight")
        page.until("showing.at === 2", what="キーで進む")
        frame = page.frame("#showing iframe")                          # Esc で枠が消えるので、押したキーの返事を待つと止まることがある。枠の中で起こす
        frame.eval("setTimeout(() => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })), 0)")
        frame.close()
        page.until("showing === null && !document.querySelector('#showing iframe')", what="Esc で戻る")
        on("end")
        page.eval("go('cover')")
        on("cover")
        page.until("!document.fullscreenElement", what="全画面を抜けた")
        by.press("資料のメニュー")
        where = self.middle(page, "#show")                              # 本物の押し方なら全画面になる。そこでも押して進む
        self.mouse(page, "mousePressed", *where)
        self.mouse(page, "mouseReleased", *where)
        page.until("!!document.fullscreenElement && showing !== null", what="全画面で始まる")
        time.sleep(1.5)
        self.key(page, "ArrowRight")                                    # 一度も押さないうちから、キーで進む
        page.until("showing.at === 2", what="全画面で、キーで進む")
        self.key(page, "ArrowLeft")
        page.until("showing.at === 1", what="全画面で、キーで戻る")
        for _ in range(3):                                              # 描いた直後の枠には届かないことがある
            self.mouse(page, "mousePressed", 700, 300)                  # ヘッドレスの画面（800×600）の内側を押す
            self.mouse(page, "mouseReleased", 700, 300)
            time.sleep(1)
            if page.eval("showing.at === 2"):
                break
        page.until("showing.at === 2", what="全画面で、押して進む")
        page.eval("document.exitFullscreen()")                        # 全画面の Esc はブラウザが受けて、全画面を抜ける
        page.until("showing === null && !document.fullscreenElement", what="全画面から戻る")
        on("end")
        time.sleep(1)
        status = "document.querySelector('[role=status]').textContent"
        page.eval("window.saved = []; HTMLAnchorElement.prototype.click = function () { window.saved.push(this.download); };"
                  "navigator.clipboard.write = async (items) => { const b = await items[0].getType('image/png'); window.copied = [b.type, b.size > 1000]; }")
        by.focus("このページの操作")                                   # キーだけで開けて選べる
        self.key(page, "Enter")
        page.until("document.activeElement.textContent === '画像をコピー'", what="メニューが開く")
        self.key(page, "ArrowDown")
        self.assertEqual(page.eval("document.activeElement.textContent"), "画像を保存")
        self.key(page, "Escape")
        self.assertTrue(page.eval("document.getElementById('menu-list').hidden && document.activeElement.id === 'menu'"))
        by.press("このページの操作")
        by.choose("画像をコピー")
        page.until(f"{status}.includes('画像をコピーした')", what="コピーできた")
        self.assertEqual(page.eval("window.copied"), ["image/png", True])
        page.eval("navigator.clipboard.write = async () => { throw new DOMException('NotAllowedError'); }")
        by.press("このページの操作")
        by.choose("画像をコピー")                                      # 許されない場では、保存に切り替えて、そう言う
        page.until(f"{status}.includes('画像を保存した')", what="保存に切り替わる")
        self.assertEqual(page.eval("window.saved.length"), 1)
        by.press("このページの操作")
        by.choose("画像を保存")
        page.until(f"{status}.includes('ページ目の画像を保存した')", what="ページの画像を保存")
        self.assertEqual(page.eval("window.saved.length"), 2)

        page.eval("scrollTo(0, 0)")
        by.focus("資料のメニュー")                                       # 上の帯のメニューも、キーだけで開けて選べる
        self.key(page, "Enter")
        page.until("document.activeElement.id === 'show'", what="資料のメニューが開く")
        self.key(page, "ArrowDown")
        self.assertEqual(page.eval("document.activeElement.textContent"), "エクスポート")
        self.key(page, "ArrowRight")
        self.assertEqual(page.eval("document.activeElement.textContent"), "PDF")
        self.key(page, "ArrowLeft")
        self.assertTrue(page.eval("document.getElementById('exports').hidden && document.activeElement.id === 'export-menu'"))
        self.key(page, "Escape")
        self.assertTrue(page.eval("document.getElementById('app-list').hidden && document.activeElement.id === 'app-menu'"))
        page.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.5)
        self.assertEqual(page.eval("[document.querySelector('header').offsetHeight <= 52, Math.round(document.getElementById('frame').getBoundingClientRect().width), document.documentElement.scrollWidth]"), [True, 390, 390])

        for width in (900, 600, 400):                                 # 狭い幅でも、一覧はほかの欄に重ならない。下まで送っても同じ
            page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 420, "deviceScaleFactor": 1, "mobile": False})
            for y in (0, 100000):
                page.eval(f"scrollTo(0, {y})")
                time.sleep(0.3)
                self.assertEqual(page.eval("(() => { const r = (s) => document.querySelector(s).getBoundingClientRect(), p = r('#pages'); const hit = (b) => p.left < b.right && b.left < p.right && p.top < b.bottom && b.top < p.bottom;"
                                           " return [hit(r('main')), hit(r('aside')), document.documentElement.scrollWidth <= innerWidth]; })()"), [False, False, True], f"幅 {width}・送り {y}")
        page.call("Emulation.clearDeviceMetricsOverride")
        page.eval("scrollTo(0, 0)")

        # 作り直しを止めた・失敗したあと（描いたものが無く、何もしていない）は、古い絵を残さない
        self.assertTrue(page.eval("state.deck.url = '', state.busy = '', state.waiting = 0, place(), document.getElementById('frame').hidden"))

        names = [n for r, n, _ in by.nodes() if r in ("button", "textbox", "link")]
        self.assertEqual([n for n in names if not n.strip()], [], "名前の無いボタン・欄がある")
        self.assertEqual(sorted(n for n in set(names) if names.count(n) > 1), [], "同じ名前が 2 つある")
        page.raise_if_broken()

    def test_list_and_deck_urls(self) -> None:
        """/ は一覧。押すと /slides/<名前> に移り、戻るで一覧へ。末尾の #2 で 2 ページ目が開く。無い名前は一覧への道を出す。"""
        make(self.work)
        make(self.work, "other")
        page, by = self.screen(self.desk([]), "")
        page.until("state.decks.length === 2 && document.querySelectorAll('#decks a').length === 2", what="2 冊が並ぶ")
        ready = "typeof state === 'object' && !!state && !!state.deck && !!state.deck.url && !state.busy"
        page.eval("document.querySelector('#decks a[href=\"/slides/other\"]').click()")
        page.until(f"location.pathname === '/slides/other' && {ready}", seconds=90, what="資料へ移る")
        self.assertEqual(page.eval("document.querySelector('#app-list a').getAttribute('href')"), "/")
        page.eval("history.back()")
        page.until("location.pathname === '/' && document.querySelectorAll('#decks a').length === 2", what="戻るで一覧")
        self.assertTrue(page.eval("document.getElementById('back').hidden && !document.getElementById('hero').hidden && document.querySelector('#hero svg').getBoundingClientRect().width > 200"), "一覧に挿絵が無い")
        page.eval("location.assign('/slides/other')")
        page.until(f"location.pathname === '/slides/other' && {ready} && !document.getElementById('back').hidden", seconds=90, what="資料の画面")
        page.eval("document.getElementById('back').click()")                  # 帯の左端から 1 回で戻る
        page.until("location.pathname === '/' && document.querySelectorAll('#decks a').length === 2", what="左端のボタンで一覧")
        page.eval("location.assign('/slides/other#2')")
        page.until(f"location.pathname === '/slides/other' && {ready} && state.deck.page === 'plan' && location.hash === '#2'", seconds=90, what="#2 で 2 ページ目")
        page.eval("location.assign('/slides/nothing')")
        page.until("location.pathname === '/slides/nothing' && !document.getElementById('missing').hidden && document.getElementById('missing').textContent.includes('一覧へ戻る')", what="無い名前")
        page.raise_if_broken()

    def test_top_and_all_decks(self) -> None:
        for i in range(30):
            make(self.work, f"deck-{i:02d}", title=f"資料 {i:02d}")
        page, by = self.screen(self.desk(), "")
        count = "document.querySelectorAll('#decks li').length"
        page.until(f"{count} === 10", what="トップは 10 件")
        self.assertEqual([n for r, n, _ in by.nodes() if r == "heading"], ["Quick Slide", "最近のスライド"])      # 絵は読み上げない
        self.assertEqual([n for r, n, _ in by.nodes() if r in ("textbox", "searchbox") or (r == "button" and not n.endswith("の操作"))], [], "トップに、作る欄や検索は無い")
        self.assertTrue(page.eval("document.querySelector('header').hidden"))
        by._on("link", "すべての資料", "function () { this.click(); }")
        page.until(f"location.pathname === '/slides' && typeof state === 'object' && !!state && {count} === 24", what="全件の 1 ページ目")
        by.press("次へ →")
        page.until(f"{count} === 6 && location.search === '?offset=24'", what="2 ページ目")
        by._on("searchbox", "検索", "function () { this.value = '資料 07'; this.dispatchEvent(new Event('input')); }")
        page.until(f"{count} === 1 && new URLSearchParams(location.search).get('q') === '資料 07'", what="題名で絞る")
        by._on("searchbox", "検索", "function () { this.value = 'deck-1'; this.dispatchEvent(new Event('input')); }")
        page.until(f"{count} === 10", what="名前で絞る")
        page.raise_if_broken()

    def test_card_menu(self) -> None:
        """⋮ から、ピン留め・題名の変更・アーカイブ・削除・複製。複製は、描いた絵を引き継いで開く。"""
        for i in range(12):
            make(self.work, f"deck-{i:02d}", title=f"資料 {i:02d}")
        page, by = self.screen(self.desk(), "")
        names = "[...document.querySelectorAll('%s b')].map((x) => x.textContent)"
        page.until("document.querySelectorAll('#decks li').length === 10", what="10 件")

        def pick(title: str, item: str) -> None:
            by.press(f"「{title}」の操作")
            by.choose(item)
        pick("資料 11", "ピン留め")
        page.until(f"{names % '#pins'}.join() === '資料 11' && !{names % '#decks'}.includes('資料 11') && document.querySelectorAll('#decks li').length === 10", what="ピン留めは上に")
        self.assertEqual(sorted(n for r, n, _ in by.nodes() if r == "heading"), sorted(["Quick Slide", "ピン留め", "最近のスライド"]))     # 読み上げの木は、並び順を保たない
        self.assertEqual(page.eval("[...document.querySelectorAll('#home h2')].filter((x) => x.offsetParent).map((x) => x.textContent)"), ["ピン留め", "最近のスライド"])
        pick("資料 10", "題名の変更")
        by.write("資料の題名", "客先 A への提案")
        by.press("変更する")
        page.until(f"{names % '#decks'}[0] === '客先 A への提案'", what="題名")
        pick("資料 09", "削除")
        by.press("やめる")
        page.until("!document.getElementById('remove').open")
        self.assertTrue((self.work / "deck-09").is_dir())
        pick("資料 09", "削除")
        self.assertIn("資料 09", page.eval("document.getElementById('remove').textContent"))
        by.press("削除する")
        page.until(f"!{names % '#decks'}.includes('資料 09')", what="削除")
        self.assertFalse((self.work / "deck-09").exists())
        pick("資料 08", "アーカイブ")
        page.until(f"!{names % '#decks'}.includes('資料 08')", what="アーカイブ")
        by.press("「資料 07」の操作")
        self.assertEqual(page.eval("document.activeElement.textContent"), "題名の変更")
        self.key(page, "ArrowDown")
        self.assertEqual(page.eval("document.activeElement.textContent"), "複製")
        self.key(page, "Escape")
        self.assertTrue(page.eval("document.activeElement.className === 'more' && [...document.querySelectorAll('.decks .menu')].every((x) => x.hidden)"))
        page.call("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        by.press("「資料 11」の操作")
        self.assertEqual(page.eval("[document.documentElement.scrollWidth, (() => { const r = document.querySelector('.decks .menu:not([hidden])').getBoundingClientRect(); return r.left >= 0 && r.right <= 390; })()]"), [390, True])
        pick_all = "function () { this.click(); }"
        by._on("link", "すべての資料", pick_all)
        page.until("location.pathname === '/slides' && typeof state === 'object' && !!state && document.querySelectorAll('#decks li').length === 10", what="アーカイブは出さない")
        by.press("アーカイブした物も見る")
        page.until("document.querySelectorAll('#decks li').length === 11", what="アーカイブも")
        pick("資料 08", "アーカイブから戻す")
        page.until("state.decks.every((k) => !k.archived)", what="戻す")
        pick("資料 07", "複製")
        page.until("location.pathname.startsWith('/slides/2') && typeof state === 'object' && !!state && !!state.deck && !state.busy && state.deck.pages.every((p) => p.checked)", seconds=90, what="複製を開く")
        self.assertEqual(page.eval("document.getElementById('title').textContent"), "資料 07（コピー）")
        page.raise_if_broken()

    def test_empty_top_says_how(self) -> None:
        page, _ = self.screen(self.desk(), "")
        page.until("document.getElementById('none').textContent === '会話で「資料を作って」と頼む。' && !document.getElementById('none').hidden", what="案内")
        page.raise_if_broken()

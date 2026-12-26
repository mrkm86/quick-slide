"""言葉で直す画面（studio）を**本物のブラウザ**で、読み上げの名前（役割と名前）だけで辿って使う。

画面を操作するエージェントや読み上げの道具と同じく、見た目や CSS の名前に頼らない。書き手は偽物、描くのは本物の芯。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from studio_helpers import StudioCase, files, make, one  # noqa: E402
from test_studio import bookish  # noqa: E402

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

    def press(self, name: str) -> None:
        self._on("button", name, "function () { if (this.disabled) throw new Error('押せない'); this.click(); }")

    def write(self, name: str, text: str) -> None:
        self._on("textbox", name, "function () { this.focus(); this.select(); }")
        self.page.call("Input.insertText", {"text": text})


class StudioScreenTest(StudioCase):
    def setUp(self) -> None:
        if not browser.available():
            self.skipTest("Chrome が無い環境")
        super().setUp()

    def screen(self, desk):
        br = browser.Browser(width=1600, height=1000)
        self.addCleanup(br.close)
        page = br.open(self.serve(desk))
        page.until("state !== null", what="状態が届くこと")
        return page, ByName(page)

    def said(self, page, text: str) -> None:
        page.until(f"document.querySelector('[role=status]').textContent.includes({json.dumps(text)}) && !state.busy", seconds=90, what=text)

    def in_frame(self, page, script: str):
        frame = page.frame("#frame")
        try:
            return frame.eval(script)
        finally:
            frame.close()

    def shows(self, page, text: str) -> None:
        """枠の資料が描き直って、いまのページにその文字が出るまで。"""
        page.until("!state.busy && !editing", seconds=90, what="欄が閉じること")
        for _ in range(200):
            try:
                if text in (self.in_frame(page, "document.querySelector('.qs-page.qs-on')?.textContent || ''") or ""):
                    return
            except (RuntimeError, AssertionError):                  # 読み直しの途中
                pass
            time.sleep(0.25)
        self.fail(f"枠に「{text}」が出ない")

    def click(self, page, x: float, y: float) -> None:
        """枠の中の座標を、本物のマウスで押す。"""
        off = page.eval("(() => { const f = document.getElementById('frame'), r = f.getBoundingClientRect(); return [r.left + f.clientLeft, r.top + f.clientTop]; })()")
        for kind in ("mousePressed", "mouseReleased"):
            page.call("Input.dispatchMouseEvent", {"type": kind, "x": off[0] + x, "y": off[1] + y, "button": "left", "clickCount": 1})

    def press_on_slide(self, page, selector: str, nth: int = 0) -> None:
        """枠の中の要素の、文字の上を本物のマウスで押す。"""
        at = None
        for _ in range(100):
            try:
                at = self.in_frame(page, f"""(() => {{ const e = document.querySelectorAll('.qs-page.qs-on {selector}')[{nth}];
                    if (!e || !document.querySelector('[data-qs-press]')) return null;
                    const r = document.createRange(); r.selectNodeContents(e); const b = r.getClientRects()[0]; return [b.left + 4, b.top + b.height / 2]; }})()""")
            except (RuntimeError, AssertionError):
                at = None
            if at:
                break
            time.sleep(0.2)
        self.assertTrue(at, f"枠に {selector} が無い")
        page.eval("window.heard === undefined && addEventListener('message', (e) => e.data && e.data.qs === 'press' && window.heard++), window.heard = 0")
        for _ in range(5):                                          # 描いた直後の枠は、押した事が届かないことがある。届かないときだけ押し直す
            self.click(page, *at)
            for _ in range(20):
                if page.eval("window.heard >= 1"):
                    page.until("!!editing", what=f"{selector} の欄（画面の案内: {page.eval('note')!r}）")
                    return
                time.sleep(0.1)
        self.fail(f"{selector} を押した知らせが、画面に届かない")

    def key(self, page, key: str, **more) -> None:
        code = {"Enter": 13, "Escape": 27}[key]
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": key, "windowsVirtualKeyCode": code, **({"text": "\r"} if key == "Enter" and kind == "keyDown" else {}), **more})

    def test_type_on_the_slide(self) -> None:
        """押した文字がその場で欄になる。同じ文が 2 つでも番号を取り違えず、<br>・<em>・図の中の文字も直せる。直せない所は理由を言い、ページは送らない。"""
        root = make(self.work)
        (root / "pages" / "cover.html").write_text(
            '<section><h1>窓口を、<br>ひとつにする</h1><ul><li>受付</li><li>名前を<em>聞く</em></li><li>受付</li></ul>'
            '<svg viewBox="0 0 400 100" width="800" height="200"><title>図</title><text x="10" y="60" font-size="40">案内の図</text></svg>'
            '<div style="width:200px;height:120px;background:#ccc" class="blank"></div></section>\n', encoding="utf-8")
        before = files(root)
        page, by = self.screen(self.desk([]))
        source = root / "pages" / "cover.html"
        box = "document.querySelector('#editor textarea')"

        self.press_on_slide(page, "li", 2)                            # 同じ「受付」の 2 つ目
        page.until(f"{box} !== null", what="欄が開くこと")
        self.assertEqual(page.eval(f"[{box}.value, {box}.getAttribute('aria-label'), state.deck.page]"), ["受付", "文字 4 番", "cover"])
        self.assertTrue(page.eval(f"document.activeElement === {box}"), "欄に焦点が無い")
        page.call("Input.insertText", {"text": "受け付け"})
        page.eval(f"{box}.dispatchEvent(new KeyboardEvent('keydown', {{key: 'Enter', isComposing: true, bubbles: true}}))")
        self.assertEqual(page.eval("[!!editing, editing.sent]"), [True, 0], "変換の Enter で決まった")
        self.assertEqual(files(root), before)

        source.write_text(source.read_text(encoding="utf-8").replace("案内の図", "案内の流れ"), encoding="utf-8")      # 会話の側が、書いている間に直す
        page.until("state.deck.pages[0].items.some((i) => i.text === '案内の流れ') && !state.busy", seconds=90, what="外の直し")
        self.assertEqual(page.eval(f"{box}.value"), "受け付け", "書きかけが消えた")
        self.key(page, "Enter")
        self.shows(page, "受け付け")
        self.assertIn("<li>受付</li><li>名前を<em>聞く</em></li><li>受け付け</li>", source.read_text(encoding="utf-8"))

        self.press_on_slide(page, "h1")
        page.until(f"{box} !== null")
        self.assertEqual(page.eval(f"{box}.value"), "窓口を、\nひとつにする")
        self.key(page, "Escape")
        self.assertIsNone(page.eval(box))

        self.press_on_slide(page, "em")
        page.until(f"{box} !== null")
        self.assertEqual(page.eval(f"{box}.value"), "名前を聞く")
        self.press_on_slide(page, "text")                             # ほかを押すと、前の欄は閉じて（変えていなければ書かない）次が開く
        page.until(f"{box}?.value === '案内の流れ'", what="図の文字の欄")
        page.call("Input.insertText", {"text": "受付の図"})
        by.press("図の文字 1 番を書き換える")
        self.shows(page, "受付の図")
        self.assertIn(">受付の図</text>", source.read_text(encoding="utf-8"))

        self.click(page, *self.in_frame(page, "(() => { const b = document.querySelector('.qs-page.qs-on .blank').getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; })()"))
        page.until("document.querySelector('[role=status]').textContent.includes('押して書き換えられる文字は無い')", what="案内")
        self.assertEqual(page.eval("state.deck.page"), "cover")

        source.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        self.press_on_slide(page, "h1")
        page.until(f"{box} !== null")
        page.call("Input.insertText", {"text": "画面で書いた題"})
        source.write_text(source.read_text(encoding="utf-8").replace("ひとつにする", "まとめる"), encoding="utf-8")   # 会話の側が、同じ文字を先に直す
        page.until("state.deck.pages[0].items[0].lines.includes('まとめる') && !state.busy", seconds=90, what="同じ文字の外の直し")
        self.key(page, "Enter")
        self.said(page, "当てなかった")
        page.until("editing && !editing.sent", what="欄が残る")
        self.assertEqual(page.eval(f"{box}.value"), "画面で書いた題")
        self.assertNotIn("画面で書いた題", source.read_text(encoding="utf-8"))
        by.press("やめる")
        self.shows(page, "まとめる")

        page.eval("shownUrl = ''; send('page', {page: 'plan'})")        # 枠と画面の番号がずれた形
        page.until("state.deck.page === 'plan'")
        time.sleep(1)
        page.eval("state.deck.page = 'cover'")
        self.press_on_slide(page, "h2")
        page.until(f"{box}?.value === '受付の手順は 3 つに減らせる'", what="見えているページの欄")
        page.until("state.deck.page === 'plan'")
        by.press("やめる")
        by.press("前のページ")
        page.until("state.deck.page === 'cover'")
        time.sleep(1)

        self.in_frame(page, "document.querySelector('.qs-page.qs-on h1').focus()")      # キーだけでも開ける
        self.key(page, "Enter")
        page.until(f"{box}?.value.startsWith('窓口を')", what="Enter で欄")
        page.raise_if_broken()

    def test_edit_by_name_only(self) -> None:
        make(self.work)

        def ask(prompt: str) -> dict:
            if "表紙だけ絵に" in prompt:
                return one({"do": "mode", "page": 1, "value": "image", "draw": {"words": ["窓口をひとつに"], "scene": "朝の受付"}})
            return {"options": [{"title": t, "ops": [{"do": "words", "page": 3, "layer": "text", "item": 1, "to": t}]} for t in ("来月から始める", "始める月を決める")]}
        page, by = self.screen(self.desk(ask, self.painter()))
        by.write("どうするか（言葉で）", "3 ページ目の見出しを短く")
        by.press("頼む")
        self.said(page, "3 ページ目の見出しを「来月から始める」にした")
        self.assertEqual(page.eval("document.getElementById('where').textContent"), "3 ページ中 3 ページ目")
        self.assertIn("3 ページ目に、検査の誤りと注意は無い", [n for _, n, _ in by.nodes()])
        by.press("2 番の案にする: 始める月を決める")
        self.said(page, "2 番の案にした")
        self.press_on_slide(page, "h2")                              # 言葉を使わず、スライドの文字を押して書き換える
        by.write("文字 1 番（見出し）", "四月から始める")
        by.press("文字 1 番を書き換える")
        self.said(page, "見出しを「四月から始める」にした")
        by.press("pitch（ピッチ）にする")
        self.said(page, "検査の")
        page.until("state.deck.taste === 'pitch'")
        by.write("どうするか（言葉で）", "表紙だけ絵に")
        by.press("頼む")
        self.said(page, "絵を描いた")
        self.assertEqual(page.eval("state.deck.pages.map((p) => p.mode).join()"), "image,html,html")
        self.assertEqual(page.eval("[...document.querySelectorAll('#items textarea')].map((x) => x.id + '=' + x.value).join()"), "item-picture-1=窓口をひとつに")
        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        page.until("state.deck.page === 'cover'")
        time.sleep(1)                                               # 枠が開き直るまで
        self.click(page, 200, 150)                                  # 絵の中の文字は欄で直す。黙らずに、そう言う
        page.until("document.querySelector('[role=status]').textContent.includes('欄で書き換える')", what="絵のページの案内")
        by.press("次のページ")
        page.until("state.deck.page === 'plan'")
        by.press("検査を重ねて見る")
        by.press("検査を消す")
        names = [n for r, n, _ in by.nodes() if r in ("button", "textbox", "link")]
        self.assertEqual([n for n in names if not n.strip()], [], "名前の無いボタン・欄がある")
        self.assertEqual(sorted(n for n in set(names) if names.count(n) > 1), [], "同じ名前が 2 つある")
        page.raise_if_broken()

    def test_new_deck_from_one_sentence(self) -> None:
        page, by = self.screen(self.desk(bookish()))
        by.write("どんな資料か（1 文で。作業フォルダの .md・.txt・.csv の名前を書けば、素材に読む）", "読書会を続けるための資料")
        by.press("この資料を作る")
        self.said(page, "3 ページの資料「読書会の進め方」を作った")
        by.press("3 ページ目を開く: 次の日取りを決める")
        page.until("state.deck.page === 'ask'")
        page.raise_if_broken()

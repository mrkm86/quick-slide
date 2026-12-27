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

from studio_helpers import WIDE, StudioCase, make  # noqa: E402
from quick_slide.studio.engine import edit, out_of  # noqa: E402
from slidecore import cli  # noqa: E402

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

    def test_checks_steps_and_history_by_name(self) -> None:
        """検査の件数から結果を開いて印を出し、段を送り、直しを履歴の引き出しから元に戻す。"""
        root = make(self.work)
        (root / "pages" / "end.html").write_text(WIDE, encoding="utf-8", newline="\n")
        edit.apply(root, {"do": "add", "id": "steps", "title": "段のあるページ", "html": '<section><h2>段のあるページ</h2><p data-step="1">一</p><p data-step="3">二</p></section>'})
        edit.apply(root, {"do": "mode", "page": "steps", "value": "motion"})
        page, by = self.screen(self.desk([]))
        page.until("state.deck.pages.every((p) => p.checked) && !state.busy", seconds=90, what="描けること")
        self.assertEqual([n for r, n, _ in by.nodes() if r == "textbox"], [], "画面に、言葉で頼む欄は置かない")
        by.press("検査の誤り 1 件")
        page.until("document.getElementById('drawer').open && document.activeElement.id === 'drawer-close'", what="結果の引き出し")
        by.press("検査の印を表示")
        self.assertEqual(page.eval("[document.querySelectorAll('#deck-pages .marks i').length, document.getElementById('overlay').textContent]"), [1, "検査の印を消す"])
        self.key(page, "Escape")
        page.until("!document.getElementById('drawer').open", what="Esc で閉じる")

        step = "sheets.get('steps').img.getAttribute('src')"
        first = page.eval(step)
        by.press("次の動きへ")
        page.until(f"{step} !== {json.dumps(first)} && state.deck.page === 'steps'", what="次の段")
        self.assertIn("slides/steps/", page.eval(step))
        # 段の値が飛んでいても（1 と 3）、指摘は何番目の画像かで合わせる。作業が無いのに絵が無ければ、古い絵を残さない
        self.assertEqual(page.eval("state.deck.pages.find((p) => p.id === 'end').findings[0].at"), 0)
        self.assertEqual(page.eval("(() => { const x = state.deck.pages[0], was = x.image; x.image = ''; render(); const gone = !sheets.get('cover').img.hasAttribute('src') && !sheets.get('cover').blank.hidden; x.image = was; render(); return gone; })()"), True)

        by.press("1 ページ目の操作")
        by.choose("非表示スライドに設定")
        self.settled(page, "cover(隠),plan,end,steps")
        by.press("資料のメニュー")
        by.choose("操作の履歴")
        page.until("document.getElementById('drawer').open", what="履歴の引き出し")
        rows = page.eval("[...document.querySelectorAll('#drawer-body li span')].map((x) => x.textContent)")
        self.assertIn("非表示スライドに設定した", rows[0])
        self.assertEqual(len(rows), 3, "新しい順に、残っている直しが全部並ぶ")
        by.focus("元に戻す")
        by.press("元に戻す")
        self.settled(page, "cover,plan,end,steps")
        page.until("document.activeElement.id === 'undo'", what="続けて戻せる")
        self.assertTrue(page.eval("document.getElementById('drawer').open"))
        self.mouse(page, "mousePressed", 100, 500)                      # 引き出しの外側を押すと閉じる
        self.mouse(page, "mouseReleased", 100, 500)
        page.until("!document.getElementById('drawer').open", what="外側で閉じる")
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
        code = {"ArrowUp": 38, "ArrowDown": 40, "ArrowLeft": 37, "ArrowRight": 39, "Escape": 27, "Enter": 13, "F10": 121, " ": 32}[key]
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code, "modifiers": modifiers, **({"text": "\r" if key == "Enter" else key} if key in ("Enter", " ") and kind == "keyDown" else {})})

    def mouse(self, page, kind: str, x: float, y: float, **more) -> None:
        page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1, **more})

    def middle(self, page, selector: str) -> list[float]:
        return page.eval(f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")

    def test_motion_on_the_page(self) -> None:
        """動きのページは、そのページの枠の中で再生・前後ができる。枠は操作するまで置かず、置くのは 1 つ。描き直しても位置が残る。"""
        root = make(self.work)
        raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
        raw["player"] = {"autoplay": True, "sound": True}                     # 画面の枠では、勝手に始めず、鳴らさない
        (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8", newline="\n")
        html = '<section data-times="500,500,500"><h2>順に出るページ</h2><p data-step="1" data-dur="900">一</p><p data-step="2">二</p></section>'
        edit.apply(root, {"do": "add", "id": "steps", "title": "順に出るページ", "html": html})
        edit.apply(root, {"do": "mode", "page": "steps", "value": "motion"})
        page, by = self.screen(self.desk([]))
        page.until("state.deck.pages.every((p) => p.checked) && !state.busy", seconds=90, what="描けること")
        frames = "document.querySelectorAll('iframe.live').length"
        here = lambda words: page.until(f"sheets.get('steps').row.place.textContent + ' ' + sheets.get('steps').row.play.title === {json.dumps(words)}", what=words)
        self.assertEqual(page.eval(frames), 0)
        by.press("次の動きへ")
        page.until("document.querySelectorAll('iframe.live.on').length === 1", what="枠の用意")
        inner = page.frame("iframe.live")
        self.addCleanup(inner.close)
        inner.until("document.getAnimations().length > 0", seconds=2, what="画像の差し替えでなく、動いて見えること")
        here("2 / 3 動きを再生")
        time.sleep(1.2)
        here("2 / 3 動きを再生")                                              # autoplay の資料でも、進まない
        by.press("動きを再生")
        here("3 / 3 動きを再生")                                              # 最後で止まる。次のページへは行かない
        self.assertEqual(page.eval("[state.deck.pages.at(-1).id, cur]"), ["steps", "steps"])
        by.press("次の動きへ")                                                # 端では何もしない
        here("3 / 3 動きを再生")
        by.press("動きを再生")
        here("1 / 3 動きを止める")                                            # もう一度は、そのページの最初から
        here("3 / 3 動きを再生")
        page.eval("document.activeElement.blur()")
        self.key(page, "ArrowLeft")
        here("2 / 3 動きを再生")
        self.key(page, "ArrowRight")
        here("3 / 3 動きを再生")
        self.key(page, " ")
        here("1 / 3 動きを止める")
        self.key(page, " ")
        page.until("sheets.get('steps').row.play.title === '動きを再生'", what="止まる")
        page.eval("(() => { [...document.querySelectorAll('#pages .thumb')].at(-1).focus(); })()")
        self.key(page, "ArrowLeft")                                           # 小さな絵を選んだままでも使える
        here("1 / 3 動きを再生")
        self.key(page, "ArrowRight")
        here("2 / 3 動きを再生")

        stamp = page.eval("state.deck.stamp")                                 # 会話の側の直し → 描き直し
        f = root / "pages" / "steps.html"
        f.write_text(f.read_text(encoding="utf-8").replace("順に出るページ", "直したページ"), encoding="utf-8", newline="\n")
        page.until(f"state.deck.stamp !== {json.dumps(stamp)} && document.querySelector('iframe.live.on')?.src.includes('v=' + state.deck.stamp) && {frames} === 1", seconds=90, what="新しい中身の枠")
        here("2 / 3 動きを再生")

        with cli.alone(out_of(root)):                                         # ほかの書き出しが、出力を消して描き直している間
            info = out_of(root) / "deck-info.json"
            saved = info.read_bytes()
            info.unlink()
            shots = out_of(root) / "slides"
            shots.rename(out_of(root) / "slides.away")
            page.until("state.deck.drawing && !state.deck.pages.at(-1).steps.length", what="描き直しの途中")
            here("2 / 3 動きを再生")
            self.assertEqual(page.eval(frames), 1, "描き直しの途中で、枠を外した")
            page.eval("Live.drop(); render()")
            self.assertEqual(page.eval("[sheets.get('steps').row.note.hidden, sheets.get('steps').row.box.hidden, sheets.get('steps').row.play.hidden]"), [False, False, True])
            (out_of(root) / "slides.away").rename(shots)
            info.write_bytes(saved)
        page.until("!state.busy && !state.waiting && !state.deck.drawing && state.deck.pages.at(-1).steps.length === 3", seconds=90, what="描き直しの終わり")
        page.eval("sheets.get('steps').row.next.click()")
        page.until("!!document.querySelector('iframe.live.on')", what="枠の用意")

        stamp = page.eval("state.deck.stamp")
        f.write_text(f.read_text(encoding="utf-8").replace("500,500,500", "60000,60000,60000"), encoding="utf-8", newline="\n")
        page.until(f"state.deck.stamp !== {json.dumps(stamp)} && document.querySelector('iframe.live.on')?.src.includes('v=' + state.deck.stamp) && !state.busy && !state.deck.drawing", seconds=90, what="長い資料の枠")
        by.press("動きを再生")
        page.until("sheets.get('steps').row.play.title === '動きを止める'", what="再生中")
        old = page.eval("document.querySelector('iframe.live').src")
        f.write_text(f.read_text(encoding="utf-8").replace("直したページ", "もう一度直したページ"), encoding="utf-8", newline="\n")
        page.until(f"!state.busy && !state.deck.drawing && !{json.dumps(old)}.includes('v=' + state.deck.stamp)", seconds=90, what="再生中の描き直し")
        self.assertEqual(page.eval(f"[{frames}, document.querySelector('iframe.live').src]"), [1, old], "再生中に枠を取り替えた")
        page.eval("document.querySelector('iframe.live').contentWindow.postMessage({ qs: 'live', do: 'seek', stop: 3 }, '*')")   # 枠の側で再生が終わる
        page.until(f"document.querySelector('iframe.live.on')?.src.includes('v=' + state.deck.stamp) && {frames} === 1", seconds=8, what="終わったら取り替える")

        page.eval("scrollTo(0, 0)")
        page.until(f"{frames} === 0", what="離れたら画像に戻す")

    def test_the_viewed_page_is_recorded(self) -> None:
        """画面を開いたときと、ページを選んだとき（非表示スライドも）に、見ているページが .slide/view.json に残る。"""
        root = make(self.work)
        edit.apply(root, {"do": "page-set", "page": "plan", "key": "hidden", "value": True})
        page, _ = self.screen(self.desk([]))
        f = root / ".slide" / "view.json"

        def recorded(want: str) -> None:
            for _ in range(80):
                if f.is_file() and json.loads(f.read_text(encoding="utf-8"))["page"] == want:
                    return
                time.sleep(0.25)
            self.fail(f"{want} が残らない")

        recorded("cover")
        for want in ("plan", "cover", "end"):
            page.eval(f"choose({json.dumps(want)})")
            recorded(want)

    def test_memo_on_the_page(self) -> None:
        """⋮ と右下のボタンでメモを付け、件数と次の一手が出て、消せる。書きかけは、状態が届いても消えない。"""
        root = make(self.work)
        desk = self.desk([])
        page, by = self.screen(desk)
        page.until("state.deck.pages.every((p) => p.checked) && !state.busy", seconds=90, what="描けること")
        next_step = "document.getElementById('memo-next').hidden ? '' : document.getElementById('memo-next').textContent"

        by.press("このページにメモを付ける")
        by.write("1 ページ目へのメモ", "題を短く")
        desk.tell("別の知らせ")                                       # 状態が届いても、書きかけは残る
        page.until("state.say === '別の知らせ'", what="状態が届く")
        self.assertEqual(page.eval("sheets.get('cover').memo.input.value"), "題を短く")
        self.key(page, " ")                                           # 入力欄の Space は、動きの操作に取られない
        by.press("付ける")
        page.until(f"({next_step}) === 'メモ 1 件。会話で「メモを直して」と言う'", what="次の一手")
        by.press("2 ページ目の操作")
        by.choose("メモを付ける")
        by.write("2 ページ目へのメモ", "手順を 2 つに")
        by.press("付ける")
        page.until(f"({next_step}).startsWith('メモ 2 件')", what="2 件")
        by.find("button", "2 ページ目を開く: 受付の手順は 3 つに減らせる（メモ 1 件）")
        by.press("メモ「手順を 2 つに」を消す")
        page.until(f"({next_step}).startsWith('メモ 1 件')", what="消える")
        (root / ".slide" / "memos.json").unlink()                     # 会話の側が消した
        page.until(f"({next_step}) === '' && !document.querySelector('.memo li')", what="画面が気づく")
        page.raise_if_broken()

    def test_page_menu_on_the_thumbnail(self) -> None:
        """小さな絵の右クリックと Shift+F10 で、そのページの非表示を切り替える。見ているページは選び直さない。"""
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
        by.choose("非表示スライドに設定")
        self.settled(page, "cover,plan(隠),end")
        by.focus("非表示スライド: 受付の手順は 3 つに減らせる")
        self.key(page, "F10", 8)
        page.until("document.activeElement.textContent === 'スライドを表示'", what="キーで開く")
        self.key(page, "Escape")
        self.assertTrue(page.eval("document.getElementById('page-menu').hidden && document.activeElement.closest('li').dataset.id === 'plan'"))
        self.key(page, "F10", 8)
        by.choose("スライドを表示")
        self.settled(page, "cover,plan,end")
        self.assertFalse(page.eval("document.querySelector('h1').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })) === false"), "小さな絵の外では、ブラウザのメニューを止めない")
        for width in (900, 600, 390):
            page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 700, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.3)
            self.assertEqual(page.eval("[document.documentElement.scrollWidth, [...document.querySelectorAll('#pages li')].every((l) => l.scrollWidth <= l.clientWidth)]"), [width, True])
        by.press("ページの一覧")                                      # 390px で一覧を出しても、右クリックのメニューは一覧の手前に出る
        time.sleep(0.3)
        x, y = self.middle(page, "#pages li:nth-child(2) img")
        self.mouse(page, "mousePressed", x, y, button="right")
        self.mouse(page, "mouseReleased", x, y, button="right")
        page.until("!document.getElementById('page-menu').hidden", what="狭い幅の右クリック")
        self.assertTrue(page.eval("(() => { const r = document.getElementById('page-hide').getBoundingClientRect(); return document.elementFromPoint(r.left + 4, r.top + r.height / 2).closest('#page-menu') !== null; })()"), "メニューが一覧の後ろに隠れている")
        page.raise_if_broken()

    def test_scroll_follows_and_keeps_the_place(self) -> None:
        """縦に送ると一覧の選択が追い、最後のページまで選べる。描き直しと非表示では、見ている位置が動かない。画像は近くの分だけ読む。"""
        root = make(self.work)
        for n in range(4, 31):
            edit.apply(root, {"do": "add", "id": f"p{n}", "title": f"足した {n}", "html": f"<section><h2>足した {n}</h2></section>"})
        desk = self.desk([])
        page, by = self.screen(desk)
        ready = "!pending && !state.busy && !state.waiting && state.deck.pages.every((p) => p.checked)"
        page.until(ready, seconds=180, what="描けること")
        page.call("Page.reload")
        page.until("typeof state === 'object' && !!state && !!state.deck && document.querySelectorAll('#deck-pages li').length === 30", what="開き直し")
        time.sleep(1)
        loaded = "[...document.querySelectorAll('#deck-pages img')].filter((i) => i.complete && i.naturalWidth).length"
        self.assertLess(page.eval(loaded), 20, "開いた直後に、遠いページまで読んでいる")
        asked = page.eval("new Set(performance.getEntriesByType('resource').map((x) => x.name).filter((n) => /slide-\\d+\\.png/.test(n))).size")
        print(f"開いた直後に読んだページの画像: {asked} / 30")
        self.assertLess(asked, 25, "開いた直後に、遠いページの画像まで取りに行っている")
        current = "[cur, location.hash, document.querySelector('#pages [aria-current]').closest('li').dataset.id]"
        for width in (1280, 390):
            page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 800, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.5)
            page.eval("scrollTo(0, document.documentElement.scrollHeight)")
            page.until(f"{current}.join() === 'p30,#30,p30' && state.deck.page === 'p30'", what=f"{width}: 下まで送ると最後のページ")
            page.eval("scrollTo(0, 0)")
            page.until(f"{current}.join() === 'cover,#1,cover'", what=f"{width}: 先頭")
        page.call("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.5)
        by.press("30 ページ目を開く: 足した 30")
        time.sleep(1)
        self.assertEqual(page.eval("cur"), "p30", "末尾を選んだあと、前のページに戻った")
        for width in (600, 1280):                                     # 幅が変わっても、見ているページが残る
            by.press("20 ページ目を開く: 足した 20")
            time.sleep(0.5)
            page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 800, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(1)
            self.assertEqual(page.eval("[cur, Math.abs(fromHead(sheets.get('p20').li)) < 40]"), ["p20", True], f"幅 {width}")
        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        by.focus("1 ページ目を開く: 窓口を、ひとつにする")
        for _ in range(19):
            self.key(page, "ArrowDown")
        time.sleep(1.5)
        self.assertEqual(page.eval(current), ["p20", "#20", "p20"])
        y, far, near = page.eval("[scrollY, sheets.get('plan').img.src, sheets.get('p20').img.src]")
        edit.apply(root, {"do": "words", "page": "plan", "layer": "text", "item": 1, "to": "受付は 2 つにできる"})
        page.until(f"{ready} && sheets.get('plan').img.src !== {json.dumps(far)}", seconds=90, what="替わったページだけ差し替わる")
        self.assertEqual(page.eval("[scrollY, cur, sheets.get('p20').img.src]"), [y, "p20", near])
        top = "Math.round(fromHead(sheets.get('p20').li))"
        was = page.eval(top)
        page.eval("hide(entry('plan'), true)")
        page.until(f"{ready} && state.deck.order[1].hidden && location.hash === '#19'", seconds=90, what="遠いページを非表示に")
        self.assertEqual(page.eval(f"[{top}, cur]"), [was, "p20"])
        page.call("Page.reload")
        page.until("typeof state === 'object' && !!state && !!state.deck && cur === 'p20' && scrollY > 0", what="開き直すと、見ていたページ")
        page.raise_if_broken()

    def test_order_hide_scroll_show_and_pdf(self) -> None:
        """一覧はキーとつまむ操作で並べ替えられ、非表示にできる。スライドショーと PDF は、非表示スライドを出さず、並び順のとおり。"""
        root = make(self.work)
        page, by = self.screen(self.desk([]))
        page.until("state.deck.pages.every((p) => p.checked) && !state.busy", seconds=90, what="描けること")
        on = lambda pid: page.until(f"cur === '{pid}'", what=pid)

        by.focus("1 ページ目を開く: 窓口を、ひとつにする")             # ↑↓ はページ送り
        self.key(page, "ArrowDown")
        on("plan")
        self.key(page, "ArrowDown")
        on("end")
        self.key(page, "ArrowUp")
        on("plan")
        self.assertEqual(page.eval("document.activeElement.closest('li').dataset.id"), "plan")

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

        def menu(name: str, item: str) -> None:
            by.press(name)
            by.choose(item)

        second, gone = "2 ページ目の操作", "非表示スライド「受付の手順は 3 つに減らせる」の操作"
        self.assertEqual(page.eval("[...document.querySelectorAll('#pages button')].filter((b) => !b.classList.contains('thumb')).length"), 0, "一覧には小さな絵のほかにボタンを置かない")
        by.press("2 ページ目を開く: 受付の手順は 3 つに減らせる")
        on("plan")
        menu(second, "非表示スライドに設定")
        self.settled(page, "cover,plan(隠),end")
        self.assertEqual(page.eval("[cur, sheets.get('plan').li.classList.contains('off'), sheets.get('plan').img.naturalWidth > 0, sheets.get('plan').tag.textContent]"), ["plan", True, True, "非表示スライド"])
        by.focus("非表示スライド: 受付の手順は 3 つに減らせる")
        self.key(page, "ArrowUp", 1)                                  # 非表示スライドも、キーで並べ替えられる
        self.settled(page, "plan(隠),cover,end")
        self.key(page, "ArrowDown", 1)
        self.settled(page, "cover,plan(隠),end")
        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        on("cover")
        by.focus("1 ページ目を開く: 窓口を、ひとつにする")
        self.key(page, "ArrowDown")                                   # ↑↓ は非表示スライドにも止まる
        on("plan")
        menu(gone, "スライドを表示")
        self.settled(page, "cover,plan,end")
        menu(second, "非表示スライドに設定")
        self.settled(page, "cover,plan(隠),end")

        self.pick(by, "PDF")                                    # 隠したページは入らない
        self.said(page, "書き出した")
        pdf = (root / "out" / "deck.pdf").read_bytes()
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", pdf)), 2)
        page.until("[...document.querySelectorAll('#got a')].map((a) => a.textContent).join() === 'PDF を開く,PDF を保存する'", what="PDF の入口")

        by.press("1 ページ目を開く: 窓口を、ひとつにする")
        on("cover")
        page.eval("window.blank = 0; new MutationObserver(() => { if (document.getElementById('view').hidden) window.blank++; }).observe(document.getElementById('view'), { attributes: true })")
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
        page.eval("choose('cover')")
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
        first = "1 ページ目の操作"
        page.eval("choose('cover')")
        by.focus(first)                                               # キーだけで開けて選べる
        self.key(page, "Enter")
        page.until("document.activeElement.textContent === '画像をコピー'", what="メニューが開く")
        self.key(page, "ArrowDown")
        self.assertEqual(page.eval("document.activeElement.textContent"), "画像を保存")
        self.key(page, "Escape")
        self.assertTrue(page.eval("document.getElementById('page-menu').hidden && document.activeElement === sheets.get('cover').more"))
        by.press(first)
        by.choose("画像をコピー")
        page.until(f"{status}.includes('画像をコピーした')", what="コピーできた")
        self.assertEqual(page.eval("window.copied"), ["image/png", True])
        page.eval("navigator.clipboard.write = async () => { throw new DOMException('NotAllowedError'); }")
        by.press(first)
        by.choose("画像をコピー")                                      # 許されない場では、保存に切り替えて、そう言う
        page.until(f"{status}.includes('画像を保存した')", what="保存に切り替わる")
        self.assertEqual(page.eval("window.saved.length"), 1)
        by.press(first)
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
        self.assertEqual(page.eval("[document.querySelector('header').offsetHeight <= 52, Math.round(sheets.get('cover').li.getBoundingClientRect().width), document.documentElement.scrollWidth]"), [True, 390, 390])

        for width in (900, 600, 400):                                 # 狭い幅でも、一覧はほかの欄に重ならない。下まで送っても同じ
            page.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 420, "deviceScaleFactor": 1, "mobile": False})
            for y in (0, 100000):
                page.eval(f"scrollTo(0, {y})")
                time.sleep(0.3)
                self.assertEqual(page.eval("(() => { const r = (s) => document.querySelector(s).getBoundingClientRect(), p = r('#pages'); const hit = (b) => p.left < b.right && b.left < p.right && p.top < b.bottom && b.top < p.bottom;"
                                           " return [hit(r('main')), document.documentElement.scrollWidth <= innerWidth]; })()"), [False, True], f"幅 {width}・送り {y}")
        page.call("Emulation.clearDeviceMetricsOverride")
        page.eval("scrollTo(0, 0)")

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
        self.assertEqual(page.eval("document.title"), "Quick Slide")
        ready = "typeof state === 'object' && !!state && !!state.deck && !!state.deck.url && !state.busy"
        page.eval("document.querySelector('#decks a[href=\"/slides/other\"]').click()")
        page.until(f"location.pathname === '/slides/other' && {ready}", seconds=90, what="資料へ移る")
        self.assertEqual(page.eval("document.title"), "窓口をひとつに - Quick Slide")
        self.assertEqual(page.eval("[...document.querySelectorAll('#app-list [role=menuitem]')].filter((x) => !x.closest('[hidden]:not(#app-list)')).map((x) => x.textContent)"),
                         ["スライドショー（全画面）", "エクスポート", "操作の履歴"])      # 一覧へ戻るのは、帯の左端の ‹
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
        self.assertEqual(page.eval("document.title"), "Quick Slide")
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
        self.assertEqual(page.eval("document.title"), "Quick Slide")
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
        self.assertEqual(page.eval("document.title"), "資料 07（コピー） - Quick Slide")
        deck = self.work / page.eval("state.deck.key") / "deck.json"           # 題名が変わったら、タブの題名も追いかける
        deck.write_text(deck.read_text(encoding="utf-8").replace("資料 07（コピー）", "新しい題名"), encoding="utf-8", newline="\n")
        page.until("document.title === '新しい題名 - Quick Slide'", seconds=90, what="題名を追いかける")
        page.raise_if_broken()

    def test_empty_top_says_how(self) -> None:
        page, _ = self.screen(self.desk(), "")
        page.until("document.getElementById('none').textContent === '会話で「資料を作って」と頼む。' && !document.getElementById('none').hidden", what="案内")
        page.raise_if_broken()

"""言葉で直す画面（studio）を**本物のブラウザ**で、読み上げの名前（役割と名前）だけで辿って使う。

画面を操作するエージェントや読み上げの道具と同じく、見た目や CSS の名前に頼らない。書き手は偽物、描くのは本物の芯。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from studio_helpers import StudioCase, make, one  # noqa: E402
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
        by.write("文字 1 番（見出し）", "四月から始める")            # 言葉を使わず、欄で書き換える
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

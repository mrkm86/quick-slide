"""言葉で直す画面（studio・docs/adr/0042）: 頼んだ層だけが変わる・まとめて戻る・失敗を隠さない・外での変更を拾う・口の守り。

書き手（claude・codex）と絵を描く手は偽物。描くのと検査は本物の芯（Node と Chrome。無ければ skip）。
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import runnable
from studio_helpers import PAGES, WIDE, StudioCase, files, make, one, page_no

from quick_slide.studio import make as M
from quick_slide.studio import say as S
from quick_slide.studio.engine import deckio, edit
from quick_slide.studio.writer import Writer, WriterFailed

SHORT = "来月から始める"


class EditByWordsTests(StudioCase):
    def changed(self, root: Path, was: dict) -> set[str]:
        now = files(root)
        return {k for k in set(now) | set(was) if now.get(k) != was.get(k)}

    def test_heading_only_with_ideas(self) -> None:
        """「3 ページ目の見出しを短く」は見出しだけが変わり、案が残り、別の案に替えても undo 1 回で元に戻る。"""
        root = make(self.work)
        ideas = {"options": [{"title": t, "ops": [{"do": "words", "page": 3, "layer": "text", "item": 1, "to": t}]} for t in (SHORT, "始める月を決める")]}
        d = self.desk([ideas])
        was = files(root)
        told = self.say(d, "3 ページ目の見出しを短く")
        self.assertTrue(told["ok"], told)
        self.assertIn(f"3 ページ目の見出しを「{SHORT}」にした", told["said"])
        self.assertIn("検査の誤りは無い", told["said"])
        self.assertEqual(self.changed(root, was), {"pages/end.html", "deck.json"})     # deck.json は、同じ文だった題が付いてくる
        self.assertEqual((root / "pages" / "end.html").read_text(encoding="utf-8"), PAGES["end"].replace("来月から新しい窓口で始めることを決める", SHORT) + "\n")
        s = d.state()["deck"]
        self.assertEqual((s["page"], s["ideas"]["chosen"], len(s["ideas"]["options"])), ("end", 1, 2))
        self.assertIn("2 番の案にした", self.say(d, "2 番")["said"])
        self.assertIn("始める月を決める", (root / "pages" / "end.html").read_text(encoding="utf-8"))
        self.assertTrue(self.say(d, "元に戻して")["ok"])
        self.assertEqual(files(root), was)

    def test_taste_changes_one_key(self) -> None:
        """「全体をピッチ向けに」は、書き手を呼ばず、deck.json の taste だけを変える。"""
        root = make(self.work)
        d = self.desk()
        was = files(root)
        self.assertTrue(self.say(d, "全体をピッチ向けに")["ok"])
        self.assertEqual(self.changed(root, was), {"deck.json"})
        now, old = json.loads((root / "deck.json").read_text(encoding="utf-8")), json.loads(was["deck.json"])
        self.assertEqual({k for k in now if now[k] != old.get(k)}, {"taste"})
        self.assertEqual((now["taste"], self.pen.asked), ("pitch", []))

    def test_cover_to_picture_then_new_order(self) -> None:
        """「表紙だけ絵に」は表紙の描き方だけを変えて、絵も描く。中の文字を替えたら、置いてある絵も外して描き直す。undo で前の絵に戻る。"""
        root = make(self.work)
        d = self.desk([one({"do": "mode", "page": 1, "value": "image", "draw": {"words": ["窓口をひとつに"], "scene": "朝の受付で、ひとりが札を渡している"}})], self.painter())
        was = files(root)
        told = self.say(d, "表紙だけ絵に")
        self.assertTrue(told["ok"] and told["said"].endswith("絵を描いた"), told)
        self.assertEqual(self.changed(root, was) - {k for k in files(root) if k.startswith("assets/")}, {"deck.json"})
        raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
        self.assertEqual([p.get("mode") for p in raw["pages"]], ["image", None, None])
        self.assertEqual(len(self.painted()), 1)
        self.assertEqual(d.state()["deck"]["empty"], [])
        placed = root / "assets" / "gen" / "cover-page.png"
        if not placed.is_file():
            from PIL import Image
            placed.parent.mkdir(parents=True, exist_ok=True)
            Image.effect_noise((1920, 1080), 60).convert("RGB").save(placed)
        mine = placed.read_bytes()
        self.idle(d)
        d.ask("op", op={"do": "page-set", "page": "cover", "key": "draw", "value": {"words": ["ひとつの窓口"]}}, label="絵の中の文字を替える")
        s = self.idle(d, len(d.told) + 1)
        self.assertTrue(s["told"][-1]["ok"], s["told"][-1])
        self.assertEqual(len(self.painted()), 2)
        self.assertIn("ひとつの窓口", self.painted()[-1])
        self.assertFalse(placed.is_file() and placed.read_bytes() == mine, "前の注文の絵が残っている")
        self.assertTrue(self.say(d, "元に戻して")["ok"])
        self.assertEqual(placed.read_bytes(), mine)

    def test_outside_the_layer_is_refused(self) -> None:
        """頼んだ層の外・頼んでいないページ・もとに無い数字の直しは当てない。理由を返して 1 度だけ考え直させ、だめなら何も変えない。"""
        root = make(self.work)
        bad = [one({"do": "set", "key": "taste", "value": "pitch"}), one({"do": "words", "page": 3, "layer": "text", "item": 1, "to": "費用は 40% 減る"})]
        d = self.desk(bad)
        was = files(root)
        told = self.say(d, "3 ページ目の見出しを短く")
        self.assertFalse(told["ok"])
        self.assertIn("40", told["said"])
        self.assertEqual((files(root), len(self.pen.asked)), (was, 2))
        self.assertIn("はその外の直し", self.pen.asked[1])

    def test_swap_is_asked_once(self) -> None:
        """並びの直しは、ページごとに分けずに 1 回で考えさせる。"""
        root = make(self.work)
        d = self.desk([one({"do": "move", "page": 2, "to": 3}, title="入れ替える")])
        told = self.say(d, "2 ページ目と 3 ページ目を入れ替えて")
        self.assertTrue(told["ok"], told)
        self.assertEqual([p.id for p in deckio.load(root).pages], ["cover", "end", "plan"])
        self.assertEqual(len(self.pen.asked), 1)

    def test_lost_emphasis_is_said(self) -> None:
        root = make(self.work)
        d = self.desk()
        d.ask("op", op={"do": "words", "page": 2, "layer": "text", "item": 2, "to": "名前をたずねる"}, label="文字")
        said = self.idle(d, len(d.told) + 1)["told"][-1]["said"]
        self.assertIn("強調していた「聞く」は、文から消えたので外れた", said)
        self.assertIn("<li>名前をたずねる</li>", (root / "pages" / "plan.html").read_text(encoding="utf-8"))

    def test_new_error_goes_back_once_in_the_same_layer(self) -> None:
        """直しで誤りが出たら 1 度だけ書き手に戻す。頼まれた層の外まで直した答えは使わず、誤りを文で残す。"""
        root = make(self.work)
        long = "とても長い見出しを書いて、" * 70
        d = self.desk([one({"do": "words", "page": 3, "layer": "text", "item": 1, "to": long}), {"html": PAGES["end"].replace("<ul>", '<ul class="x">')}])
        told = self.say(d, "3 ページ目の見出しの言い回しを変えて")
        self.assertTrue(told["ok"], told)
        self.assertEqual(len(self.pen.asked), 2, told)
        self.assertRegex(told["said"], r"検査の誤りが \d+ 件ある")
        self.assertNotIn('class="x"', (root / "pages" / "end.html").read_text(encoding="utf-8"))

    def test_edit_survives_a_failed_repair(self) -> None:
        root = make(self.work)
        long = "とても長い見出しを書いて、" * 70
        d = self.desk([one({"do": "words", "page": 3, "layer": "text", "item": 1, "to": long}), WriterFailed("利用枠が尽きた")])
        told = self.say(d, "3 ページ目の見出しの言い回しを変えて")
        self.assertTrue(told["ok"], told)
        self.assertIn("誤りの直しは考えられなかった（利用枠が尽きた）", told["said"])
        self.assertIn(long, (root / "pages" / "end.html").read_text(encoding="utf-8"))

    def test_failed_drawing_is_not_success(self) -> None:
        """描く処理が落ちたら、前の結果を出したまま成功と言わない。"""
        make(self.work)
        d = self.desk()
        run = d.engine.run
        d.engine.run = lambda *a: (1, "NG: 描く道具が無い")
        told = self.say(d, "全体をピッチ向けに")
        self.assertFalse(told["ok"])
        self.assertIn("描く道具が無い", told["said"])
        self.assertFalse(any(p["checked"] for p in d.state()["deck"]["pages"]), "古い検査を、いまの形の検査と言っている")
        d.engine.run = run

    def test_file_changed_outside(self) -> None:
        """資料のファイルが外で変わったら、頼まなくても描き直して、版が進む。"""
        root = make(self.work)
        d = self.desk()
        f, v, stamp = root / "pages" / "end.html", d.v, d.state()["deck"]["stamp"]
        f.write_text(PAGES["end"].replace("人を決める", "当番を決める") + "\n", encoding="utf-8", newline="\n")
        got = threading.Event()
        for _ in range(600):
            s = d.state()
            if s["deck"]["stamp"] != stamp and not s["busy"]:
                got.set()
                break
            d.wait(s["v"], 0.2)
        self.assertTrue(got.is_set())
        self.assertGreater(d.v, v)
        self.assertIn("当番を決める", (root / "out" / "deck.html").read_text(encoding="utf-8"))

    def test_hand_painter_says_where_the_order_is(self) -> None:
        root = make(self.work)
        d = self.desk([one({"do": "mode", "page": 1, "value": "image", "draw": {"words": ["窓口をひとつに"], "scene": "朝の受付"}})])
        told = self.say(d, "表紙だけ絵に")
        self.assertIn("desk/.slide/orders に書いた", told["said"])
        order = (root / ".slide" / "orders" / "cover-page.md").read_text(encoding="utf-8")
        self.assertIn("朝の受付", order)
        self.assertIn("`assets/gen/cover-page.png`", order)


PLAN = {"title": "読書会の進め方", "slug": "reading", "taste": "paper", "brand": None, "pages": [
    {"id": "cover", "title": "読書会を続ける", "show": "", "facts": ["1 冊を分けて読む案"], "talk": "はじめに"},
    {"id": "way", "title": "分担を決めると続く", "show": "左右に 99% の帯", "facts": ["進行役", "記録役"], "talk": "役を分ける"},
    {"id": "ask", "title": "次の日取りを決める", "show": "", "facts": ["場所", "当番"], "talk": "決めてほしい"}]}


def bookish(page: dict | None = None, fix: dict | None = None):
    """1 冊を書く偽の書き手。page・fix は {ページ番号: 答え}。"""
    def ask(prompt: str) -> dict:
        if "1 冊のスライドの筋を決める" in prompt:
            return PLAN
        no = page_no(prompt)
        if "検査で誤りが出た" in prompt:
            return (fix or {}).get(no) or {"html": ""}
        p = PLAN["pages"][no - 1]
        tag = "h1" if no == 1 else "h2"
        return (page or {}).get(no) or {"html": f"<section{' data-role=\"cover\"' if no == 1 else ''}><{tag}>{p['title']}</{tag}><ul>{''.join(f'<li>{x}</li>' for x in p['facts'])}</ul></section>"}
    return ask


class NewDeckTests(StudioCase):
    def test_one_sentence_makes_a_deck(self) -> None:
        d = self.desk(bookish())
        told = self.say(d, "読書会を続けるための資料を作って")
        self.assertTrue(told["ok"], told)
        self.assertIn("3 ページの資料「読書会の進め方」を作った。検査の誤りは無い", told["said"])
        s = d.state()["deck"]
        self.assertEqual((s["key"], s["taste"], [p["no"] for p in s["pages"]]), ("reading", "paper", [1, 2, 3]))
        self.assertTrue(all(p["checked"] and p["image"] for p in s["pages"]))

    def test_one_page_fails(self) -> None:
        """1 ページだけ書けなくても、ほかのページは捨てない。書けなかったページと頼み方を言う。"""
        d = self.desk(bookish(page={2: WriterFailed("時間内に終わらなかった", stops=False)}))
        told = self.say(d, "読書会を続けるための資料を作って")
        self.assertTrue(told["ok"], told)
        self.assertIn("2 ページ目は書けなかった（時間内に終わらなかった）。「2 ページ目を作り直して」と頼める", told["said"])
        self.assertEqual(len(d.state()["deck"]["pages"]), 3)

    def test_quota_stops_everything(self) -> None:
        d = self.desk(bookish(page={2: WriterFailed("利用枠が尽きた")}))
        told = self.say(d, "読書会を続けるための資料を作って")
        self.assertEqual((told["ok"], told["said"]), (False, "利用枠が尽きた"))
        self.assertEqual(d.decks(), [])

    def test_numbers_of_the_layout_note_are_not_facts(self) -> None:
        """見せ方のメモに出てきた数字を、ページに書いたら断る。"""
        html = {"html": "<section><h2>分担を決めると続く</h2><p>99% が続いた</p></section>"}
        d = self.desk(bookish(page={2: html}))
        self.assertIn("もとに無い数字がある: 99", self.say(d, "読書会を続けるための資料を作って")["said"])

    def test_errors_go_back(self) -> None:
        d = self.desk(bookish(page={3: {"html": WIDE}}, fix={3: {"html": "<section><h2>次の日取りを決める</h2><p>場所と当番を決める</p></section>"}}))
        told = self.say(d, "読書会を続けるための資料を作って")
        self.assertIn("検査の誤りは無い", told["said"])
        self.assertEqual(sum("検査で誤りが出た" in p for p in self.pen.asked), 1)

    def test_long_material_is_refused(self) -> None:
        d = self.desk(bookish())
        d.ask("new", text="資料を作って", material="あ" * (M.MAX_MATERIAL + 1))
        self.assertIn("素材が長すぎる", self.idle(d, 1)["told"][-1]["said"])
        self.assertEqual(self.pen.asked, [])


class ReadingTests(StudioCase):
    def test_kinds(self) -> None:
        """資料を開いているときに、直しを「新しい 1 冊」と読み違えない。"""
        deck = deckio.load(make(self.work))
        want = {"資料の最後にまとめのページを作って": "write", "この資料を短くして": "write", "読書会の資料を作って": "new", "新しい資料を 5 枚で": "new", "資料を 6 ページで作って": "new",
                "スライドの 2 枚目を作り直して": "write", "3 ページ目": "go", "次": "go", "PDF にして": "export", "元に戻して": "undo", "2 番": "pick", "2 番の案にして": "pick", "止めて": "stop"}
        self.assertEqual({t: S.read(t, deck, "cover")["kind"] for t in want}, want)
        self.assertEqual(S.read("何でも", None, None)["kind"], "new")
        for t in ("2 ページ目と 3 ページ目を入れ替えて", "2 ページ目と 3 ページ目を 1 枚にまとめて", "3 ページ目を 2 ページ目の前に移して"):
            self.assertTrue(S.read(t, deck, "cover")["order"], t)
        self.assertFalse(S.read("3 ページ目の見出しを短く", deck, "cover")["order"])


class DoorTests(StudioCase):
    def test_only_our_screen_can_write(self) -> None:
        make(self.work)
        (self.work / "secret.txt").write_text("外に出さない", encoding="utf-8")
        d = self.desk()
        url = self.serve(d)
        say = {"text": "全体をピッチ向けに"}
        for more in ({"Host": "example.com"}, {"X_Slide": None}, {"Origin": "http://example.com"}, {"Content_Type": "text/plain"}):
            self.assertEqual(self.hit(url, "POST", "/api/say", say, **more)[0], 403, more)
        self.assertEqual(self.hit(url, "GET", "/api/state", Host="example.com")[0], 403)
        self.assertNotIn("全体をピッチ向けに", [t["asked"] for t in d.told])
        for path in ("/d/desk/../../secret.txt", "/d/desk/%2e%2e/deck.json", "/d/desk/deck.json", "/d/desk/deck-info.json", "/secret.txt", "/d/desk/slides/%2e%2e/inspect.json"):
            self.assertEqual(self.hit(url, "GET", path)[0], 404, path)
        code, head, body = self.hit(url, "GET", "/d/desk/deck.html")
        self.assertEqual((code, head["Content-Security-Policy"]), (200, "sandbox allow-scripts allow-downloads"))
        self.assertIn("default-src 'none'", self.hit(url, "GET", "/")[1]["Content-Security-Policy"])
        self.assertEqual(self.hit(url, "POST", "/api/op", {"op": {"do": "add", "html": "x"}})[0], 400)   # 画面から HTML は受けない
        self.assertEqual(self.hit(url, "POST", "/api/say", "{")[0], 400)
        self.assertEqual(self.hit(url, "POST", "/api/say", say)[0], 200)
        self.assertTrue(self.idle(d, len(d.told) + 1)["told"][-1]["ok"])

    def test_waiting_line(self) -> None:
        """変わったら、待っている口がすぐ返る。"""
        make(self.work)
        d = self.desk()
        url = self.serve(d)
        v = json.loads(self.hit(url, "GET", "/api/state")[2])["v"]
        t = threading.Timer(0.3, lambda: d.look("end"))
        t.start()
        got = json.loads(self.hit(url, "GET", f"/api/state?since={v}")[2])
        t.join()
        self.assertGreater(got["v"], v)


class AloneTests(unittest.TestCase):
    def test_no_old_server(self) -> None:
        """画面は、前のサーバ・DB・前の版のエンジンを読まない（消せる状態を保つ）。"""
        code = "import sys; import quick_slide.studio.main, quick_slide.studio.server; print('\\n'.join(m for m in sys.modules if m.startswith('quick_slide.')))"
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()
        self.assertEqual({m for m in got if not m.startswith("quick_slide.studio")},
                         {f"quick_slide.{m}" for m in ("childenv", "clidirs", "oscompat", "worker", "worker.proc", "writer", "writer.backends")})


class CommandWriterTests(StudioCase):
    def test_command(self) -> None:
        """書き手は、指示文を標準入力で受けて JSON を返すコマンドに替えられる。失敗の理由はそのまま出る。"""
        f = self.tmp / "pen.py"
        f.write_text("#!/usr/bin/env python3\nimport json, sys\nt = sys.stdin.read()\nif 'だめ' in t:\n    sys.exit('ログインが切れている')\nprint(json.dumps({'cannot': t[:3]}, ensure_ascii=False))\n", encoding="utf-8")
        f.chmod(0o755)
        w = Writer(runnable(f), threading.Event())
        self.assertEqual(w.ask("あいう"), {"cannot": "あいう"})
        with self.assertRaisesRegex(WriterFailed, "ログインが切れている") as e:
            w.ask("だめ")
        self.assertFalse(e.exception.stops)


if __name__ == "__main__":
    unittest.main()

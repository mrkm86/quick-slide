"""言葉で直す画面（studio・docs/adr/0042）: 頼んだ層だけが変わる・まとめて戻る・失敗を隠さない・外での変更を拾う・口の守り。

書き手（claude・codex）と絵を描く手は偽物。描くのと検査は本物の芯（Node と Chrome。無ければ skip）。
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from urllib.parse import quote

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import runnable
from studio_helpers import PAGES, WIDE, StudioCase, files, make, one, page_no

from quick_slide.studio import shelf
from quick_slide.studio import say as S
from quick_slide.studio.desk import Busy, Desk
from quick_slide.studio.engine import out_of
from slidecore import cli
from quick_slide.studio.engine import EngineFailed, deckio, edit, sources
from quick_slide.studio.server import Access, serve
from quick_slide.studio.writer import Writer, WriterFailed

SHORT = "来月から始める"
PITCH = one({"do": "set", "key": "taste", "value": "pitch"}, title="ピッチ向けにする")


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
        """「全体をピッチ向けに」は deck.json の taste だけを変える。設定で足りると書き手が答えたら、ページごとには聞かない。"""
        root = make(self.work)
        d = self.desk([PITCH])
        was = files(root)
        self.assertTrue(self.say(d, "全体をピッチ向けに")["ok"])
        self.assertEqual(self.changed(root, was), {"deck.json"})
        now, old = json.loads((root / "deck.json").read_text(encoding="utf-8")), json.loads(was["deck.json"])
        self.assertEqual({k for k in now if now[k] != old.get(k)}, {"taste"})
        self.assertEqual((now["taste"], len(self.pen.asked)), ("pitch", 1))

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
        first = d.state()["deck"]["pages"][0]["items"][0]
        self.assertEqual((first["layer"], first["no"]), ("picture", 1))
        ask, deck = "1 ページ目の見出しを短く", deckio.load(root)
        S.check(deck, {"ops": [{"do": "words", "page": 1, "layer": "picture", "item": 1, "to": "短い題"}]}, S.read(ask, deck, "cover"), ask)
        d.ask("op", op={"do": "words", "page": "cover", "layer": "picture", "item": 1, "was": first["lines"], "to": "ひとつの窓口"}, label="絵の中の文字を替える")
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
        self.assertIn("資料全体の設定（set）は変えない", self.pen.asked[1])

    def test_all_pages_is_not_the_cover(self) -> None:
        """「表紙だけ」と頼まれたのに、page を all にした・省いた・資料全体の設定を替えた答えは使わない。"""
        root = make(self.work)
        draw = {"words": ["窓口"], "scene": "朝の受付"}
        for bad in ({"do": "mode", "page": "all", "value": "image", "draw": draw}, {"do": "mode", "value": "image", "draw": draw}, {"do": "set", "key": "taste", "value": "pitch"}, {"do": "remove", "page": 2}):
            deck = deckio.load(root)
            with self.assertRaises(ValueError, msg=str(bad)):
                S.check(deck, {"ops": [bad]}, S.read("表紙だけ絵に", deck, "end"), "表紙だけ絵に")

    def test_one_digit_facts(self) -> None:
        known = {"12"}
        for t in ("売上は 5 倍", "3 割の人", "費用は 8%", "2 人で回す", "4 月に始める"):
            self.assertTrue(S.new_numbers([t], known), t)
        for t in ("3 つの班", "2 番の案", "1. 決める", "① 5", "3", "12 か所", "2 ページ目", "1 冊を分けて読む", "1 人ずつ", "3 分け"):
            self.assertEqual(S.new_numbers([t], known), [], t)

    def test_page_count_is_not_a_fact(self) -> None:
        self.assertEqual(S.in_ask("12 ページで、売上 40 億円の資料を作って"), {"40"})
        self.assertEqual(S.new_numbers(["前年の 5 倍"], S.in_ask("５ページの資料を作って")), ["5"])

    def test_open_waits_for_the_queue(self) -> None:
        """待っている頼みごとがあるうちは、別の資料を開かせない（別の資料に当ててしまう）。"""
        make(self.work)
        make(self.work, "other")
        d = self.desk([])
        d.open("desk")
        self.idle(d)
        d.ask("op", op={"do": "set", "key": "taste", "value": "pitch"}, label="調子")
        with self.assertRaises(Busy):
            d.open("other")
        self.idle(d, len(d.told) + 1)
        for _ in range(50):
            if not d.todo:
                break
            time.sleep(0.05)
        d.open("other")
        self.assertNotIn("taste", json.loads((self.work / "other" / "deck.json").read_text(encoding="utf-8")))

    def test_this_page_is_the_one_seen(self) -> None:
        """「このページ」「3 ページ目」は、頼んだときに見えていたページ。待っている間に別のページへ移っても、並びが変わっても、同じページに当たる。"""
        root = make(self.work)
        gate = threading.Event()

        def pen(prompt: str) -> dict:
            gate.wait(30)
            if "このページを消して" in prompt:
                return one({"do": "remove", "page": "plan"})
            return one({"do": "words", "page": 1, "layer": "text", "item": 1, "to": "短い題"})
        d = self.desk(pen)
        d.look("plan")
        n = len(d.told)
        d.ask("say", text="1 ページ目の見出しを短く")
        d.ask("say", text="このページを消して")
        d.look("end")
        edit.apply(root, {"do": "move", "page": "end", "to": 1})
        gate.set()
        s = self.idle(d, n + 2)
        self.assertTrue(all(t["ok"] for t in s["told"][-2:]), s["told"])
        raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
        self.assertEqual([p["id"] for p in raw["pages"]], ["end", "cover"])
        self.assertIn("短い題", (root / "pages" / "cover.html").read_text(encoding="utf-8"))

    def test_page_changed_while_thinking(self) -> None:
        """書き手が考えている間に、そのページが外で書き換わったら当てない。"""
        root = make(self.work)

        def pen(prompt: str) -> dict:
            edit.apply(root, {"do": "words", "page": "end", "item": 2, "to": "広い場所を決める"})
            return one({"do": "words", "page": 3, "layer": "text", "item": 1, "to": SHORT})
        d = self.desk(pen)
        told = self.say(d, "3 ページ目の見出しを短く")
        self.assertFalse(told["ok"], told)
        self.assertIn("書き換わった", told["said"])
        self.assertNotIn(SHORT, (root / "pages" / "end.html").read_text(encoding="utf-8"))

    def test_old_ideas_do_not_undo_others(self) -> None:
        """案を出したあとに、別の人が戻して別の直しを入れたら、案の番号は効かない（控えの番号が同じでも）。"""
        root = make(self.work)
        ideas = {"options": [{"title": t, "ops": [{"do": "words", "page": 3, "layer": "text", "item": 1, "to": t}]} for t in (SHORT, "始める月を決める")]}
        d = self.desk([ideas])
        self.assertTrue(self.say(d, "3 ページ目の見出しを短く")["ok"])
        edit.undo(root)
        edit.apply(root, {"do": "words", "page": "plan", "item": 1, "to": "手順は減らせる"})
        self.idle(d)
        self.assertFalse(self.say(d, "2 番")["ok"])
        self.assertIn("手順は減らせる", (root / "pages" / "plan.html").read_text(encoding="utf-8"))

    def test_stopped_drawing_says_the_edit_is_in(self) -> None:
        """当てたあとに描く所で止まったら、直しは入っていると言う。勝手に描き直し始めない。"""
        root = make(self.work)
        d = self.desk([PITCH])
        real = d.engine.build
        d.engine.build = mock.Mock(side_effect=EngineFailed("止めた"))
        told = self.say(d, "全体をピッチ向けに")
        self.assertFalse(told["ok"])
        self.assertIn("直しは入っている", told["said"])
        self.assertIn('"taste": "pitch"', (root / "deck.json").read_text(encoding="utf-8"))
        time.sleep(2.5)
        self.assertEqual(d.engine.build.call_count, 1)
        d.engine.build = real
        self.assertTrue(self.say(d, "元に戻して")["ok"])

    def test_deck_with_music_can_be_edited(self) -> None:
        """曲やブランドのファイルを使う資料でも、書き手の直しを確かめられる。"""
        root = make(self.work, player={"bgm": "assets/a.mp3"})
        (root / "assets").mkdir()
        (root / "assets" / "a.mp3").write_bytes(b"x")
        deck, ask = deckio.load(root), "3 ページ目の見出しを短く"
        got = S.check(deck, one({"do": "words", "page": 3, "layer": "text", "item": 1, "to": SHORT})["options"][0], S.read(ask, deck, "end"), ask)
        self.assertEqual(got[0]["page"], "end")
        self.assertEqual((root / "assets" / "a.mp3").read_bytes(), b"x")

    def test_look_is_only_for_the_look(self) -> None:
        """見た目の直しと名乗ったら、言い回しや図の直しを紛れ込ませない。描いた絵の無いページで、絵の描き直しを受けない。"""
        deck, ask = deckio.load(make(self.work)), "3 ページ目の文字を大きく"
        for op in ({"do": "page", "page": 3, "layer": "look", "html": PAGES["end"].replace("人を決める", "当番を決める")},
                   {"do": "page", "page": 3, "layer": "look", "html": PAGES["end"].replace("</section>", "<svg width='9' height='9'></svg></section>")},
                   {"do": "redraw", "page": 3, "note": "夜にする"}):
            with self.assertRaises(ValueError, msg=str(op)):
                S.check(deck, {"ops": [op]}, S.read(ask, deck, "end"), ask)

    def test_where(self) -> None:
        """ページの指し方。番号・漢数字・範囲・表紙・最後・この・全体。言っていなければ None。"""
        deck = deckio.load(make(self.work))
        want = {"3 ページ目の見出しを短く": ["end"], "三枚目だけ順に出るように": ["end"], "2と3枚目の数字を目立たせて": ["plan", "end"], "一から三ページは字が多い": ["cover", "plan", "end"], "表紙だけ絵に": ["cover"], "最後のページの図を大きく": ["end"],
                "この1枚だけ絵にして": ["plan"], "1 ページ目を1枚の絵にして": ["cover"], "この1枚の画像を大きく": ["plan"], "1枚の画像を足して": None, "全体を落ち着かせて": ["cover", "plan", "end"], "人を右に寄せて": None}
        self.assertEqual({t: S.where(t, deck, "plan") for t in want}, want)
        with self.assertRaises(deckio.DeckError):
            S.where("9 ページ目を直して", deck)

    def test_removing_a_part_is_not_removing_the_page(self) -> None:
        """「3 ページ目の図を消して」で、ページを外さない。書き手がページを外す答えを返しても断る。"""
        deck = deckio.load(make(self.work))
        for ask in ("3 ページ目の図を消して", "このページの文字を消して", "3 ページ目の見出しを消して", "見出しの色を元に戻して", "3 ページ目に画像が欲しい"):
            how = S.read(ask, deck, "end")
            self.assertEqual(how["kind"], "write", ask)
            with self.assertRaises(ValueError, msg=ask):
                S.check(deck, {"ops": [{"do": "remove", "page": 3}]}, how, ask)
        for ask in ("このページの変更を元に戻して", "2ページ目を元に戻して", "最後を元に戻して"):      # 別のページの直しを、黙って戻さない
            with self.assertRaises(deckio.DeckError, msg=ask):
                S.read(ask, deck, "end")
        self.assertEqual(S.read("画像で書き出して", deck, "end")["kind"], "export")
        self.assertEqual(S.read("それでも戻して", deck, "end"), {"kind": "undo", "force": True})

    def test_waiting_edit_stays_with_its_deck(self) -> None:
        """待っている間に開いている資料が変わった直しは、別の資料に当てない。"""
        make(self.work)
        other = make(self.work, "other")
        d = self.desk()
        d.open("desk")
        self.idle(d)
        go = threading.Event()
        d.do_slow = lambda: go.wait(60) and "待った"
        n = len(d.told)
        d.ask("slow", label="待つ")
        d.ask("op", op={"do": "set", "key": "taste", "value": "pitch"}, label="調子")
        d._open(other)
        go.set()
        s = self.idle(d, n + 2)
        self.assertEqual([t["ok"] for t in s["told"][-2:]], [False, False], s["told"])
        self.assertIn("いまの資料が違う", s["told"][-1]["said"])
        self.assertNotEqual(s["deck"]["taste"], "pitch")

    def test_lost_output_is_said(self) -> None:
        make(self.work)
        d = self.desk()
        rep = d.engine.build(d.root) | {"failed": ["thumbs"]}
        self.assertIn("作れなかった出力がある: thumbs", d._checked(rep))

    def test_change_while_drawing(self) -> None:
        """描いている間に外で変わった分を、描いたことにしない。"""
        root = make(self.work)
        d = self.desk([PITCH])
        run, f = d.engine.run, root / "pages" / "end.html"

        def during(*a):
            got = run(*a)
            d.engine.run = run
            f.write_text(PAGES["end"].replace("人を決める", "当番を決める") + "\n", encoding="utf-8", newline="\n")
            os.utime(f, ns=(1, 1))                            # 時刻が古くても、中身の印で気づく
            return got
        d.engine.run = during
        self.say(d, "全体をピッチ向けに")
        for _ in range(600):
            if "当番を決める" in (root / "out" / "deck.html").read_text(encoding="utf-8"):
                return
            time.sleep(0.1)
        self.fail("描き直さない")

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
        d = self.desk([PITCH])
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

    def test_hide_and_move_keep_the_seen_page(self) -> None:
        """画面で隠す・並べ替えるとき、見ているページは動かない。見ていたページを隠したら、隣を見せる。"""
        make(self.work)
        d = self.desk([])

        def op(**x) -> dict:
            d.ask("op", op=x, label="直す")
            s = self.idle(d, len(d.told) + 1)
            self.assertTrue(s["told"][-1]["ok"], s["told"][-1])
            return s["deck"]
        d.look("plan")
        s = op(do="move", page="end", after=0)
        self.assertEqual((s["page"], [p["id"] for p in s["pages"]]), ("plan", ["end", "cover", "plan"]))
        s = op(do="page-set", page="plan", key="hidden", value=True)
        self.assertEqual((s["page"], [(x["id"], x["hidden"]) for x in s["order"]]), ("cover", [("end", False), ("cover", False), ("plan", True)]))
        self.assertTrue(s["order"][2]["image"], "隠したページの絵が無い")

    def test_hide_by_words(self) -> None:
        """言葉で「隠して」と頼んでも、成功と出て描き直し、見ていたページの隣を見せる。"""
        make(self.work)
        d = self.desk([one({"do": "page-set", "page": 3, "key": "hidden", "value": True})])
        d.look("end")
        told = self.say(d, "3 ページ目を隠して")
        self.assertTrue(told["ok"], told)
        s = self.idle(d)["deck"]
        self.assertEqual((s["page"], [p["checked"] for p in s["pages"]], [x["hidden"] for x in s["order"]]), ("plan", [True, True], [False, False, True]))

    def test_hand_painter_says_where_the_order_is(self) -> None:
        root = make(self.work)
        d = self.desk([one({"do": "mode", "page": 1, "value": "image", "draw": {"words": ["窓口をひとつに"], "scene": "朝の受付"}})])
        told = self.say(d, "表紙だけ絵に")
        self.assertIn("desk/.slide/orders に書いた", told["said"])
        order = (root / ".slide" / "orders" / "cover-page.md").read_text(encoding="utf-8")
        self.assertIn("朝の受付", order)
        self.assertIn("`assets/gen/cover-page.png`", order)


class NoNewDeckTests(StudioCase):
    def test_new_deck_is_asked_in_conversation(self) -> None:
        """画面では新しい資料を作らない。言葉で頼まれても、書き手を呼ばずに、そう言う。"""
        make(self.work)
        d = self.desk()
        told = self.say(d, "読書会を続けるための資料を作って")
        self.assertFalse(told["ok"], told)
        self.assertIn("会話で「資料を作って」と頼む", told["said"])
        self.assertEqual((self.pen.asked, len(d.decks())), ([], 1))
        url = self.serve(d)
        self.assertEqual(self.hit(url, "POST", "/api/new", {"text": "資料を作って"})[0], 400)
        self.assertEqual(self.hit(url, "GET", "/slides")[0], 200)


class CardTests(StudioCase):
    """一覧のカードの操作。資料のフォルダの中の印と、作業フォルダの中の控えだけで持つ。"""

    def setUp(self) -> None:
        super().setUp()
        self.root = make(self.work, "組/2026-01-02_二冊目 #2")
        self.d = self.desk()
        self.url = self.serve(self.d)
        self.key = "組/2026-01-02_二冊目 #2"

    def card(self, do: str, key: str = "", value=None, **headers) -> tuple[int, dict]:
        code, _, body = self.hit(self.url, "POST", "/api/card", {"do": do, "deck": key or self.key, "value": value}, **headers)
        return code, json.loads(body)

    def rows(self) -> dict[str, dict]:
        return {r["key"]: r for r in self.d.state()["decks"]}

    def test_kind_of_deck(self) -> None:
        """カードの札は deck.json の描き方から。出すページが全部同じならそれ、混ざっていれば資料の既定。分からなければ出さない。"""
        f = self.root / "deck.json"
        raw = json.loads(f.read_text(encoding="utf-8"))
        def kind(deck=None, *modes, hidden=()) -> str:
            pages = [{**p, **({"mode": m} if m else {}), **({"hidden": True} if i in hidden else {})} for i, (p, m) in enumerate(zip(raw["pages"], modes or (None,) * 3))]
            f.write_text(json.dumps({**raw, **({"mode": deck} if deck else {}), "pages": pages}), encoding="utf-8", newline="\n")
            return self.rows()[self.key]["kind"]
        self.assertEqual([kind(), kind("image"), kind("motion")], ["html", "image", "motion"])
        self.assertEqual([kind(None, "motion", "motion", "motion"), kind(None, "image", None, "motion"), kind("motion", "image", None, None)], ["motion", "html", "motion"])
        self.assertEqual(kind(None, "image", "image", None, hidden=(2,)), "image")
        self.assertEqual([kind("slideshow"), kind(None, hidden=(0, 1, 2))], ["", ""])
        f.write_text("{", encoding="utf-8", newline="\n")
        self.assertEqual(self.rows()[self.key]["kind"], "")

    def test_viewed_page_is_left_for_the_conversation(self) -> None:
        """画面で見ているページは .slide/view.json に残る。更新日も直しの履歴も動かさない。非表示スライドも残す。"""
        f, say = self.root / ".slide" / "view.json", lambda page, **more: self.hit(self.url, "POST", "/api/page", {"page": page, "viewed": True, **more}, X_Deck=quote(self.key, safe=""))[0]
        edit.apply(self.root, {"do": "page-set", "page": "plan", "key": "hidden", "value": True})
        was = (self.rows()[self.key]["updated"], edit.history(self.root))
        for page in ("end", "plan"):
            self.assertEqual(say(page), 200)
            got = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual((sorted(got), got["page"]), (["at", "page"], page))
            self.assertLess(abs((datetime.now().astimezone() - datetime.fromisoformat(got["at"])).total_seconds()), 60)
        self.assertEqual((self.rows()[self.key]["updated"], edit.history(self.root)), was)
        self.assertEqual(say("nothing"), 400)
        self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["page"], "plan")
        was = f.read_bytes()
        self.assertEqual(say("end", viewed=False, stop=1, stops=2), 200)          # 動きの位置だけの知らせでは、書かない
        self.assertEqual(f.read_bytes(), was)
        shutil.rmtree(f.parent)
        f.parent.write_bytes(b"x")                                                # 書けなくても、画面は使える
        self.assertEqual(say("cover"), 200)
        self.assertEqual(json.loads(self.hit(self.url, "GET", "/api/state?deck=" + quote(self.key, safe=""))[2])["deck"]["page"], "cover")

    def test_missing_pictures_say_whether_to_wait(self) -> None:
        """表紙の無いカードは、どこかが描いている間だけ「待てば出る」。描く人がいなければ出ないと言う。"""
        self.d.root = None                                                     # 一覧を見ているだけの画面
        shutil.rmtree(out_of(self.root), ignore_errors=True)                   # まだ描いていない資料
        self.assertEqual((self.rows()[self.key]["image"], self.rows()[self.key]["drawing"]), ("", False))
        with cli.alone(out_of(self.root)):                                     # 会話の側の書き出しが描いている
            self.assertTrue(self.rows()[self.key]["drawing"])
        self.assertFalse(self.rows()[self.key]["drawing"])

    def test_marks_stay_inside_the_deck(self) -> None:
        was = self.rows()[self.key]["updated"]
        for do, field in (("pin", "pinned"), ("archive", "archived")):
            self.assertEqual(self.card(do, value=True)[0], 200)
            self.assertEqual((self.rows()[self.key][field], self.rows()[self.key]["updated"]), (True, was))
        self.assertEqual(sorted(f.name for f in (self.root / ".slide").iterdir() if f.name in ("pinned", "archived")), ["archived", "pinned"])
        self.assertEqual(self.d.find(self.key), self.root)                     # アーカイブしても、URL では開ける
        self.card("pin", value=False)
        self.card("archive", value=False)
        self.assertEqual((self.rows()[self.key]["pinned"], self.rows()[self.key]["archived"]), (False, False))

    def test_rename_keeps_folder_and_cover(self) -> None:
        cover = (self.root / "pages" / "cover.html").read_bytes()
        self.assertEqual(self.card("rename", value="  客先 A への  提案 ")[0], 200)
        self.assertEqual((self.rows()[self.key]["title"], (self.root / "pages" / "cover.html").read_bytes()), ("客先 A への 提案", cover))
        self.assertEqual(self.card("rename", value=" ")[0], 400)

    def test_copy(self) -> None:
        (self.root / "out").mkdir(exist_ok=True)
        (self.root / "out" / "deck.pdf").write_bytes(b"x")
        for rel in ("pictures/a.png", "hidden/end.png", "pinned", "proposals.json"):
            f = self.root / ".slide" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"x")
        first, second = self.card("copy")[1]["key"], self.card("copy")[1]["key"]
        day = time.strftime("%Y-%m-%d")
        self.assertEqual((first, second), (f"組/{day}_二冊目 #2", f"組/{day}_二冊目 #2-2"))
        made = self.work / first
        self.assertEqual(self.rows()[first]["title"], "窓口をひとつに（コピー）")
        self.assertEqual(files(made).keys(), files(self.root).keys())
        self.assertEqual(sorted(f.relative_to(made / ".slide").as_posix() for f in (made / ".slide").rglob("*") if f.is_file() and f.name != "edit.lock"), ["hidden/end.png", "pictures/a.png"])
        self.assertFalse((made / "out").exists())
        self.assertEqual([p.name for p in made.parent.iterdir() if p.name.startswith(".")], [])

    def test_copy_reuses_painted_pictures(self) -> None:
        """絵のページを持つ資料の複製は、開いて描き直しても、絵を描き直さない。"""
        root = make(self.work, "ehon")
        d = self.desk([one({"do": "mode", "page": 1, "value": "image", "draw": {"words": ["窓口をひとつに"], "scene": "朝の受付"}})], self.painter())
        d.open("ehon")
        self.say(d, "表紙だけ絵に")
        self.assertEqual(len(self.painted()), 1)
        made = shelf.apply(d.work, root, "copy", None)[1]
        d.open(d.key(made))
        rep = d.engine.build(made)
        self.assertEqual((len(self.painted()), [f["rule"] for f in rep["pages"][0]["findings"] if f["rule"] == "empty-slot"]), (1, []))

    def test_trash_keeps_the_folder(self) -> None:
        before = files(self.root)
        for _ in range(2):                                                     # 同じ名前を 2 回消しても、ぶつからない
            self.assertEqual(self.card("trash")[0], 200)
            self.assertFalse(self.root.exists())
            self.assertEqual(self.rows(), {})
            make(self.work, self.key)
        kept = sorted((self.work / ".trash").glob("*/組/*"))
        self.assertEqual(len(kept), 2)
        self.assertEqual(files(kept[0]), before)

    def test_refused(self) -> None:
        for key in ("..", "無い", "組/../組/2026-01-02_二冊目 #2"):
            self.assertEqual(self.card("trash", key)[0], 400, key)
        self.assertEqual(self.card("trash", Origin="http://example.com")[0], 403)
        self.assertEqual(self.card("trash", Host="example.com")[0], 403)
        self.assertEqual(self.card("nope")[0], 400)
        self.d.open(self.key)
        self.idle(self.d)
        go = threading.Event()
        self.d.do_slow = lambda: go.wait(60) and "待った"
        self.d.ask("slow", label="待つ")
        self.assertEqual(self.card("trash")[0], 409)                           # 頼みごとの途中は消さない
        go.set()
        self.idle(self.d)
        self.assertTrue(self.root.is_dir())

    def test_folder_that_is_a_deck_itself(self) -> None:
        d = self.desk()
        d.work = self.root
        for do in ("trash", "copy"):
            with self.assertRaises(deckio.DeckError):
                shelf.apply(d.work, self.root, do, None)
        self.assertTrue(self.root.is_dir())


class MemoTests(StudioCase):
    """ページのメモ。画面が集め、会話が消す。資料そのものには響かない。"""

    def setUp(self) -> None:
        super().setUp()
        self.root = make(self.work)
        self.d = self.desk()
        self.url = self.serve(self.d)

    def post(self, **body) -> int:
        return self.hit(self.url, "POST", "/api/memo", body)[0]

    def rows(self) -> dict[str, list[str]]:
        return {x["id"]: [m["text"] for m in x["memos"]] for x in self.d.state()["deck"]["order"]}

    def cli(self, *args: str) -> str:
        script = Path(__file__).resolve().parents[1] / "skills" / "quick-slide" / "scripts" / "slide.py"
        got = subprocess.run([sys.executable, str(script), "memo", str(self.root), *args], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout

    def test_memo_does_not_touch_the_deck(self) -> None:
        edit.apply(self.root, {"do": "page-set", "page": "end", "key": "hidden", "value": True})
        self.idle(self.d)
        was = (files(self.root), edit.history(self.root), sources(self.root))
        self.assertEqual([self.post(page="plan", text=" 見出しを\n短く "), self.post(page="end", text="非表示にも付く")], [200, 200])
        self.assertEqual(self.rows(), {"cover": [], "plan": ["見出しを 短く"], "end": ["非表示にも付く"]})
        self.assertEqual((files(self.root), edit.history(self.root), sources(self.root)), was)
        self.assertEqual([self.post(page="plan", text="  "), self.post(page="nothing", text="x"), self.post(page="plan", text="長" * 501), self.post(done="nothing")], [400] * 4)
        first = self.d.state()["deck"]["order"][1]["memos"][0]["id"]
        self.assertEqual(self.post(done=first), 200)
        self.assertEqual(self.rows()["plan"], [])

    def test_conversation_side_and_the_screen_follows(self) -> None:
        self.assertIn("メモを付けた", self.cli("--page", "2", "--add", "手順の 2 つ目を変える"))
        self.assertEqual(self.rows()["plan"], ["手順の 2 つ目を変える"])      # 画面に出たあと、すぐ消されても気づく
        listed = self.cli()
        self.assertIn("2 ページ目 plan", listed)
        self.assertIn("メモ 1 件", listed)
        v = self.d.state()["v"]
        self.cli("--done", listed.split("\t")[0])
        self.assertGreater(self.d.wait(v, 30)["v"], v)                 # 会話が消したことに、画面が自分で気づく
        self.assertEqual(self.rows()["plan"], [])
        self.assertFalse((self.root / ".slide" / "memos.json").exists())

    def test_removed_page_hides_its_memo_until_undo(self) -> None:
        self.post(page="plan", text="ここ")
        edit.apply(self.root, {"do": "remove", "page": "plan"})
        self.assertEqual(sum(map(len, self.rows().values())), 0)
        self.assertIn("メモ 0 件", self.cli())
        edit.undo(self.root)
        self.assertEqual(self.rows()["plan"], ["ここ"])


class ReadingTests(StudioCase):
    def test_kinds(self) -> None:
        """資料を開いているときに、直しを「新しい 1 冊」と読み違えない。"""
        deck = deckio.load(make(self.work))
        want = {"資料の最後にまとめのページを作って": "write", "この資料を短くして": "write", "読書会の資料を作って": "new", "新しい資料を 5 枚で": "new", "資料を 6 ページで作って": "new", "朝市を始める提案の資料を、出店する店の人向けに 5 ページで作って": "new", "この資料をもとに 1 枚作って": "write", "資料を見やすくして、まとめを作って": "write",
                "スライドの 2 枚目を作り直して": "write", "3 ページ目": "go", "次": "go", "PDF にして": "export", "動画にして": "export", "動画の話を足して": "write", "元に戻して": "undo", "やっぱり元に戻して": "undo", "最後の直しを元に戻して": "undo", "見出しの色を元に戻して": "write", "3 ページ目を図解に戻して": "write", "全体をピッチ向けに": "write", "この絵を夜にして": "write", "2 番": "pick", "2 番の案にして": "pick", "止めて": "stop"}
        self.assertEqual({t: S.read(t, deck, "cover")["kind"] for t in want}, want)
        self.assertEqual(S.read("何でも", None, None)["kind"], "new")
        for t in ("2 ページ目と 3 ページ目を入れ替えて", "2 ページ目と 3 ページ目を 1 枚にまとめて", "3 ページ目を 2 ページ目の前に移して"):
            self.assertTrue(S.read(t, deck, "cover")["order"], t)
        self.assertFalse(S.read("3 ページ目の見出しを短く", deck, "cover")["order"])


class DoorTests(StudioCase):
    def test_frame_script_only_in_the_screen(self) -> None:
        """画面の側の動きは、スライドショーの枠で開くときだけ足す。資料の CSP には、その分のハッシュが入る。"""
        root = make(self.work)
        d = self.desk([])
        url = self.serve(d)
        disk = (root / "out" / "deck.html").read_bytes()
        self.assertEqual(self.hit(url, "GET", "/d/desk/deck.html")[2], disk)
        got = self.hit(url, "GET", "/d/desk/deck.html?show=1")[2].decode("utf-8")
        self.assertEqual(self.hit(url, "GET", "/d/desk/deck.html?live=1")[2].decode("utf-8"), got)      # ページの動きを見る枠も、同じ差し込み
        js = got.rsplit("<script>", 1)[1].split("</script>")[0]
        self.assertIn('qs: "leave"', js)
        self.assertIn("'sha256-" + base64.b64encode(hashlib.sha256(js.encode("utf-8")).digest()).decode() + "'", got.split("</head>")[0])

    def test_only_our_screen_can_write(self) -> None:
        make(self.work)
        (self.work / "secret.txt").write_text("外に出さない", encoding="utf-8")
        d = self.desk([PITCH])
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

    def test_same_number_again(self) -> None:
        """閉じてすぐ開き直しても、同じ番号（同じ URL）。ほかの画面が使っている番号は取らず、次へ移る。"""
        d = self.desk()
        first = serve(d, 0)
        port = first.server_address[1]
        t = threading.Thread(target=first.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/api/state")
        c.getresponse().read()
        first.shutdown()
        first.server_close()                     # サーバの側から先に閉じる（口が TIME_WAIT で残る）
        c.close()
        t.join(10)
        again = serve(d, port)
        self.addCleanup(again.server_close)
        self.assertEqual(again.server_address[1], port)
        other = serve(d, port)
        self.addCleanup(other.server_close)
        self.assertNotEqual(other.server_address[1], port)

    def test_deck_urls(self) -> None:
        """資料は URL で決まる。2 冊を同時に受け持ち、無い名前は 404。一覧は新しく直した順で、表紙とページ数を出す。"""
        first = make(self.work, "2026-01-01_first")
        second = make(self.work, "組/2026-02-02_二冊目 #2")                  # 入れ子・日本語・空白・記号
        os.utime(first / "deck.json", (time.time() - 3600,) * 2)
        for f in (first / "pages").iterdir():
            os.utime(f, (time.time() - 3600,) * 2)
        hub = Desk(self.work, "none", "hand", auto=False)
        url = self.serve(hub)
        a, b = "2026-01-01_first", "組/2026-02-02_二冊目 #2"
        for path in ("/", "/slides/" + quote(a), "/slides/" + quote(b), "/slides/nothing"):
            self.assertIn(b"studio.js", self.hit(url, "GET", path)[2], path)
        rows = json.loads(self.hit(url, "GET", "/api/state")[2])["decks"]
        self.assertEqual([(r["key"], r["pages"], r["image"]) for r in rows], [(b, 3, ""), (a, 3, "")])

        def state(key: str) -> dict:
            code, _, body = self.hit(url, "GET", "/api/state?deck=" + quote(key, safe=""))
            self.assertEqual(code, 200, body)
            return json.loads(body)
        self.assertEqual((state(a)["deck"]["key"], state(b)["deck"]["key"]), (a, b))
        self.assertEqual(self.hit(url, "POST", "/api/page", {"page": "end"}, X_Deck=quote(a, safe=""))[0], 200)
        self.assertEqual((state(a)["deck"]["page"], state(b)["deck"]["page"]), ("end", "cover"), "片方で送ったら、もう片方も動いた")
        self.assertEqual(self.hit(url, "GET", "/api/state?deck=nothing")[0], 404)
        self.assertEqual(self.hit(url, "GET", "/api/state?deck=..%2F..")[0], 404)
        self.assertEqual(self.hit(url, "POST", "/api/undo", {}, X_Deck="nothing")[0], 400)

    def test_other_names_only_when_configured(self) -> None:
        """指定が無ければ localhost だけ。指定した名前は通し、ほかは断る。見出しで人を絞れる。localhost は今までどおり。"""
        make(self.work)
        d = self.desk([])
        far = "machine.example.net:10447"

        def serving(cfg) -> str:
            srv = serve(d, 0, access=Access(cfg))
            t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            t.start()
            self.addCleanup(lambda: (srv.shutdown(), srv.server_close(), t.join(10)))
            return f"http://127.0.0.1:{srv.server_address[1]}"

        def get(url: str, **headers) -> int:
            return self.hit(url, "GET", "/api/state", **headers)[0]

        def post(url: str, **headers) -> int:
            return self.hit(url, "POST", "/api/page", {"page": "end"}, **headers)[0]

        url = serving(None)
        self.assertEqual((get(url), get(url, Host=far), post(url, Host=far)), (200, 403, 403))
        url = serving({"allow_hosts": [far]})
        self.assertEqual(self.hit(url, "GET", "/favicon.ico", Host=far)[0], 200)
        self.assertEqual((get(url), get(url, Host=far), get(url, Host="other.example.net")), (200, 200, 403))
        self.assertEqual(post(url, Host=far, Origin=f"https://{far}"), 200)
        for origin in ("https://other.example.net", "http://127.0.0.1:1"):
            self.assertEqual(post(url, Host=far, Origin=origin), 403, origin)
        self.assertEqual(post(url, Origin=f"https://{far}"), 403, "localhost 宛ての要求に、ほかの名前の出どころは通さない")
        url = serving({"allow_hosts": [far], "user_header": "X-Example-User", "users": ["someone@example.com"]})
        ok, ng = {"X_Example_User": "someone@example.com"}, {"X_Example_User": "another@example.com"}
        self.assertEqual((get(url, Host=far, **ok), get(url, Host=far), get(url, Host=far, **ng)), (200, 403, 403))
        self.assertEqual((post(url, Host=far, Origin=f"https://{far}", **ok), post(url, Host=far, **ng)), (200, 403))
        self.assertEqual((get(url), post(url), get(url, **ng)), (200, 200, 403), "中継が名前を書き換えても、合わない人は通さない")
        self.assertEqual(self.hit(url, "GET", "/d/desk/deck.html", Host=far)[0], 403)
        for bad in ({"allow_hosts": "x"}, {"users": ["a"]}, {"user_header": "X-Example-User"}, {"allowhosts": []}, ["x"]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                Access(bad)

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


class IconTests(StudioCase):
    def test_icons(self) -> None:
        """タブ・ブックマーク・ホーム画面の印は、画面のどの頁からも指してあり、許した名前にだけ返す。"""
        make(self.work)
        url = self.serve(self.desk([]))
        for page in ("/", "/slides", "/slides/desk"):
            html = self.hit(url, "GET", page)[2].decode("utf-8")
            links = re.findall(r'<link rel="(?:icon|apple-touch-icon)" href="([^"]+)"', html)
            self.assertEqual(links, ["/favicon.ico", "/icon.svg", "/apple-touch-icon.png"], page)
        for path, kind, head in (("/favicon.ico", "image/png", b"\x89PNG"), ("/icon.svg", "image/svg+xml", b"<svg "), ("/apple-touch-icon.png", "image/png", b"\x89PNG")):
            status, headers, body = self.hit(url, "GET", path)
            self.assertEqual((status, headers["Content-Type"], body[:len(head)]), (200, kind, head), path)
            self.assertEqual(self.hit(url, "GET", path, Host="other.example.com")[0], 403, path)


class AloneTests(unittest.TestCase):
    def test_no_old_server(self) -> None:
        """画面は、DB も、外した前のエンジンも読まない。"""
        code = "import sys; import quick_slide.studio.main, quick_slide.studio.server; print('\\n'.join(m for m in sys.modules if m.startswith('quick_slide.')))"
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", check=True,
                             env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}).stdout.split()      # run.sh を通さずに流しても、この写しを読む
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

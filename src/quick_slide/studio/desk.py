"""いまの状態と、頼みごとを 1 つずつ片付ける係。画面はここの `state` をそのまま映す。"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from . import make as M
from . import say as S
from . import shelf
from .engine import Engine, EngineFailed, building, deckio, edit, memos, newest, oscompat, out_of, painter, places, report, sources, stamp, tastes
from .writer import Writer, WriterFailed

WAITING = 5                       # 順番待ちの上限
POLL, SETTLE = 0.6, 1.5
MODE_NAMES = {"html": "図解", "image": "1 枚の絵", "motion": "動き"}
HANDS = {painter.CODEX: "Codex", painter.HAND: "手で置く（注文だけを書く）"}


class Busy(Exception):
    pass


class Desk:
    def __init__(self, work: Path, writer: str = "auto", hand: str = "", *, pin: str = "", auto: bool = True) -> None:
        """pin は、この資料だけを受け持つ（URL で資料を分ける）。auto は、資料が 1 冊だけなら開いておく。"""
        self.work, self.pin = work.resolve(), pin
        self.halt = threading.Event()                      # サーバを終える
        self.stop = threading.Event()                      # いまの仕事を止める
        self.hand = hand or painter.chosen(places.load_config("slide"))
        self.engine = Engine(self.tell, self.stop, self.hand)
        self.writer = Writer(writer, self.stop)
        self.cond = threading.Condition()
        self.v, self.line, self.busy, self.told = 1, "", "", []
        self.root: Path | None = None
        self.page = ""
        self.memo_seen = 0
        self.todo = 0                                      # 受けて、まだ終わっていない頼みごとの数
        self.taken = self.done = 0                         # 順番待ちに入れた数と、終えた数。画面が、自分の頼みがもう映ったかを知る
        self.stops = (0, 1)
        self.jobs: queue.Queue = queue.Queue(WAITING)
        self.seen: tuple = ()
        self._cache: tuple = ()
        found = self.decks()
        if pin:
            self._open(self.find(pin))
        elif auto and len(found) == 1:
            self._open(found[0])
        self.threads = [threading.Thread(target=t, daemon=True) for t in (self._work, self._watch)]
        for t in self.threads:
            t.start()

    # --- 状態 ---

    def bump(self) -> None:
        with self.cond:
            self.v += 1
            self.cond.notify_all()

    def tell(self, line: str) -> None:
        """進みの 1 行。端末にも同じ文を出す。"""
        self.line = line
        print(line, flush=True)
        self.bump()

    def answer(self, asked: str, line: str, ok: bool = True) -> None:
        self.told = [*self.told[-7:], {"asked": asked, "said": line, "ok": ok}]
        self.tell(line)

    def sibling(self, key: str) -> "Desk":
        """同じ作業フォルダの 1 冊を受け持つ、もう 1 つの机。2 つのタブで別々の資料を開ける。"""
        d = Desk(self.work, self.writer.choice, self.hand, pin=key)
        d.writer.__dict__.update({k: v for k, v in self.writer.__dict__.items() if k != "stop"})
        return d

    def decks(self) -> list[Path]:
        """作業フォルダの中の資料（3 段まで）。"""
        out = []
        for base, dirs, files in os.walk(self.work):
            here = Path(base)
            depth = len(here.relative_to(self.work).parts)
            if "deck.json" in files:
                out.append(here)
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("node_modules", "out")) if depth < 3 else []
        return sorted(out, key=lambda p: -(p / "deck.json").stat().st_mtime)

    def key(self, root: Path) -> str:
        """画面と URL での名前（作業フォルダから見た場所）。作業フォルダそのものが資料なら「_」。"""
        return root.relative_to(self.work).as_posix() if root != self.work else "_"

    def find(self, key: str) -> Path:
        root = next((d for d in self.decks() if self.key(d) == key), None)
        if root is None:
            raise deckio.DeckError(f"資料「{key}」が無い")
        return root

    def wait(self, since: int, timeout: float) -> dict:
        with self.cond:
            self.cond.wait_for(lambda: self.v != since or self.halt.is_set(), timeout)
        return self.state()

    def state(self) -> dict:
        v, done = self.v, self.done                   # done は、中身を読む前に控える
        rows = [] if self.pin else sorted((self._card(d) for d in self.decks()), key=lambda r: -r["updated"])      # 一覧は、トップの画面の分
        return {"v": v, "done": done, "work": self.work.name, "say": self.line, "busy": self.busy, "waiting": self.jobs.qsize(), "told": self.told, "decks": rows,
                "deck": self._deck(), "writer": self.writer.name(), "painter": HANDS.get(self.hand, Path(self.hand).name),
                "tastes": [{"name": n, "title": _taste_title(n)} for n in M.TASTES], "modes": [{"name": k, "title": t} for k, t in MODE_NAMES.items()]}

    def _card(self, root: Path) -> dict:
        """一覧に出す 1 冊。表紙は書き出し済みの 1 枚目を使い、無ければ出さない（一覧のために描かない）。"""
        try:
            raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
            title, shown = raw.get("title"), [p for p in raw.get("pages", []) if not p.get("hidden")]
            pages, kind = len(shown), _kind(raw.get("mode"), shown)
        except (OSError, ValueError, AttributeError, TypeError):
            title, pages, kind = None, 0, ""
        shot = out_of(root) / "slides" / "slide-01.png"
        image = _picture(shot, f"/d/{quote(self.key(root))}/slides/slide-01.png")
        return {"drawing": not image and self._drawing(root), "key": self.key(root), "title": str(title or root.name), "open": root == self.root, "pages": pages, "kind": kind,
                "updated": newest(sources(root)) // 1_000_000_000, "pinned": shelf.marked(root, "pin"), "archived": shelf.marked(root, "archive"), "alone": root == self.work, "image": image}

    def _drawing(self, root: Path) -> bool:
        """絵の無い所が、待てば出るか。描いている最中か、この画面がこれから描く。描けなかった物・描く人のいない物は False。"""
        if building(root):
            return True
        return root == self.root and (self.todo > 0 or (sources(root) != self.seen and not self.engine.fresh(root)))

    def _deck(self) -> dict | None:
        root = self.root
        if root is None:
            return None
        base = {"key": self.key(root), "title": root.name, "pages": [], "stamp": str(stamp(root)), "page": self.page, "stop": self.stops[0], "stops": self.stops[1]}
        try:
            deck = deckio.load(root)
        except deckio.DeckError as e:
            return {**base, "wrong": str(e)}
        rep = report(root)
        found = {p["id"]: p for p in rep["pages"]}
        url = "/d/" + quote(self.key(root)) + "/"
        built = {s["id"]: i for i, s in enumerate(rep["scenes"], 1)}      # いまの出力での番号。並べ替えてから描き直すまでは、資料の番号と違う
        fresh = self.engine.fresh(root)                       # 直したあと、まだ描いていない間の検査は、前の形のもの
        pages = []
        for row in edit.listing(deck):
            f = found.get(row["id"], {}).get("findings", [])
            out = built.get(row["id"], 0)
            looked = bool(out) and fresh
            shot = out_of(root) / "slides" / f"slide-{out:02d}.png"
            steps = sorted((out_of(root) / "slides" / "steps").glob(f"slide-{out:02d}-*.png"), key=lambda p: int(p.stem.rsplit("-", 1)[1])) if out else []
            values = [0, *found.get(row["id"], {}).get("steps", [])]        # 段の値。検査の stop は値で、画面は何番目の画像かで持つ
            pages.append({**row, "talk": [t for t in row["talk"] if t], "mode_name": MODE_NAMES[row["mode"]], "checked": looked, "errors": sum(x["level"] == "error" for x in f),
                          "findings": [{"level": x["level"], "text": S.sentence(row["no"], x), "rect": x.get("rect"), "at": values.index(x["stop"]) if x.get("stop") in values else len(values) - 1} for x in f if x["level"] in ("error", "warn")],
                          "steps": [u for s in steps if (u := _picture(s, f"{url}slides/steps/{s.name}"))] if len(steps) > 1 else [],
                          "out": out or row["no"], "image": _picture(shot, f"{url}slides/{shot.name}") if out else ""})
        if self.page not in {p["id"] for p in pages}:
            self.page = pages[0]["id"]
        ideas = self._ideas()
        seen = {p["id"]: p for p in pages}
        self._memo_moved(root)                               # 画面に出した分を覚える（見張りが見る前に消えても、気づける）
        noted = memos.live(deck)
        order = [{"id": p.id, "title": p.title, "hidden": not p.no, "memos": [{"id": m["id"], "text": m["text"]} for m in noted if m["page"] == p.id], "image": seen[p.id]["image"] if p.no else _picture(places.work(root) / "hidden" / f"{p.id}.png", f"{url}hidden/{p.id}.png")}
                 for p in sorted([*deck.pages, *deck.hidden], key=lambda p: p.at)]      # 一覧の並び（隠したページも）
        return {**base, "drawing": self._drawing(root), "title": deck.title, "page": self.page, "pages": pages, "order": order, "taste": str(deck.raw.get("taste") or deckio.DEFAULT_TASTE), "brand": deck.raw.get("brand") if isinstance(deck.raw.get("brand"), str) else "",
                "errors": rep["errors"], "warnings": rep["warnings"], "url": f"{url}deck.html" if stamp(root) else "", "history": edit.history(root),
                "empty": [p["no"] for p in rep["pages"] for f in p["findings"] if f["rule"] == "empty-slot"],
                "files": [{"name": n, "url": url + n} for n in ("deck.html", "deck.pdf", "deck.pptx", "deck.mp4") if (out_of(root) / n).is_file()],
                "video": any(p["mode"] == "motion" for p in pages),          # 動画は、動きのページがある資料だけ
                "ideas": {"asked": ideas["asked"], "chosen": ideas["chosen"], "options": [{"no": i, "title": o["title"]} for i, o in enumerate(ideas["options"], 1)]} if ideas else None}

    # --- メモ ---

    def _memo_moved(self, root: Path) -> None:
        """メモのファイルが、前に見たときと違えば知らせる。"""
        now = memos.stamp(root)
        if now != self.memo_seen:
            self.memo_seen = now
            self.bump()

    def memo(self, a: dict) -> None:
        """ページのメモを付ける・消す。資料は描き直さないので、順番待ちに入れない（作業中でも付けられる）。"""
        if self.root is None:
            raise deckio.DeckError("資料を開いていない")
        if "done" in a:
            memos.done(self.root, [str(a["done"])])
        else:
            memos.add(self.root, str(a["page"]), str(a["text"]))
        self.bump()

    # --- 案 ---

    def _ideas(self) -> dict | None:
        try:
            got = json.loads((places.work(self.root) / "proposals.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return got if got.get("at") == edit.last_id(self.root) else None          # そのあとに別の直しが入ったら、古い案は出さない

    def _keep_ideas(self, asked: str, options: list[dict], chosen: int | None, seen: dict | None = None) -> None:
        f = places.work(self.root) / "proposals.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"asked": asked, "options": options, "chosen": chosen, "seen": seen, "at": edit.last_id(self.root)}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # --- 頼みごと ---

    def ask(self, name: str, **more) -> None:
        """順番待ちに入れる。止める・ページを開く・資料を開くは、待たせない。"""
        if name == "stop":
            self.stop.set()
            return
        with self.cond:
            self.todo += 1
            root = self.root
        if name == "say" and root:                                # 「このページ」「3 ページ目」は、頼んだときに見えていた並びで読む
            with contextlib.suppress(deckio.DeckError):
                more["view"] = (deckio.load(root), self.page)
        try:
            with self.cond:
                self.jobs.put_nowait((name, more, root))
                self.taken += 1
                n = self.taken
        except queue.Full:
            with self.cond:
                self.todo -= 1
            raise Busy(f"順番待ちがいっぱい（{WAITING} つ）。前の頼みごとが終わるのを待つ") from None
        self.bump()
        return n

    def open(self, key: str) -> None:
        if self.pin:
            raise deckio.DeckError("この画面は 1 冊を受け持っている。ほかの資料は、資料の一覧から開く")
        root = self.find(key)
        with self.cond:
            if self.todo:                                     # 待っている頼みごとは、いま開いている資料へのもの
                raise Busy(f"いまは「{self.busy or '頼みごと'}」の途中なので、終わってから開く")
            self._open(root)
        self.bump()

    def _open(self, root: Path) -> None:
        self.root, self.page, self.seen, self.stops = root, "", (), (0, 1)

    def look(self, page: str, stop: int = 0, stops: int = 1, viewed: bool = False) -> None:
        if self.root is None:
            raise deckio.DeckError("資料を開いていない")
        seen = deckio.pick_any(deckio.load(self.root), page)
        if viewed:                                            # 人がページを切り替えた（開いた）ときだけ。動きの位置では書かない
            _viewed(self.root, seen.id)
        if not seen.no:                                       # 非表示スライドは出力に無いので、「いまのページ」は動かさない
            return
        to = (seen.id, (stop, stops))
        if to != (self.page, self.stops):
            self.page, self.stops = to
            self.bump()

    def _work(self) -> None:
        while not self.halt.is_set():
            try:
                name, more, root = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            asked = more.get("text") or more.pop("label", "") or name
            self.stop.clear()
            self.busy = asked[:80]
            try:
                if root != self.root:                         # 待っている間に、別の資料が開いた
                    raise deckio.DeckError(f"頼まれたときに開いていた資料（{self.key(root) if root else '無し'}）と、いまの資料が違うので、当てなかった。資料を開き直して、もう一度頼む")
                said = getattr(self, "do_" + name)(**more)
                self.answer(asked, said or "できた")
            except (deckio.DeckError, WriterFailed, EngineFailed) as e:
                self.answer(asked, str(e), ok=False)
            except Exception as e:  # noqa: BLE001 - 1 つの失敗で係を止めない
                self.answer(asked, f"思わぬ失敗: {type(e).__name__}: {str(e)[:160]}", ok=False)
            finally:
                self.busy = ""
                with self.cond:
                    self.todo -= 1
                    self.done += 1
                self.bump()

    def _need(self) -> Path:
        if self.root is None:
            raise deckio.DeckError("資料を開いていない。資料の一覧から開く")
        return self.root

    def do_say(self, text: str, view: tuple | None = None) -> str:
        deck = deckio.load(self.root) if self.root else None
        then, page = view or (deck, self.page)
        how = S.read(text, then if deck else None, page or None)        # ページは id で返る
        kind = how["kind"]
        if kind == "stop":
            return "止めるものが無い"
        if kind == "new":
            raise deckio.DeckError("新しい資料は、この画面では作らない。会話で「資料を作って」と頼む")
        if kind == "go":
            self.look(how["page"])
            return f"{deckio.pick(deck, how['page']).no} ページ目を開いた"
        if kind == "export":
            return self.do_export(how["format"])
        if kind == "fill":
            return self.do_fill()
        if kind == "undo":
            return self.do_undo(how.get("force", False))
        if kind == "pick":
            return self.do_pick(how["no"])
        return self._write(deck, how, text)

    def do_op(self, op: dict) -> str:
        root = self._need()
        with edit.alone(root):
            got, mine = edit.apply_all(root, [op]), edit.last_id(root)
        # 並べ替えは、見ているページを動かさない
        return self._after(got, {p for g in got for p in g["pages"]}, mine, jump=op.get("do") != "move")

    def do_undo(self, force: bool = False) -> str:
        root = self._need()
        with edit.alone(root):
            ideas = self._ideas()
            said = edit.undo(root, force)
            if ideas and ideas["chosen"]:                     # 案を当てた直しを戻したら、案はまだ選べる
                self._keep_ideas(ideas["asked"], ideas["options"], None, ideas.get("seen"))
        self.engine.build(root)
        self.seen = self.engine.drew[2]
        return f"戻した（{said}）"

    def do_pick(self, no: int) -> str:
        root = self._need()
        with edit.alone(root):                                # 案がまだ生きているかを見てから当て終えるまで、ほかの直しを入れない
            ideas = self._ideas()
            if not ideas:
                raise deckio.DeckError("選べる案が無い（案を出したあとに、別の直しが入った）。もう一度頼む")
            if not 1 <= no <= len(ideas["options"]):
                raise deckio.DeckError(f"案は {len(ideas['options'])} 番まで")
            if ideas["chosen"] == no:
                return f"{no} 番は、いま入っている案"
            if ideas["chosen"]:
                edit.undo(root)
                self._keep_ideas(ideas["asked"], ideas["options"], None, ideas.get("seen"))
            got = edit.apply_all(root, ideas["options"][no - 1]["ops"], seen=ideas.get("seen"))
            mine = edit.last_id(root)
            self._keep_ideas(ideas["asked"], ideas["options"], no, ideas.get("seen"))
        return f"{no} 番の案にした。" + self._after(got, {p for g in got for p in g["pages"]}, mine)

    def do_fill(self, pages: list[str] | None = None) -> str:
        root = self._need()
        rc, said = self.engine.run("fill", str(root), "--here", "--progress", *(x for p in pages or [] for x in ("--page", p)))
        rep = self.engine.build(root)
        self.seen = self.engine.drew[2]
        left = sum(any(f["rule"] == "empty-slot" for f in p["findings"]) for p in rep["pages"])
        if self.hand == painter.HAND and left:
            return f"絵の注文を {self.key(root)}/.slide/orders に書いた。描いた絵を、注文に書いた場所へ置くと画面に入る"
        if rc:
            why = next((t.split(":", 1)[-1].strip() for t in said.splitlines() if t.startswith(("NG:", "警告:"))), "")
            return f"描けていない絵が {left} ページにある" + (f"（{why[:160]}）" if why else "") if left else "絵を描いた"
        return "絵を描いた" if not left else f"描けていない絵が {left} ページにある"

    def do_export(self, format: str) -> str:  # noqa: A002 - 画面からの名前のまま
        root = self._need()
        fmts = {"pdf": "pdf", "png": "png,thumbs", "pptx": "pptx", "mp4": "mp4"}.get(format)
        if fmts is None:
            raise deckio.DeckError("書き出せるのは pdf・png・pptx・mp4")
        rep = self.engine.build(root, "--format", ",".join(dict.fromkeys(["png", "thumbs", *fmts.split(",")])))
        self.seen = self.engine.drew[2]
        name = {"pdf": "deck.pdf", "png": "slides/", "pptx": "deck.pptx", "mp4": "deck.mp4"}[format]
        if format != "png" and not (out_of(root) / name).is_file():
            raise EngineFailed(f"{name} を作れなかった")
        return f"書き出した: {self.key(root)}/out/{name}。{self._checked(rep)}"

    def do_refresh(self) -> str:
        """外で変わった資料を描き直す。"""
        root = self._need()
        rep = self.engine.build(root)
        self.seen = self.engine.drew[2]
        return f"変わった所を描き直した。{self._checked(rep)}"

    def _write(self, deck, how: dict, text: str) -> str:
        root, single, skipped = deck.root, len(how["pages"]) == 1, []
        seen = {p.id: edit.mark(p.html) for p in deck.pages}       # 考えている間に書き換わったページには当てない
        nos = "・".join(str(deckio.pick(deck, x).no) for x in how["pages"]) if len(how["pages"]) < len(deck.pages) or single else "全部の"
        self.tell(f"{nos} ページ目の直し方を考えている" if nos != "全部の" else "全部のページの直し方を考えている")
        if single or how["order"]:
            ideas = S.options(self.writer.ask, deck, how, text)
        else:                                                # 何ページにもわたる直しは、1 ページずつ並べて考える
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(M.PARALLEL) as ex:
                first = _one(self.writer.ask, deck, {**how, "pages": how["pages"][:1]}, text)      # 資料の設定（テイストなど）で足りる頼みなら、ページごとには考えない
                one = bool(first[0]) and all(o["do"] == "set" for o in first[0][0]["ops"])
                each = [first] + ([] if one else list(ex.map(lambda x: _one(self.writer.ask, deck, {**how, "pages": [x]}, text), how["pages"][1:])))
            ops = [o for got, _ in each if got for o in got[0]["ops"]]
            if not ops:
                raise deckio.DeckError(each[0][1] or "直す所が見つからなかった")
            skipped = [str(deckio.pick(deck, x).no) for x, (got, _) in zip(how["pages"], each) if not got]
            ideas = [{"title": text[:40], "ops": ops}]
        if ideas[0]["ops"][0]["do"] == "redraw":
            return self._redraw(deck, ideas[0]["ops"][0])
        if how["ask_only"]:
            self._keep_ideas(text, ideas, None, seen)
            return "案を出した。" + " ".join(f"{i} 番、{o['title']}。" for i, o in enumerate(ideas, 1)) + "番号で選ぶ"
        before = report(root)
        with edit.alone(root):
            got, mine = edit.apply_all(root, ideas[0]["ops"], seen=seen), edit.last_id(root)
            if len(ideas) > 1:
                self._keep_ideas(text, ideas, 1, seen)
        hit = {p for g in got for p in g["pages"]}
        said = self._after(got, hit, mine, before, _layer(ideas[0]["ops"]) or ("whole" if how["whole"] else "look"))
        if skipped:
            said += f"。{'・'.join(skipped)} ページ目は、直す所が無いか、直せなかった"
        if len(ideas) > 1:
            said += "。ほかの案: " + " ".join(f"{i} 番、{o['title']}。" for i, o in enumerate(ideas[1:], 2))
        return said

    def _redraw(self, deck, how: dict) -> str:
        page = deckio.pick(deck, how["page"])
        rc, said = self.engine.run("revise", str(deck.root), "--here", "--progress", "--page", page.id, "--note", how["note"])
        if self.hand == painter.HAND and "描く注文" in said:
            return f"{page.no} ページ目の絵の注文を {self.key(deck.root)}/.slide/orders に書いた。描いた絵を置くと画面に入る"
        if rc:
            raise EngineFailed(next((t.split(":", 1)[-1].strip() for t in said.splitlines() if t.startswith(("NG:", "警告:"))), "絵を直せなかった"))
        self.engine.build(deck.root)
        self.seen = self.engine.drew[2]
        return f"{page.no} ページ目の絵を直した"

    def _after(self, got: list[dict], hit: set[str], mine: str, before: dict | None = None, layer: str = "whole", jump: bool = True) -> str:
        """当てた直しを描いて、結果を 1 文にする。絵にしたページは、絵も描く。直しで新しく誤りが出たら、1 度だけ書き手に戻す。"""
        root = self.root
        deck = deckio.load(root)
        shown = [p.id for p in deck.pages]
        if self.page and self.page not in shown:          # 見ていたページが隠れたら、隣を見せる（ボタンでも、言葉でも、案でも）
            every = [p.id for p in sorted([*deck.pages, *deck.hidden], key=lambda p: p.at)]
            if self.page in every:
                at = every.index(self.page)
                self.look(next(x for x in [*every[at + 1:], *reversed(every[:at])] if x in shown))
        elif jump and len(hit) == 1 and hit <= set(shown):
            self.look(next(iter(hit)))
        said = "。".join(g["say"] for g in got) if len(got) <= 3 else f"{len(hit)} ページを直した"
        try:
            rep = self.engine.build(root)
        except EngineFailed as e:                             # 直しは入っている。描く所だけが終わっていない
            self.seen = sources(root)                         # 止めたのに、すぐ自分で描き直し始めない
            raise EngineFailed(f"{said}。ただし、描き直しは終わっていない（{e}）。直しは入っているので、やめるなら「元に戻して」と頼む") from None
        failed = ""
        if before is not None:
            was = {p["id"]: p for p in before["pages"]}
            worse = {p["id"] for p in rep["pages"] if p["id"] in hit and len(M.errors(p)) > len(M.errors(was.get(p["id"], {"findings": []})))}
            if worse:
                try:                                          # 誤りを直した分も、同じ控えにまとめる（undo 1 回で一緒に戻る）
                    rep, _ = M.repair(root, self.writer.ask, self.engine.build, self.tell, rep, worse, layer, mine)
                except (WriterFailed, EngineFailed) as e:     # 頼まれた直しは入っている。後始末だけができなかった
                    failed = f"。誤りの直しは{'考えられ' if isinstance(e, WriterFailed) else '終わら'}なかった（{e}）"
        self.seen = self.engine.drew[2]
        pics = [p.id for p in deck.pages if p.id in hit and p.mode == "image"] if any("mode" in g["layers"] or "picture" in g["layers"] for g in got) else []
        if pics:
            return f"{said}。{self.do_fill(pics)}"
        return f"{said}。{self._checked(rep, hit)}{failed}"

    def _checked(self, rep: dict, hit: set[str] | None = None) -> str:
        bad = [S.sentence(p["no"], f) for p in rep["pages"] if hit is None or p["id"] in hit for f in p["findings"] if f["level"] == "error"]
        bad += [f["detail"] for f in rep.get("doc", []) if f["level"] == "error"] if hit is None else []
        lost = f"。作れなかった出力がある: {'・'.join(rep['failed'])}" if rep.get("failed") else ""
        return ("検査の誤りは無い" if not bad else f"検査の誤りが {len(bad)} 件ある。{bad[0]}") + lost

    # --- 見張り ---

    def _watch(self) -> None:
        """開いている資料が外で変わったら、描き直しを頼む。ほかの人（会話のエージェント）が自分で描いていれば、画面だけを新しくする。"""
        shown, names = 0, ()
        while not self.halt.wait(POLL):
            try:
                root = self.root
                now = tuple((self.key(d), (d / "deck.json").stat().st_mtime_ns, stamp(d),        # 表紙が描けた・描き始めた、も一覧に映す
                             not (out_of(d) / "slides" / "slide-01.png").is_file() and building(d)) for d in self.decks())
                if now != names:
                    names = now
                    self.bump()
                if root is not None:
                    self._memo_moved(root)                        # 会話の側が消した・付けた
                if root is None or self.busy or not self.jobs.empty():
                    continue
                if not (root / "deck.json").is_file():
                    self.root = None
                    self.bump()
                    continue
                if stamp(root) != shown:
                    shown = stamp(root)
                    self.bump()
                rows = sources(root)
                if rows == self.seen:
                    continue
                if time.time_ns() - newest(rows) < SETTLE * 1e9 and self.seen:       # 書いている途中かもしれない
                    continue
                if sources(root) != rows:
                    continue
                self.seen = rows
                if not self.engine.fresh(root) and not self.busy:
                    self.ask("refresh", label="資料のファイルが変わった")
            except (OSError, Busy, ValueError):
                continue

    def close(self) -> None:
        self.halt.set()
        self.stop.set()
        self.bump()


def _viewed(root: Path, page: str) -> None:
    """人が画面で見ているページを、会話が読めるように残す（.slide/view.json。描き直し・更新日・直しの履歴には数えない）。"""
    f = places.work(root) / "view.json"
    tmp = f.with_name(f"view.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        f.parent.mkdir(exist_ok=True)
        tmp.write_text(json.dumps({"page": page, "at": datetime.now().astimezone().isoformat(timespec="seconds")}) + "\n", encoding="utf-8", newline="\n")
        oscompat.replace(tmp, f)
    except OSError:                                           # 書けなくても、画面は使える（Windows は、読まれている最中だと置き換えられない）
        with contextlib.suppress(OSError):
            tmp.unlink()


def _kind(deck: object, pages: list) -> str:
    """カードの札にする描き方。出すページが全部同じならそれ、混ざっていれば資料の既定。分からなければ空。"""
    deck = "html" if deck is None else deck                       # deck.json は、図解なら mode を省く
    modes = {p.get("mode", deck) for p in pages}
    kind = modes.pop() if len(modes) == 1 else deck
    return kind if pages and kind in MODE_NAMES else ""


def _picture(f: Path, url: str) -> str:
    try:
        return f"{url}?v={f.stat().st_mtime_ns}" if f.is_file() else ""
    except OSError:                                      # 描き直しが、いま消した
        return ""


def _layer(ops: list[dict]) -> str:
    """直しが 1 つの層だけなら、その名前（誤りの後始末も、その中だけでする）。足したページは、どこを直してもよい。"""
    if ops[0]["do"] == "add":
        return "whole"
    got = {"look" if o.get("look") else o.get("layer") or "text" for o in ops if o["do"] in ("words", "page")}
    return next(iter(got)) if len(got) == 1 and got <= set(edit.L.ALLOW) else ""


def _one(ask, deck, how: dict, text: str) -> tuple[list[dict] | None, str]:
    try:
        return S.options(ask, deck, how, text), ""
    except deckio.DeckError as e:                             # 直す所の無いページは飛ばす
        return None, str(e)
    except WriterFailed as e:
        if e.stops:
            raise
        return None, str(e)


def _taste_title(name: str) -> str:
    f = tastes.ROOT / name / "taste.md"
    return f.read_text(encoding="utf-8").splitlines()[0].split("—")[-1].strip() if f.is_file() else name

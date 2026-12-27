#!/usr/bin/env python3
"""スライドのスキル（html-slide・image-slide・motion-slide）の入口の本体（ADR 0040）。資料（deck.json と pages/*.html）→ 検査 → deck.html・PDF・ページの画像・サムネイル・PPTX。

    new      資料のフォルダの雛形を作る
    check    検査だけ（全ページ・inspect.json と inspect.md）
    build    検査 → 出力。誤りがあっても全部出し、rc=2 を返す（見ながら直せるように）
    review   全ページを縦に並べ、メモと検査の結果を添えた review.html
    images   絵の枠の一覧（背景・部品・1 枚絵、描いてあるか）
    fill     まだ無い絵を Codex で描く（build も先にこれをする）
    revise   絵を 1 枚だけ直す（部品だけを直しても、背景はそのまま）
    layers   ページごとの、名前と番号で呼べるもの（テキスト・図形・画像・背景・動き）
    edit     1 か所だけ直す（テキストの言い換え・1 つの層の差し替え・テイスト・描き方・並び）。前の形を控える
    undo     いちばん新しい直しを 1 つ戻す（edit・revise）

終了コード: 0=成功 / 1=実行時エラー（作れなかった出力・描けなかった絵がある）/ 2=資料の誤り（検査の誤りを含む）/ 4=依存不足・Codex の認証
同時に起きたら 4 → 2 → 1 の順に強いものを返す。
"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import html
import json
import os
import re
import shutil
import signal
import sys
import tempfile
import time
from pathlib import Path

from . import brands as BR  # noqa: E402
from . import checks as C  # noqa: E402
from . import deckio as D  # noqa: E402
from . import edit as E  # noqa: E402
from . import imagegen as I  # noqa: E402
from . import layers as L  # noqa: E402
from . import outputs as OUT  # noqa: E402
from . import partial as PA  # noqa: E402
from . import places as PL  # noqa: E402
from . import pptx_pages as PP  # noqa: E402
from . import progress as PR  # noqa: E402
from . import modes as M  # noqa: E402
from . import oscompat as OS  # noqa: E402
from . import render as R  # noqa: E402
from . import review as V  # noqa: E402
from . import tastes as T  # noqa: E402

SKILL = "slide"
HOME_MODE = "html"          # `new` の雛形の描き方（run が、呼んだスキルに合わせる）
MADE = ("deck.html", "deck.pdf", "deck.pptx", "deck.mp4", "deck-info.json", "inspect.json", "inspect.md", "thumbs.png", "review.html")


def err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def rc_of(*codes: int) -> int:
    return next((c for c in (4, 2, 1) if c in codes), 0)


def out_dir(a, deck: D.Deck) -> Path:
    out = Path(a.out).expanduser().resolve() if a.out else PL.default_out(SKILL, PL.load_config(SKILL), deck.root)
    if out == deck.root or deck.root.is_relative_to(out):
        raise D.DeckError("--out は、資料のフォルダそのものや、その親にはできない（資料の中なら out/ のような別のフォルダにする）")
    for p in ("pages", "assets"):
        if out.is_relative_to(deck.root / p):
            raise D.DeckError(f"--out を資料の {p}/ の中にはできない")
    mine = next((p for p in deck.pages if p.file and p.file.is_relative_to(out)), None)
    if mine:
        raise D.DeckError(f"--out の中に {mine.no}枚目のページのファイルがある（{mine.file.relative_to(deck.root).as_posix()}）。出力で消えるので、別のフォルダにする")
    return out


def brand_of(a):
    """--brand（色か、今いるフォルダからの YAML）。deck.json の brand に勝つ。"""
    return BR.load(getattr(a, "brand", None), Path.cwd())


def load(a) -> tuple[D.Deck, T.Taste]:
    deck = D.load(a.deck)
    return deck, T.load(getattr(a, "taste", None) or deck.raw.get("taste"), deck.root, brand_of(a) or deck.raw.get("brand"))


def cmd_check(a) -> int:
    deck, taste = load(a)
    out = out_dir(a, deck)
    job, notes = R.job_of(deck, taste, gen=I.gen_map(I.find(deck, taste)))
    rep = C.collect(deck, R.run(job), notes, taste.notes)
    C.write(rep, out)
    C.say(rep, sys.stderr)
    if a.json:                  # stdout は結果の JSON だけ
        print(json.dumps(rep, ensure_ascii=False))
        return 2 if rep["errors"] else 0
    print(f"check: 誤り {rep['errors']} 件・警告 {rep['warnings']} 件（{len(deck.pages)} ページ・テイスト {taste.name}）")
    print(out / "inspect.md")
    return 2 if rep["errors"] else 0


def current(out: Path, of: str, newest: int, fmts) -> dict:
    """今回は頼まれていない PDF・PPTX・動画のうち、消さずに残す物と、その控え（無ければ None）。

    消すのは、中身より古いと分かる物だけ。控え（何から作ったかの印と、そのときのファイルの大きさ・日時）が合えば、印で比べる。
    控えが無いか、控えた後で作り直されていたら（`motion_slide.py video` など）、資料の元のファイルより古いときだけ古いと分かる。
    """
    try:
        made = json.loads((out / "deck-info.json").read_text(encoding="utf-8"))["of"]
    except (OSError, ValueError, KeyError, TypeError):
        made = {}
    keep = {}
    for n in ("deck.pdf", "deck.pptx", "deck.mp4"):
        f = out / n
        if n.split(".")[1] in fmts or not f.is_file():
            continue
        st = f.stat()
        rec = made.get(n) if isinstance(made, dict) else None
        if isinstance(rec, dict) and rec.get("mark") == [st.st_size, st.st_mtime_ns]:
            if rec.get("of") == of:
                keep[n] = rec
        elif st.st_mtime_ns >= newest:
            keep[n] = None
    return keep


def clean(out: Path, keep=()) -> None:
    """前の回の出力を消す（作れなかったものが、前の回のまま残って成功に見えないように）。keep は残す名前。"""
    for n in MADE:
        if n not in keep:
            OS.unlink(out / n)
    for p in out.glob("thumbs-[0-9][0-9].png"):
        p.unlink()
    OUT.prune_pages(out / "slides", 0)
    if (out / "slides" / "steps").is_dir():
        for p in (out / "slides" / "steps").glob("slide-[0-9]*-[0-9]*.png"):
            p.unlink()


def cmd_build(a) -> int:
    part = bool(a.page or a.changed)
    try:
        fmts = OUT.formats_of(a.format or ("png,thumbs" if part else None), ("mp4",))
    except ValueError as e:
        err(f"NG: {e}")
        return 2
    deck, taste = load(a)
    out = out_dir(a, deck)
    if "mp4" in fmts and not M.moves(deck):
        err("NG: 動画にできるのは、順に出るページ（mode: motion）がある資料だけ（deck.json に player を書けば、止まったページだけの資料でもできる）")
        return 2
    lack = " ".join(x for x in (R.lacking(), "動画には ffmpeg が要る。" if "mp4" in fmts and not shutil.which("ffmpeg") else "") if x)
    if lack:
        err(f"NG: {lack}")
        return 4
    wanted = [D.pick(deck, x).no - 1 for x in a.page or []]
    PR.say("絵の枠を見ている")
    slots = I.find(deck, taste)
    fill_rc = 0
    if not a.no_fill:
        mine = slots
        if a.page and not a.changed:        # 頼まれたページと、一緒に描き直すページの分だけ（全部を描き直すなら全部）
            only, _, _ = PA.plan(out, PA.stamps(deck, taste, R.job_of(deck, taste, gen=I.gen_map(slots))[0], out), wanted)
            mine = slots if only is None else [s for s in slots if s["page"] in {deck.pages[i].id for i in only}]
        fill_rc, _ = I.fill(deck, mine, a.parallel, a.retries)
        if fill_rc == 4:               # 前の出力には触らない
            return 4
        for s in slots:                # 同じ注文の絵は、ほかのページの分も一緒に描けている
            s["exists"] = s["exists"] or bool(s["path"] and Path(s["path"]).is_file())
    def again():
        d, t = load(a)
        return d, t, I.find(d, t), [D.pick(d, x).no - 1 for x in a.page or []] if part else None
    return make(deck, taste, out, fmts, slots, fill_rc, again=again)


@contextlib.contextmanager
def alone(out: Path):
    """同じ出力先へ 2 つが同時に書かない（会話のエージェントと画面が、同じ資料を同時に描くことがある）。"""
    out.mkdir(parents=True, exist_ok=True)
    fd = os.open(out / ".build.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    try:
        if not OS.lock_nowait(fd):
            PR.say("ほかの書き出しが終わるのを待っている")
            until = time.monotonic() + R.TIMEOUT
            while not OS.lock_nowait(fd):
                if time.monotonic() > until:
                    raise R.RenderError(f"ほかの書き出しが終わらない（{out}）")
                time.sleep(0.2)
        yield
    finally:
        os.close(fd)


def keep_hidden(deck: D.Deck, out: Path) -> None:
    """隠したページの、前の回の絵を控える（一覧で薄く見せる）。出力のフォルダには置かない（渡すフォルダに、隠した中身が残らないように）。"""
    try:
        before = [s["id"] for s in json.loads((out / "deck-info.json").read_text(encoding="utf-8"))["scenes"]]
    except (OSError, ValueError, KeyError, TypeError):
        return
    for p in deck.hidden:
        shot = out / "slides" / f"slide-{before.index(p.id) + 1:02d}.png" if p.id in before else None
        if shot and shot.is_file():
            to = PL.work(deck.root) / "hidden"
            to.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(shot, to / f"{p.id}.png")


def draw_hidden(deck: D.Deck, taste: T.Taste) -> None:
    """控えの無い（か、ページのファイルより古い）隠したページは、ここで描く。画面で中身を見られるように。描けなくても、書き出しは続ける。"""
    to = PL.work(deck.root) / "hidden"
    lack = [p for p in deck.hidden if not (to / f"{p.id}.png").is_file() or (p.file and p.file.stat().st_mtime > (to / f"{p.id}.png").stat().st_mtime)]
    if not lack:
        return
    try:
        to.mkdir(parents=True, exist_ok=True)
        only = dataclasses.replace(deck, pages=[dataclasses.replace(p, no=p.at + 1) for p in lack], hidden=[])
        with tempfile.TemporaryDirectory(dir=to) as tmp:
            shots = Path(tmp) / "slides"
            shots.mkdir()
            job, _ = R.job_of(only, taste, out={"html": str(Path(tmp) / "deck.html"), "shots": str(shots)}, gen=I.gen_map(I.find(only, taste)))
            R.run(job)
            for i, p in enumerate(lack, 1):
                shutil.copyfile(shots / f"slide-{i:02d}.png", to / f"{p.id}.png")
    except Exception as e:  # noqa: BLE001 - 控えが無くても、出力はできる
        err(f"隠したページの絵を描けなかった: {type(e).__name__}: {e}")


def make(deck: D.Deck, taste: T.Taste, out: Path, fmts, slots: list[dict], fill_rc: int = 0, review: bool = False, wanted: list[int] | None = None, again=None) -> int:
    """again があれば、順番が来てから資料を読み直す（待っている間に直った資料を、直す前の中身で上書きしない）。"""
    with alone(out):
        if again:
            deck, taste, slots, wanted = again()
        return _make(deck, taste, out, fmts, slots, fill_rc, review, wanted)


def _make(deck: D.Deck, taste: T.Taste, out: Path, fmts, slots: list[dict], fill_rc: int = 0, review: bool = False, wanted: list[int] | None = None) -> int:
    """検査して、頼まれた形で書き出す。wanted があれば、そこと変わったページだけを描き、残りは前の回のものを使う。"""
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    keep_hidden(deck, out)
    images = review or wanted is not None or any(f in fmts for f in ("png", "thumbs", "pptx"))
    shots = out / "slides"
    want = {"html": str(out / "deck.html")}
    if images:
        draw_hidden(deck, taste)
        want["shots"] = str(shots)
    if "pdf" in fmts:
        want["pdf"] = str(out / "deck.pdf")
    job, notes = R.job_of(deck, taste, out=want, gen=I.gen_map(slots))
    stamps, only, before, old = PA.stamps(deck, taste, job, out), None, {}, {}
    if wanted is not None:
        only, before, old = PA.plan(out, stamps, wanted)
        if only is None:
            print("前の出力をそのまま使えないので、全部のページを描く", file=sys.stderr)
    job["only"] = only
    of, newest = PA.origin(deck, taste, job, out)      # いまの中身の印。PDF・PPTX・動画が何から作られたかを控える
    keep = current(out, of, newest, fmts)
    gone = [n for n in ("deck.pdf", "deck.pptx", "deck.mp4") if (out / n).is_file() and n.split(".")[1] not in fmts and n not in keep] if wanted is not None else []
    if gone:
        print(f"前の回の {'・'.join(gone)} は古くなったので消した。渡す前に build --format {','.join(n.split('.')[1] for n in gone)} で出し直す", file=sys.stderr)
    if only is None:
        clean(out, keep)
    else:                                              # 前の回の画像は使う。作り直さない出力は、古いまま残さない
        for n in ("deck.pdf", "deck.pptx", "deck.mp4", "review.html"):
            if n not in keep:
                (out / n).unlink(missing_ok=True)
        for i in only:
            for p in (shots / "steps").glob(f"slide-{i + 1:02d}-*.png"):
                p.unlink()
    if images:
        shots.mkdir(exist_ok=True)
    result = R.run(job)
    if only is not None:
        result["fonts"] = {**((old.get("fonts") or {}).get("used") or {}), **(result.get("fonts") or {})}
    rep = C.collect(deck, result, notes, taste.notes)
    if only is not None:
        rep = PA.merge(rep, before, only)
    PR.say("一覧を作っている")
    made, failed = {"html": "deck.html"}, []
    pngs = [shots / f"slide-{p.no:02d}.png" for p in deck.pages]
    if "pdf" in fmts:
        made["pdf"] = "deck.pdf"
    if "png" in fmts:
        made["png"] = "slides/slide-01.png …" if len(pngs) > 1 else "slides/slide-01.png"
    for name, make in (("thumbs", lambda: "・".join(p.name for p in OUT.write_thumbs(pngs, [p.title for p in deck.pages], out, deck.title))),
                       ("pptx", lambda: PP.write([{"png": f, "title": p.title, "talk": p.talk} for f, p in zip(pngs, deck.pages)], out / "deck.pptx", deck.title) or "deck.pptx")):
        if name in fmts:
            try:
                made[name] = make()
            except Exception as e:  # noqa: BLE001 - 1 つの出力の失敗で、ほかの出力を捨てない
                failed.append(name)
                err(f"NG: {name} を作れなかった: {type(e).__name__}: {e}")
    if "mp4" in fmts:                                  # 書き終えた deck.html を撮る（錠はもう持っているので、資料のフォルダは渡さない）
        PR.say("動画を撮っている（動画の長さの 2〜4 倍かかる）")
        if M.video().main([str(out / "deck.html"), "--out", str(out / "deck.mp4"), "--overwrite"], locked=True) == 0:
            made["mp4"] = "deck.mp4"
        else:
            failed.append("mp4")
    if images and not review and wanted is None and not {"png", "thumbs"} & set(fmts):
        OUT.prune_pages(shots, 0)                     # PPTX だけのとき、途中の絵は残さない（ほかの人のファイルには触らない）
        with contextlib.suppress(OSError):
            shots.rmdir()
    if review:
        made["review"] = V.write(deck, rep, out, slots).name
    C.write(rep, out, made)
    embedded = bool(job["faces"]) and all(f["data"] for f in job["faces"]) and len(job["faces"]) == len(taste.fonts)
    info = {"from": PL.out_mark(deck.root), "title": deck.title, "taste": taste.name, "brand": {"primary": taste.brand.primary, "accent": taste.brand.accent, "font": taste.brand.font}, "colors": taste.colors, "pages": len(deck.pages), "outputs": made, "failed": failed,
            "errors": rep["errors"], "warnings": rep["warnings"], "fonts": {"embedded": embedded, "used": result.get("fonts"), "notes": notes},
            "chrome": result.get("chrome"), "scenes": [{"id": p.id, "title": p.title, "steps": r["steps"], "talk": p.talks} for p, r in zip(deck.pages, rep["pages"])], "began": deck.began, "drawn": [p.id for i, p in enumerate(deck.pages) if only is None or i in only], "stamps": stamps, "of": {**{n: rec for n, rec in keep.items() if rec}, **{n: {"of": of, "mark": list(PA._mark(out / n))} for n in ("deck.pdf", "deck.pptx", "deck.mp4") if n in made.values()}}, "seconds": round(time.monotonic() - started, 1)}
    (out / "deck-info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    C.say(rep, sys.stderr)
    PR.say(f"できた。誤り {rep['errors']} 件・警告 {rep['warnings']} 件")
    if only is not None:
        print("描いたページ: " + ("・".join(str(i + 1) for i in only) or "なし（変わっていない）"))
    print(f"{'review' if review else 'build'}: 誤り {rep['errors']} 件・警告 {rep['warnings']} 件（{len(deck.pages)} ページ・テイスト {taste.name}・{info['seconds']} 秒）")
    for k, v in made.items():
        print(f"  {k}: {v}")
    print(out)
    empty = [s for s in slots if not s["exists"]]
    if empty and not review:
        err(f"まだ描いていない絵が {len(empty)} 枚ある（仮の面で出した）: " + "・".join(f"{s['page']}/{s['slot']}" for s in empty[:8]))
    return rc_of(2 if rep["errors"] else 0, fill_rc, 1 if failed or (empty and not review) else 0)


def cmd_review(a) -> int:
    """絵は描かない（見るたびに枠を使わないように）。"""
    lack = R.lacking()
    if lack:
        err(f"NG: {lack}")
        return 4
    deck, taste = load(a)
    return make(deck, taste, review_out(a, deck), (), I.find(deck, taste), review=True)


def review_out(a, deck: D.Deck) -> Path:
    return out_dir(a, deck) if a.out else PL.default_out(SKILL, PL.load_config(SKILL), deck.root) / "review"


def cmd_images(a) -> int:
    deck, taste = load(a)
    slots = [s for s in I.find(deck, taste) if not (a.missing and s["exists"])]
    where = {"own": "持ち込み", "placed": "置いた絵", "generated": "生成"}
    for s in slots:
        role = {"background": "背景", "object": "部品"}.get(s["role"], "1 枚絵")
        state = ("別のテイストで描いた絵" if s["other_style"] else "あり") if s["exists"] else "まだ"
        print(f"{s['no']}枚目 {s['page']} / {s['slot']}（{role}{'・場面 ' + s['scene'] if s['scene'] else ''}・{where[s['origin']]}・{state}）: {s['prompt']}" + (f"\n  {s['path']}" if s["path"] and s["exists"] else ""))
    if a.json:
        keep = ("no", "page", "slot", "role", "scene", "clear", "origin", "exists", "other_style", "key", "path", "rect", "shape", "prompt", "text")
        Path(a.json).write_text(json.dumps([{k: s.get(k) for k in keep} for s in slots], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"絵の枠 {len(slots)}")
    return 0


def cmd_fill(a) -> int:
    deck, taste = load(a)
    slots = I.find(deck, taste)
    mine = {D.pick(deck, x).id for x in a.page or []}
    rc, n = I.fill(deck, [s for s in slots if not mine or s["page"] in mine], a.parallel, a.retries, a.restyle)
    print(f"fill: {n} 枚描いた")
    return rc


def cmd_revise(a) -> int:
    deck, taste = load(a)
    slots = I.find(deck, taste)
    s = I.pick(deck, slots, a.page, a.slot)
    files = [Path(s["path"]), Path(s["path"]).with_suffix(".json")]
    PL.work(deck.root).mkdir(parents=True, exist_ok=True)
    with (PL.work(deck.root) / f"{files[0].stem}.lock").open("a+b") as turn:
        if not OS.lock_nowait(turn.fileno()):            # 同じ絵を 2 つが同時に直すと、控えに残る「前の絵」が食い違う
            raise D.DeckError("この絵は、いま別の頼みで直している途中。終わってから、もう一度頼む")
        was = {f: f.read_bytes() if f.is_file() else None for f in files}
        rc = I.revise(deck, slots, s, a.note, remake=a.remake, attach=a.attach or [], retries=a.retries)
        if rc == 0:
            if was[files[0]] is not None:                # 描けてから控える（描いている間の、ほかの直しや undo と混ざらない。直せなければ何も残らない）
                E.keep(deck.root, was, f"{s['no']} ページ目の絵を直した")
            print(s["path"])
    return rc


def cmd_layers(a) -> int:
    deck = D.load(a.deck)
    rows = [r for r in E.listing(deck) if not a.page or r["id"] == D.pick_any(deck, a.page).id]
    off = [p for p in deck.hidden if not a.page or p.id == D.pick_any(deck, a.page).id]
    if a.json:
        print(json.dumps(rows + [{"no": 0, "id": p.id, "title": p.title, "hidden": True} for p in off], ensure_ascii=False))
        return 0
    name = M.NAMES
    for r in rows:
        print(f"{r['no']} ページ目 {r['id']}（{name[r['mode']]}・{'・'.join(L.LAYERS[k] for k in r['layers'])}）: {r['title']}")
        for i in r["items"]:
            print(f"  {'絵の中のテキスト' if r['mode'] == 'image' else L.LAYERS[i['layer']]} {i['no']}: {i['text']}")
        for w in [] if r["items"] else r["words"]:
            print(f"  絵の中のテキスト（型で書いてあるので、draw の中を直す）: {w}")
    for p in off:
        print(f"隠したページ {p.id}: {p.title}（出すには edit --page {p.id} --show）")
    return 0


def cmd_memo(a) -> int:
    from . import memos
    if a.add is not None:
        if not a.page:
            raise D.DeckError("どのページかを --page で渡す")
        m = memos.add(a.deck, a.page, a.add)
        print(f"メモを付けた: {m['id']}")
    elif a.done:
        memos.done(a.deck, a.done)
        print(f"メモを {len(a.done)} 件消した")
    else:
        deck = D.load(a.deck)
        rows = memos.live(deck)
        pages = {p.id: p for p in (*deck.pages, *deck.hidden)}
        for m in sorted(rows, key=lambda m: pages[m["page"]].at):
            p = pages[m["page"]]
            print(f"{m['id']}\t{f'{p.no} ページ目' if p.no else '非表示'} {p.id}（{p.title}）\t{m['text']}")
        print(f"メモ {len(rows)} 件")
    return 0


def ops_of(a) -> list[dict]:
    """edit の引数 → 直しの並び。"""
    if a.op:
        try:
            raw = json.loads(sys.stdin.read() if a.op == "-" else a.op)
        except ValueError as e:
            raise D.DeckError(f"--op の JSON が読めない: {e}")
        ops = raw if isinstance(raw, list) else [raw]
        if not ops or not all(isinstance(o, dict) for o in ops):
            raise D.DeckError("--op は {do: …} か、その並びで書く")
        return ops
    ops, page = [], a.page
    for k, v in (("taste", a.taste), ("brand", a.brand)):
        if v is not None:
            f = Path(v).expanduser()
            if not v.strip().startswith("#") and f.exists():               # ファイルで渡したら、資料から見た書き方に直す
                root = D.deck_file(a.deck).parent
                v = f.resolve().relative_to(root).as_posix() if f.resolve().is_relative_to(root) else str(f.resolve())
            ops.append({"do": "set", "key": k, "value": v})
    if page is None and (a.item or a.to or a.html or a.mode or a.move_to or a.remove or a.scene or a.hide or a.show):
        raise D.DeckError("どのページかを --page で渡す")
    if a.item or a.to:
        ops.append({"do": "words", "page": page, "item": a.item or 1, "to": a.to, "layer": a.layer or "text"})
    if a.html:
        if not a.layer:
            raise D.DeckError("--html には、どの層を直したかを --layer で添える（ページ全体なら whole）")
        f = Path(a.html).expanduser()
        if not f.is_file():
            raise D.DeckError(f"--html のファイルが無い: {a.html}")
        look = a.layer == "look"
        ops.append({"do": "page", "page": page, "layer": "text" if look else a.layer, "look": look, "html": f.read_text(encoding="utf-8")})
    if a.mode:
        ops.append({"do": "mode", "page": page, "value": a.mode, "draw": {k: v for k, v in (("scene", a.scene), ("words", a.word)) if v}})
    elif a.scene or a.word:
        ops.append({"do": "page-set", "page": page, "key": "draw", "value": {k: v for k, v in (("scene", a.scene), ("words", a.word)) if v}})
    if a.move_to:
        ops.append({"do": "move", "page": page, "to": a.move_to})
    if a.hide or a.show:
        ops.append({"do": "page-set", "page": page, "key": "hidden", "value": a.hide})
    if a.remove:
        ops.append({"do": "remove", "page": page})
    if not ops:
        raise D.DeckError("何を直すかが無い（--item と --to・--layer と --html・--taste・--brand・--mode・--move-to・--remove・--hide・--show・--op のどれか）")
    return ops


def cmd_edit(a) -> int:
    drawn = []
    for got in E.apply_all(a.deck, ops_of(a)):
        print(got["say"])
        drawn += got["pages"] if "picture" in got["layers"] else []
    again = [p for p in D.load(a.deck).pages if p.mode == "image" and p.id in drawn]
    if again:
        print("絵を描き直すには: fill " + " ".join(f"--page {p.no}" for p in again) + "（描くまでは仮の面になる）", file=sys.stderr)
    print("見るには: build --changed --no-fill（変わったページだけを描く。--here で作った資料なら --here も）。戻すには: undo", file=sys.stderr)
    return 0


def cmd_undo(a) -> int:
    print(f"戻した: {E.undo(a.deck, a.force)}")
    return 0


STARTER = {"cover": """<section>
  <style>
    :scope { justify-content: center; }
    .lead { font-size: var(--t-lead); color: var(--sub); margin-top: var(--space-3); }
  </style>
  <h1>資料の題を、<br>言い切りで書く</h1>
  <p class="lead">何のための資料か、1 行で</p>
</section>
"""}


def cmd_new(a) -> int:
    root = Path(a.dir).expanduser().resolve()
    if (root / "deck.json").exists():
        err(f"NG: もう資料がある: {root}（上書きしない）")
        return 2
    taste = T.load(a.taste, root, brand_of(a))
    brand = a.brand
    if brand and not brand.strip().startswith("#"):
        f = Path(brand).expanduser().resolve()
        brand = f.relative_to(root).as_posix() if f.is_relative_to(root) else str(f)
        if not f.is_relative_to(root):
            err("注: ブランドのファイルが資料のフォルダの外にあるので、deck.json にはこの機械での場所を書いた。人に渡す資料なら、ファイルを資料のフォルダに写して deck.json の brand を書き換える")
    (root / "pages").mkdir(parents=True, exist_ok=True)
    (root / "assets").mkdir(exist_ok=True)
    kind = a.mode or HOME_MODE
    page = root / "pages" / "01-cover.html"
    if kind != "image" and not page.exists():
        page.write_text(re.sub(r"(<h1[^>]*>).*?(</h1>)", lambda m: m[1] + html.escape(a.title) + m[2], STARTER["cover"], flags=re.S) if a.title else STARTER["cover"], encoding="utf-8")
    title = a.title or "資料の題"
    first = {"id": "cover", "title": title, **({"draw": {"words": [title], "scene": "何を、どんな様子で描くか（人・物・場所・時間・見る角度）"}} if kind == "image" else {"file": "pages/01-cover.html"}), "talk": ""}
    raw = {"title": title, **({"mode": kind} if kind != "html" else {}), "taste": a.taste or D.DEFAULT_TASTE, **({"brand": brand} if brand else {}), "footer": "", "page_numbers": True,
           **({"player": {"notes": True, "sound": True}} if kind == "motion" else {}), "pages": [first]}
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"雛形を作った: {root}（テイスト {taste.name}）")
    print(f"書く前に読む（テイストの説明）: {taste.dir / 'taste.md'}")
    return 0


def c_where(a) -> int:
    """SKILL.md の相対のリンクは、スキルのフォルダだけがリンクで置かれていると切れる。実体の在りかを出す。"""
    core = Path(__file__).resolve().parents[1]
    skills = core.parent / "skills"
    rows = [("書き方（html のページ）", skills / "html-slide" / "references" / "authoring.md"),
            ("書き方（時間の属性・話す台本）", skills / "motion-slide" / "references" / "authoring.md"), ("書き方（1 枚の絵）", skills / "image-slide" / "SKILL.md"),
            ("見本の資料（図解・1 枚絵・動き・混ぜた 1 冊）", core.parent / "samples" / "decks")]
    rows += [(what, core / "references" / name) for what, name in (
        ("検査の規則と直し方", "checks.md"), ("ブランド・テイスト・字体・ロゴ", "tastes.md"), ("挿絵", "images.md"),
        ("言葉で受けた直し", "edits.md"), ("道具が無い場で使う", "without-tools.md"))]
    rows += [("全体の方針（芯と描き方の分け方）", core / "PRINCIPLES.md"), ("検品の基準（共通）", core / "INSPECTION.md"), ("検品の基準（1 枚の絵）", skills / "image-slide" / "INSPECTION.md"), ("検品の基準（動き）", skills / "motion-slide" / "INSPECTION.md"), ("受けた指摘", core / "FEEDBACK.md"), ("テイスト", core / "tastes"),
             ("設定の雛形", core / "config.example.yaml")]
    for what, path in rows:
        print(f"{what}: {path}")
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def drawing(p):
        p.add_argument("--parallel", type=int, help=f"同時に描く本数（既定 {I.PARALLEL}）")
        p.add_argument("--retries", type=int, default=1, help="描けなかったときのやり直しの回数（既定 1）")

    def deck_args(p, out=True):
        p.add_argument("--progress", action="store_true", help="進み具合を 1 行の文で stderr に出す（「進み: 5 ページ中 3 ページ目を確かめている」）")
        p.add_argument("--here", action="store_true", help="書き込みを資料のフォルダの中だけにする（出力は out/、描いた絵は .slide/pictures/）")
        p.add_argument("deck", help="資料のフォルダ（deck.json のある所）")
        p.add_argument("--taste", help="テイストの名前か、持ち込みのフォルダ（deck.json より優先）")
        p.add_argument("--brand", help="ブランドの色（\"#1c4fd6\"・\"#1c4fd6,#f5a623\"）か、ブランドの YAML（deck.json より優先）")
        if out:
            p.add_argument("--out", help="出力先のフォルダ")

    p = sub.add_parser("where", help="文書・テイスト・見本の在りか（絶対パス）")
    p.set_defaults(func=c_where)
    p = sub.add_parser("new", help="雛形を作る")
    p.add_argument("dir")
    p.add_argument("--title")
    p.add_argument("--mode", choices=M.MODES, help=f"最初のページと、資料の既定の描き方（省けばこのスキルの {HOME_MODE}）")
    p.add_argument("--taste")
    p.add_argument("--brand", help="ブランドの色か、ブランドの YAML（deck.json に書き込む）")
    p.set_defaults(func=cmd_new)
    p = sub.add_parser("check", help="検査だけ")
    deck_args(p)
    p.add_argument("--json", action="store_true", help="結果の JSON だけを stdout に出す")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("build", help="検査 → 出力")
    deck_args(p)
    p.add_argument("--format", help="pptx,pdf,png,thumbs・mp4 から選ぶ（省けば mp4 のほか全部。deck.html はいつも出す。mp4 は順に出るページのある資料だけ）")
    p.add_argument("--page", action="append", help="このページ（id か番号。何度でも）と、前の回から変わったページだけを描く。ほかは前の回のものを使う（省いたときの形は png,thumbs）")
    p.add_argument("--changed", action="store_true", help="前の回から変わったページだけを描く")
    p.add_argument("--no-fill", action="store_true", help="Codex で描かない。まだ無い絵は仮の面にする（rc=1）")
    drawing(p)
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("review", help="全ページを並べて見る review.html")
    deck_args(p)
    p.set_defaults(func=cmd_review)
    p = sub.add_parser("images", help="絵の枠の一覧")
    deck_args(p, out=False)
    p.add_argument("--missing", action="store_true", help="まだ無い枠だけ")
    p.add_argument("--json", help="一覧（描く指示の全文つき）を書き出す先")
    p.set_defaults(func=cmd_images)
    p = sub.add_parser("fill", help="まだ無い絵を Codex で描く")
    deck_args(p, out=False)
    p.add_argument("--page", action="append", metavar="番号かid", help="このページの絵だけを描く（並べて書ける）")
    p.add_argument("--restyle", action="store_true", help="別のテイストのときに描いた絵も、今のテイストの画風で描き直す")
    drawing(p)
    p.set_defaults(func=cmd_fill)
    p = sub.add_parser("revise", help="絵を 1 枚だけ直す")
    deck_args(p, out=False)
    p.add_argument("--page", required=True, help="ページの id か番号")
    p.add_argument("--slot", help="枠の名前（1 ページに枠が複数あるとき）")
    p.add_argument("--note", help="直す指示")
    p.add_argument("--attach", action="append", help="参考画像（何度でも）")
    p.add_argument("--remake", action="store_true", help="いまの絵を土台にせず描き直す")
    p.add_argument("--retries", type=int, default=1, help="描けなかったときのやり直しの回数（既定 1）")
    p.set_defaults(func=cmd_revise)
    p = sub.add_parser("layers", help="ページごとの、名前と番号で呼べるもの")
    p.add_argument("deck")
    p.add_argument("--page", help="ページの id か番号（省けば全部）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_layers)
    p = sub.add_parser("edit", help="1 か所だけ直す（前の形を控える）")
    p.add_argument("deck")
    p.add_argument("--page", help="ページの id か番号（--mode なら all も）")
    p.add_argument("--item", type=int, help="テキストの番号（layers で見る。省けば 1。1 枚の絵のページでは、絵の中のテキストの番号）")
    p.add_argument("--to", help="新しいテキスト")
    p.add_argument("--layer", choices=[*L.LAYERS, "look", "whole"], help="直す層。text テキストの言い回し・look テキストの見た目・figure 図形・picture 画像の置き方・ground 背景・motion 動き・whole ページ全体")
    p.add_argument("--html", help="書き直したページの HTML のファイル。--layer のほかが変わっていれば書き込まない")
    p.add_argument("--taste")
    p.add_argument("--brand")
    p.add_argument("--mode", choices=M.MODES, help="描き方。image にするときは --scene も")
    p.add_argument("--scene", help="1 枚の絵に描く場面")
    p.add_argument("--word", action="append", help="1 枚の絵に描く文字（何度でも。1 つ目が主役。省けば見出し）")
    p.add_argument("--move-to", type=int, help="この番号へ動かす")
    p.add_argument("--remove", action="store_true", help="並びから外す（ファイルは残す）")
    off = p.add_mutually_exclusive_group()
    off.add_argument("--hide", action="store_true", help="ページを隠す（非表示スライドに設定。消さない。出力とページ番号から外れる）")
    off.add_argument("--show", action="store_true", help="隠したページを出す（id で指す）")
    p.add_argument("--op", help="直しの JSON（1 つか並び。- なら stdin。core/slidecore/edit.py の先頭に一覧）")
    p.set_defaults(func=cmd_edit)
    p = sub.add_parser("memo", help="ページに付けたメモを見る・付ける・消す")
    p.add_argument("deck")
    p.add_argument("--page", help="--add の先のページ（id か番号）")
    what = p.add_mutually_exclusive_group()
    what.add_argument("--add", help="メモを付ける")
    what.add_argument("--done", action="append", metavar="ID", help="直したメモを消す（何度でも）")
    p.set_defaults(func=cmd_memo)
    p = sub.add_parser("undo", help="いちばん新しい直しを 1 つ戻す")
    p.add_argument("deck")
    p.add_argument("--force", action="store_true", help="直したあとに別の手で書き換えた分ごと戻す")
    p.set_defaults(func=cmd_undo)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    PR.on = getattr(a, "progress", False)
    try:
        if getattr(a, "here", False):
            out, pictures = PL.here(D.deck_file(a.deck).parent)
            os.environ["SLIDE_CACHE"] = str(pictures)
            if getattr(a, "out", None) is None:
                a.out = str(out)
        return a.func(a)
    except D.DeckError as e:
        err(f"NG: {e}")
        return 2
    except R.RenderError as e:
        err(f"NG: {e}")
        return e.rc


def run(skill: str, argv=None) -> int:
    """それぞれのスキルの scripts/*.py から呼ぶ。skill が変えるのは、`new` の雛形の描き方だけ（読むときの既定は、どこから呼んでも html）。"""
    global HOME_MODE
    HOME_MODE = {"image-slide": "image", "motion-slide": "motion"}.get(skill, "html")
    for _out in (sys.stdout, sys.stderr):   # Windows の既定（cp932・\r\n）でなく UTF-8・\n で出す。読むのはエージェントとサーバ
        _out.reconfigure(encoding="utf-8", newline="\n")
    signal.signal(signal.SIGTERM, lambda *_a: sys.exit(143))     # 止められたら、後始末（描いている子を止める・錠を外す）を通って終わる
    return main(argv)

#!/usr/bin/env python3
"""スライドのスキル（html-slide・image-slide・motion-slide）の入口の本体（ADR 0040）。資料（deck.json と pages/*.html）→ 検査 → deck.html・PDF・ページの画像・サムネイル・PPTX。

    new      資料のフォルダの雛形を作る
    check    検査だけ（全ページ・inspect.json と inspect.md）
    build    検査 → 出力。誤りがあっても全部出し、rc=2 を返す（見ながら直せるように）
    review   全ページを縦に並べ、メモと検査の結果を添えた review.html（--watch で保存のたびに作り直す）
    images   絵の枠の一覧（背景・部品・1 枚絵、描いてあるか）
    fill     まだ無い絵を Codex で描く（build も先にこれをする）
    revise   絵を 1 枚だけ直す（部品だけを直しても、背景はそのまま）
    catalog  組み見本の一覧（合う中身・合わない中身と、並べた画像）
    tastes   テイストの一覧

終了コード: 0=成功 / 1=実行時エラー（作れなかった出力・描けなかった絵がある）/ 2=資料の誤り（検査の誤りを含む）/ 4=依存不足・Codex の認証
同時に起きたら 4 → 2 → 1 の順に強いものを返す。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import time
from pathlib import Path

from . import cache as K  # noqa: E402
from . import brands as BR  # noqa: E402
from . import checks as C  # noqa: E402
from . import deckio as D  # noqa: E402
from . import gallery as G  # noqa: E402
from . import imagegen as I  # noqa: E402
from . import outputs as OUT  # noqa: E402
from . import places as PL  # noqa: E402
from . import pptx_pages as PP  # noqa: E402
from . import modes as M  # noqa: E402
from . import render as R  # noqa: E402
from . import review as V  # noqa: E402
from . import tastes as T  # noqa: E402

SKILL = "slide"
HOME_MODE = "html"          # `new` の雛形の描き方（run が、呼んだスキルに合わせる）
MADE = ("deck.html", "deck.pdf", "deck.pptx", "deck-info.json", "inspect.json", "inspect.md", "thumbs.png", "review.html")


def err(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def rc_of(*codes: int) -> int:
    return next((c for c in (4, 2, 1) if c in codes), 0)


def out_dir(a, deck: D.Deck) -> Path:
    out = Path(a.out).expanduser().resolve() if a.out else PL.out_root(SKILL, PL.load_config(SKILL)) / deck.root.name
    if out == deck.root or deck.root.is_relative_to(out):
        raise D.DeckError("--out は、資料のフォルダそのものや、その親にはできない（資料の中なら out/ のような別のフォルダにする）")
    for p in ("pages", "assets"):
        if out.is_relative_to(deck.root / p):
            raise D.DeckError(f"--out を資料の {p}/ の中にはできない")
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
    print(f"check: 誤り {rep['errors']} 件・警告 {rep['warnings']} 件（{len(deck.pages)} ページ・テイスト {taste.name}）")
    print(out / "inspect.md")
    return 2 if rep["errors"] else 0


def clean(out: Path) -> None:
    """前の回の出力を消す（作れなかったものが、前の回のまま残って成功に見えないように）。"""
    for n in MADE:
        (out / n).unlink(missing_ok=True)
    for p in out.glob("thumbs-[0-9][0-9].png"):
        p.unlink()
    OUT.prune_pages(out / "slides", 0)
    if (out / "slides" / "steps").is_dir():
        for p in (out / "slides" / "steps").glob("slide-[0-9]*-[0-9]*.png"):
            p.unlink()


def cmd_build(a) -> int:
    try:
        fmts = OUT.formats_of(a.format)
    except ValueError as e:
        err(f"NG: {e}")
        return 2
    deck, taste = load(a)
    out = out_dir(a, deck)
    lack = R.lacking()
    if lack:
        err(f"NG: {lack}")
        return 4
    slots = I.find(deck, taste)
    fill_rc = 0
    if not a.no_fill:
        fill_rc, _ = I.fill(deck, slots, a.parallel, a.retries)
        if fill_rc == 4:               # 前の出力には触らない
            return 4
    return make(deck, taste, out, fmts, slots, fill_rc)


def make(deck: D.Deck, taste: T.Taste, out: Path, fmts, slots: list[dict], fill_rc: int = 0, review: bool = False) -> int:
    """検査して、頼まれた形で書き出す。"""
    out.mkdir(parents=True, exist_ok=True)
    clean(out)
    started = time.monotonic()
    images = review or any(f in fmts for f in ("png", "thumbs", "pptx"))
    shots = out / "slides"
    if images:
        shots.mkdir(exist_ok=True)
    want = {"html": str(out / "deck.html")}
    if images:
        want["shots"] = str(shots)
    if "pdf" in fmts:
        want["pdf"] = str(out / "deck.pdf")
    job, notes = R.job_of(deck, taste, out=want, gen=I.gen_map(slots))
    result = R.run(job)
    rep = C.collect(deck, result, notes, taste.notes)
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
    if images and not review and not {"png", "thumbs"} & set(fmts):
        shutil.rmtree(shots, ignore_errors=True)      # PPTX だけのとき、途中の絵は残さない
    if review:
        made["review"] = V.write(deck, rep, out, slots).name
    C.write(rep, out, made)
    embedded = bool(job["faces"]) and all(f["data"] for f in job["faces"]) and len(job["faces"]) == len(taste.fonts)
    info = {"title": deck.title, "taste": taste.name, "brand": {"primary": taste.brand.primary, "accent": taste.brand.accent, "font": taste.brand.font}, "colors": taste.colors, "pages": len(deck.pages), "outputs": made, "failed": failed,
            "errors": rep["errors"], "warnings": rep["warnings"], "fonts": {"embedded": embedded, "used": result.get("fonts"), "notes": notes},
            "chrome": result.get("chrome"), "scenes": [{"id": p.id, "title": p.title, "steps": r.get("steps", []), "talk": p.talks} for p, r in zip(deck.pages, result["pages"])], "seconds": round(time.monotonic() - started, 1)}
    (out / "deck-info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    C.say(rep, sys.stderr)
    print(f"{'review' if review else 'build'}: 誤り {rep['errors']} 件・警告 {rep['warnings']} 件（{len(deck.pages)} ページ・テイスト {taste.name}・{info['seconds']} 秒）")
    for k, v in made.items():
        print(f"  {k}: {v}")
    print(out)
    empty = [s for s in slots if not s["exists"]]
    if empty and not review:
        err(f"まだ描いていない絵が {len(empty)} 枚ある（仮の面で出した）: " + "・".join(f"{s['page']}/{s['slot']}" for s in empty[:8]))
    return rc_of(2 if rep["errors"] else 0, fill_rc, 1 if failed or (empty and not review) else 0)


def cmd_review(a) -> int:
    """絵は描かない（保存のたびに枠を使わないように）。--watch の間は、資料の誤りでも止めずに待つ。"""
    lack = R.lacking()
    if lack:
        err(f"NG: {lack}")
        return 4

    def once() -> int:
        try:
            deck, taste = load(a)
            return make(deck, taste, review_out(a), (), I.find(deck, taste), review=True)
        except D.DeckError as e:
            err(f"NG: {e}")
            return 2
        except R.RenderError as e:
            err(f"NG: {e}")
            return e.rc

    if not a.watch:
        return once()
    root = D.deck_file(a.deck).parent
    print("見張っている（Ctrl+C で終わる）", flush=True)

    def roots() -> list[Path]:
        try:
            t = load(a)[1].dir
            pics = K.area_path(K.root(SKILL, PL.load_config(SKILL)), root)          # 描いた絵の置き場（別の窓で fill・revise したら映す）
            return [root, *([] if t.is_relative_to(root) else [t]), *([pics] if pics.is_dir() else [])]
        except D.DeckError:
            return [root]
    return V.watch(once, roots, review_out(a))


def review_out(a) -> Path:
    root = D.deck_file(a.deck).parent
    return out_dir(a, D.Deck(root, {}, "", [])) if a.out else PL.out_root(SKILL, PL.load_config(SKILL)) / root.name / "review"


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
    rc, n = I.fill(deck, slots, a.parallel, a.retries, a.restyle)
    print(f"fill: {n} 枚描いた")
    return rc


def cmd_revise(a) -> int:
    deck, taste = load(a)
    slots = I.find(deck, taste)
    s = I.pick(deck, slots, a.page, a.slot)
    rc = I.revise(deck, slots, s, a.note, remake=a.remake, attach=a.attach or [], retries=a.retries)
    if rc == 0:
        print(s["path"])
    return rc


STARTER = {"cover": """<section data-role="cover">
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
    print(taste.dir / "taste.md")
    return 0


def list_out(a) -> Path:
    return Path(a.out).expanduser().resolve() if a.out else PL.out_root(SKILL, PL.load_config(SKILL))


def cmd_catalog(a) -> int:
    more, notes = G.outside(PL.load_config(SKILL))
    for r in G.recipes() + more:
        print(G.describe(r))
    for n in notes:
        err(f"警告: {n}")
    if not a.text:
        print(G.catalog(a.taste, list_out(a), brand_of(a), more))
    return 0


def cmd_tastes(a) -> int:
    for n in T.bundled():
        print(f"{n}: {G.taste_line(n)}\n  {T.ROOT / n / 'taste.md'}")
    if not a.text:
        print(G.tastes(list_out(a), brand_of(a)))
    return 0


def c_where(a) -> int:
    """SKILL.md の相対のリンクは、スキルのフォルダだけがリンクで置かれていると切れる。実体の在りかを出す。"""
    core = Path(__file__).resolve().parents[1]
    skills = core.parent / "skills"
    rows = [("書き方（html のページ）", skills / "html-slide" / "references" / "authoring.md"),
            ("見本の資料", skills / "html-slide" / "examples")]
    rows += [(what, core / "references" / name) for what, name in (
        ("検査の規則と直し方", "checks.md"), ("ブランド・テイスト・字体・ロゴ", "tastes.md"), ("挿絵", "images.md"),
        ("組み見本の読み方と足し方", "dictionary.md"), ("道具が無い場で使う", "without-tools.md"))]
    rows += [("検品の基準", core / "INSPECTION.md"), ("受けた指摘", core / "FEEDBACK.md"), ("テイスト", core / "tastes"),
             ("組み見本", core / "dictionary"), ("設定の雛形", core / "config.example.yaml")]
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
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("build", help="検査 → 出力")
    deck_args(p)
    p.add_argument("--format", help="pptx,pdf,png,thumbs から選ぶ（省けば全部。deck.html はいつも出す）")
    p.add_argument("--no-fill", action="store_true", help="Codex で描かない。まだ無い絵は仮の面にする（rc=1）")
    drawing(p)
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("review", help="全ページを並べて見る review.html")
    deck_args(p)
    p.add_argument("--watch", action="store_true", help="資料が変わるたびに作り直す（ブラウザは再読み込み・Ctrl+C で終わる）")
    p.set_defaults(func=cmd_review)
    p = sub.add_parser("images", help="絵の枠の一覧")
    deck_args(p, out=False)
    p.add_argument("--missing", action="store_true", help="まだ無い枠だけ")
    p.add_argument("--json", help="一覧（描く指示の全文つき）を書き出す先")
    p.set_defaults(func=cmd_images)
    p = sub.add_parser("fill", help="まだ無い絵を Codex で描く")
    deck_args(p, out=False)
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
    for name, func, what in (("catalog", cmd_catalog, "組み見本の一覧"), ("tastes", cmd_tastes, "テイストの一覧")):
        p = sub.add_parser(name, help=what)
        if name == "catalog":
            p.add_argument("--taste", help="どのテイストで描くか（既定は quiet）")
        p.add_argument("--brand", help="ブランドの色（\"#1c4fd6\"・\"#1c4fd6,#f5a623\"）か、ブランドの YAML（deck.json より優先）")
        p.add_argument("--text", action="store_true", help="文字の一覧だけ（画像を作らない）")
        p.add_argument("--out", help="画像を置くフォルダ")
        p.set_defaults(func=func)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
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
    return main(argv)

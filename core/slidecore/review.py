"""レビューの画面: 全ページを縦に並べ、ページごとにメモと検査の結果を出す review.html（ADR 0007）。

ページは build と同じ画像で見せ、誤りと警告の場所を枠で重ねる。段のあるページは、段ごとの画面も順に並べる。review.html は同じフォルダの slides/ を読むので、フォルダごと動かす。
正本はページの HTML。ここでは直さない。--watch は資料が変わるたびに作り直す（ブラウザは再読み込み）。
"""
from __future__ import annotations

import hashlib
import re
import time
from html import escape
from pathlib import Path

from . import checks as C
from . import oscompat as OS

TEMPLATE = Path(__file__).resolve().parent.parent / "web" / "review.html"
POLL, SETTLE = 0.5, 0.3


def esc(s) -> str:
    return escape(str(s if s is not None else ""), quote=True)


def _table(fs: list[dict]) -> str:
    if not fs:
        return '<p class="none">検査: 問題なし</p>'
    rows = []
    for i, f in enumerate(fs):
        mark = f' data-mark="{i}"' if f.get("rect") else ""
        target = f'<div class="target">{esc(f["target"])}</div>' if f.get("target") else ""
        fix = f'<div class="fix">→ {esc(f["fix"])}</div>' if f.get("fix") else ""
        rows.append(f'<tr class="lv-{f["level"]}"{mark}><td>{C.LEVEL[f["level"]]}</td><td>{esc(C.RULES.get(f["rule"], f["rule"]))}</td><td>{esc(f["detail"])}{target}{fix}</td></tr>')
    return '<table class="checks"><thead><tr><th>段階</th><th>規則</th><th>中身と直し方</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>"


def _marks(fs: list[dict]) -> str:
    out = []
    for i, f in enumerate(fs):
        if f.get("rect"):
            x, y, w, h = f["rect"]
            x0, y0, x1, y1 = max(0, x), max(0, y), min(1920, x + w), min(1080, y + h)       # 舞台に見えている所だけ
            if x1 < x0 or y1 < y0:
                continue                    # 舞台の外だけの物は、表の行だけ
            w, h = max(12, x1 - x0), max(12, y1 - y0)
            x, y = min(x0, 1920 - w), min(y0, 1080 - h)
            out.append(f'<i class="mark lv-{f["level"]}" data-of="{i}" style="left:{x / 19.2:.2f}%;top:{y / 10.8:.2f}%;width:{w / 19.2:.2f}%;height:{h / 10.8:.2f}%"></i>')
    return "".join(out)


def _badges(p: dict, ok: bool) -> str:
    n = {lv: sum(f["level"] == lv for f in p["findings"]) for lv in ("error", "warn")}
    return ('<span class="badge ok">OK</span>' if ok else "") + (f'<span class="badge err">誤り {n["error"]}</span>' if n["error"] else "") + (f'<span class="badge warn">警告 {n["warn"]}</span>' if n["warn"] else "")


def _pictures(slots: list[dict]) -> str:
    """そのページの絵の枠（層ごとに直せるように、名前と役を出す）。"""
    if not slots:
        return ""
    role = {"background": "背景", "object": "部品"}
    rows = "".join(f'<li><b>{esc(s["slot"])}</b>（{role.get(s["role"], "1 枚絵")}）{esc(s["prompt"])}</li>' for s in slots)
    return f'<h3>絵</h3><ul class="pics">{rows}</ul>'


def _steps(p, r: dict, tag: str) -> str:
    """段のあるページの、段ごとの画面。最初の画面から順に、その段の語りと、その段だけの誤りを添える。

    画像の番号は「何番目に出る段か」、検査の stop は書いた段の番号（data-step の数。飛んでいてよい）。
    """
    if not r.get("steps"):
        return ""
    stops, talks = [0, *r["steps"]], p.talks
    cells = []
    for k, stop in enumerate(stops):
        name = "最初の画面" if k == 0 else f"{k} 段目" + (f"（data-step {stop}）" if stop != k else "")
        said = talks[k] if len(talks) > 1 and k < len(talks) else ""
        bad = sum(f["level"] == "error" and f.get("stop", stops[-1]) == stop for f in r["findings"])
        src = f"slides/steps/slide-{p.no:02d}-{k}.png?{tag}"
        cells.append(f'<li><button type="button" data-step-src="{src}"{" data-last" if k == len(stops) - 1 else ""} aria-label="{p.no}枚目の{name}を大きく見る"><img src="{src}" width="1920" height="1080" loading="lazy" alt=""></button>'
                     f'<b>{esc(name)}</b>{f"""<span class="badge err">誤り {bad}</span>""" if bad else ""}{f"<p>{esc(said)}</p>" if said else ""}</li>')
    return f'<h3>段ごとの画面（{len(stops)}）</h3><ol class="steps">{"".join(cells)}</ol>'


def html(deck, rep: dict, stamp: str, slots: list[dict] | None = None) -> str:
    toc, body = [], []
    tag = hashlib.sha256(stamp.encode()).hexdigest()[:8]          # 作り直したら画像を読み直させる
    for p, r in zip(deck.pages, rep["pages"]):
        b, title = _badges(r, p.ok), esc(p.title)
        toc.append(f'<li><a href="#p{p.no}"><span class="no">{p.no}</span> {title}</a> {b}</li>')
        side = "".join(f"<h3>{name}</h3>" + (f'<div class="text">{esc(v)}</div>' if v else '<p class="none">なし</p>') for name, v in (("メモ", p.memo), ("話す台本", p.talk)))
        if p.wish:
            side += f'<h3>見せ方の希望</h3><div class="text">{esc(p.wish)}</div>'
        side += _pictures([s for s in slots or [] if s["page"] == p.id])
        file = esc(p.file.relative_to(deck.root).as_posix() if p.file else "")
        ok, opened = (" is-ok", "") if p.ok else ("", " open")
        body.append(f'<details class="page{ok}" id="p{p.no}"{opened}>\n<summary><span class="no">{p.no}</span> <span class="label">{title}</span> '
                    f'<span class="id">{esc(p.id)}　{file}</span> {b}</summary>\n<div class="body"><div class="stage"><img src="slides/slide-{p.no:02d}.png?{tag}" '
                    f'width="1920" height="1080" alt="{title}">{_marks(r["findings"])}</div>\n<div class="side">{side}<h3>検査結果</h3>{_table(r["findings"])}</div>{_steps(p, r, tag)}</div>\n</details>')
    summary = f"{len(deck.pages)} ページ・OK {sum(p.ok for p in deck.pages)}・誤り {rep['errors']}・警告 {rep['warnings']}"
    parts = {"TITLE": esc(deck.title), "SUMMARY": esc(summary), "STAMP": esc(stamp), "TOC": "".join(toc),
             "DOCCHECKS": f'<section class="docchecks"><h2>全体</h2>{_table(rep["doc"])}</section>' if rep["doc"] else "", "PAGES": "\n".join(body)}
    # 差し込む文に {{…}} があっても、もう一度は置き換えない
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda m: parts[m[1]], TEMPLATE.read_text(encoding="utf-8"))


def write(deck, rep: dict, out: Path, slots: list[dict] | None = None) -> Path:
    path = out / "review.html"
    tmp = out / "review.html.tmp"
    tmp.write_text(html(deck, rep, time.strftime("%Y-%m-%d %H:%M:%S"), slots), encoding="utf-8")
    OS.replace(tmp, path)
    return path


def fingerprint(roots: list[Path], skip: Path) -> str:
    """資料とテイストのファイルの名前・大きさ・時刻。出力のフォルダ（資料の中の out/ も）と隠しファイルは見ない。"""
    h = hashlib.sha256()
    for root in roots:
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root)
            if rel.parts[0] == "out" or any(x.startswith(".") or x in ("logs", "history") for x in rel.parts) or p.is_relative_to(skip):
                continue
            try:
                if p.is_file():
                    st = p.stat()
                    h.update(f"{rel}|{st.st_size}|{st.st_mtime_ns}\n".encode())
            except OSError:
                pass            # 保存の入れ替えの途中
    return h.hexdigest()


def watch(make, roots, skip: Path, *, stop=lambda: False, poll: float = POLL, settle: float = SETTLE) -> int:
    """make() を、中身が変わるたびに呼ぶ。roots() は見るフォルダの列。最後の終了コードを返す。"""
    last, rc = None, 0
    try:
        while not stop():
            now = fingerprint(roots(), skip)
            if now != last:
                time.sleep(settle)
                again = fingerprint(roots(), skip)
                if again != now:
                    continue           # まだ保存の途中
                last = now
                rc = make()
                continue
            time.sleep(poll)
    except KeyboardInterrupt:
        pass
    return rc

"""open-slide のデッキの検査（`slide.py open-slide-check`・docs/adr/0065）。

速い試験は、open-slide の 1 ページ表示の属性を持つ静的なページを使い捨てのローカルサーバで返し、本物の Chrome で測る。
`QUICK_SLIDE_OPEN_SLIDE_E2E=1` のときだけ、本物の open-slide の作業場所を作って通す（ネットワークと Node が要る）。
"""
import contextlib
import errno
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import ROOT, check, snapshot_all, tmp
import isolated
sys.path.insert(0, str(ROOT / "tests" / "live"))
from watch import descendants, process_table  # noqa: E402
from slidecore import open_slide_check as C
from slidecore import open_slide_workspace as W
from slidecore import oscompat as OS
from slidecore import places as PL

SLIDE = ROOT / "skills" / "quick-slide" / "scripts" / "slide.py"
BASE_STYLE = "position:absolute;font-family:sans-serif;font-size:40px;line-height:1.5;color:#111;white-space:nowrap;"


def text(body, x=100, y=100, style=""):
    return f'<div style="{BASE_STYLE}left:{x}px;top:{y}px;{style}">{body}</div>'


CLEAN = text("きれいなページの見出し", style="font-size:64px") + text("本文は読める大きさと色", y=300)


def preview(body, no, total, state="ready"):
    inner = (f'<div data-osd-canvas style="position:absolute;left:0;top:0;width:1920px;height:1080px;overflow:hidden;background:#fff">{body}</div>'
             if state == "ready" else f"<pre data-osd-preview-error>{body}</pre>")
    attrs = f'data-osd-preview="{state}"' + (f' data-osd-preview-page="{no}" data-osd-preview-total="{total}"' if total else "")
    return f'<!doctype html><meta charset="utf-8"><body style="margin:0"><div {attrs}>{inner}</div>'


class Site:
    """{デッキの id: [ページの中身]}。中身が ("error", 文) はその頁の描画の失敗、None は何も出ないページ。"""

    def __init__(self, decks, workspace: Path | None = None, token="試験の印"):
        self.seen = []
        site = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                path = urllib.parse.unquote(url.path)
                m = re.fullmatch(r"/s/([^/]+)/preview", path)
                if m:
                    site.seen.append(self.path)
                    pages = decks.get(m.group(1))
                    no = int(urllib.parse.parse_qs(url.query)["p"][0])
                    if pages is None:
                        return self.reply(preview("資料がありません", no, 0, "error"))
                    page = pages[no - 1]
                    if page is None:
                        return self.reply("<p>まだ描けていない</p>")
                    if isinstance(page, tuple) and page[0] == "missing":      # 本物と同じく、総数を返さない
                        return self.reply(preview(page[1], no, 0, "error"))
                    if isinstance(page, tuple):
                        return self.reply(preview(page[1], no, len(pages), "error"))
                    return self.reply(preview(page, no, len(pages)))
                if path.startswith("/@fs/") and workspace:
                    return self.reply(json.dumps({"token": token}))
                self.reply("<p>open-slide</p>")

            def reply(self, body):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        if workspace:
            record = workspace / "node_modules" / ".open-slide" / "server.json"
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_text(json.dumps({"port": self.server.server_address[1], "pid": os.getpid(), "token": token,
                                          "url": self.url + "/"}), encoding="utf-8")


@contextlib.contextmanager
def site(decks, **kw):
    s = Site(decks, **kw)
    threading.Thread(target=s.server.serve_forever, daemon=True).start()
    try:
        yield s
    finally:
        s.server.shutdown()
        s.server.server_close()


def run(*args, home=None, ok=0, **env):
    home = home or tmp()
    r = subprocess.run([sys.executable, str(SLIDE), "open-slide-check", *map(str, args)],
                       env={**os.environ, "QUICK_SLIDE_HOME": str(home), **env}, stdin=subprocess.DEVNULL, capture_output=True,
                       encoding="utf-8", timeout=300)
    check(r.returncode == ok, f"rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    return r.stdout if ok == 0 else r.stderr


def png_dir(out: str) -> Path:
    return Path(out.strip().splitlines()[-1].split(": ", 1)[1])


def page_lines(out: str, no: int) -> list[str]:
    return [ln[len(f"p{no}: "):] for ln in out.splitlines() if ln.startswith(f"p{no}: ")]


def only_line(out: str, part: str) -> None:
    lines = out.strip().splitlines()
    check(len(lines) == 1 and lines[0].startswith("測れなかった: ") and part in lines[0], out)


# 1 ページに 1 つの崩し。(ページの中身, 出るはずの種類)
BROKEN = [
    (f'<div style="position:absolute;left:100px;top:100px;width:200px;height:60px;overflow:hidden">{text("箱より長い一行の文章です", 0, 0)}</div>', "字が切れている"),
    (text("舞台の外へ出ていく長い一行", x=1760), "はみ出し"),
    (text("重なる片方の文", y=200) + text("重なるもう片方", x=130, y=205), "字の重なり"),
    (text("二十ピクセルの小さな注記", style="font-size:20px"), "小さい字"),
    (text("地に近い色の薄い文章", style="color:#d8d8d8"), "薄い字"),
    (text("地と同じ色で見えない文章", style="color:#ffffff"), "字が見えない"),
    (text("箱の下に隠れている文章") + '<div style="position:absolute;left:80px;top:80px;width:800px;height:120px;background:#2a4"></div>', "字が見えない"),
]


def t_each_broken_page():
    """崩したページは、それぞれの種類だけが出て、きれいなページは 0 件。全ページの PNG が残る"""
    decks = {"deck": [CLEAN, *(body for body, _ in BROKEN)]}
    with site(decks) as s:
        out = run("deck", "--url", s.url + "/")
    check(not page_lines(out, 1), out)
    for no, (_, kind) in enumerate(BROKEN, 2):
        lines = page_lines(out, no)
        check(lines and all(ln.startswith(kind + "「") for ln in lines), f"p{no} {kind}: {lines}")
    total = len(BROKEN) + 1
    check(f"{total} ページ・指摘 " in out, out)
    check(sorted(p.name for p in png_dir(out).iterdir()) == [f"p{n:02}.png" for n in range(1, total + 1)], str(list(png_dir(out).iterdir())))


def measured(pages: list) -> list[list[str]]:
    """静的なページの並びを流し、ページごとの指摘を返す。"""
    with site({"deck": pages}) as s:
        out = run("deck", "--url", s.url)
    check(f"{len(pages)} ページ・指摘 " in out, out)
    return [page_lines(out, no) for no in range(1, len(pages) + 1)]


def box(style, inner="", attrs=""):
    return f'<div {attrs} style="position:absolute;{style}">{inner}</div>'


def stage_svg(inner, style="left:0;top:0;width:1920px;height:1080px"):
    return f'<svg style="position:absolute;{style}">{inner}</svg>'


def kinds(lines: list[str]) -> list[str]:
    return [ln.split("(x")[0] for ln in lines]


def t_text_near_the_edge():
    """字が端から 40px より外にあれば出す。内側・data-bleed-ok は出さない。舞台の外へ出た字は、はみ出しだけ"""
    right = lambda px, attrs="": f'<div {attrs} style="{BASE_STYLE}right:{px}px;top:500px">右の段の見出し</div>'   # noqa: E731
    both = f'<div style="{BASE_STYLE}left:1760px;top:400px">外へ出る長い一行の文<br><span style="position:relative;left:-1700px">端に寄る行</span></div>'
    near, inside, free, parent, out, block = measured([
        right(20), right(40), right(20, "data-bleed-ok"), box("left:0;top:0;width:1920px;height:1080px", right(20), "data-bleed-ok"),
        text("舞台の外へ出ていく長い一行", x=1760, style="").replace("<div ", "<div data-bleed-ok ", 1), both])
    check(len(near) == 1 and near[0].startswith("端の余白「右の段の見出し」(x") and "data-bleed-ok" in near[0], str(near))
    check(not inside and not free and not parent, str((inside, free, parent)))
    for lines in (out, block):
        check(len(lines) == 1 and lines[0].startswith("はみ出し「"), str(lines))


def t_edge_margin_allows_one_px():
    """端の余白のずれは 1px まで出さない（字面の左端を 1px ずつ寄せ、出る最小の値が 2px）"""
    got = measured([text("左端の字", x=x) for x in range(30, 46)])
    shown = [int(re.search(r"より外へ (\d+)px", lines[0]).group(1)) for lines in got if lines]
    check(shown and not got[-1] and shown == list(range(shown[0], 1, -1)), str(got))


def t_figures_off_stage():
    """舞台の外へ出た罫線・塗り・SVG の形は「はみ出し」。要素ごとに 1 件で、data-bleed-ok は出さない"""
    rule = lambda attrs="", left=1700: box(f"left:{left}px;top:600px;width:360px;height:100px;border-top:8px solid #222", attrs=attrs)   # noqa: E731
    pages = [rule(), rule("data-bleed-ok"), box("left:0;top:0;width:1px;height:1px", rule(), "data-bleed-ok"),
             rule() + rule(left=-60), box("left:1800px;top:-40px;width:200px;height:200px;background:#c33;border-radius:50%"),
             rule(left=1561), rule(left=1562),
             stage_svg('<line x1="1500" y1="300" x2="2000" y2="300" stroke="#222" stroke-width="5"/>'),
             stage_svg('<line x1="100" y1="1078" x2="900" y2="1078" stroke="#222" stroke-width="10"/>'),
             stage_svg('<rect x="-30" y="500" width="100" height="50"/><path d="M1900 700 h50 v20 h-50z"/>'),
             stage_svg('<g data-bleed-ok><rect x="-30" y="500" width="100" height="50"/></g>'),
             '<svg viewBox="0 0 960 540" style="position:absolute;left:0;top:0;width:1920px;height:1080px">'
             '<line x1="100" y1="538" x2="500" y2="538" stroke="#222" stroke-width="10"/></svg>',
             stage_svg('<path d="M1800 540 H2000" fill="none" stroke="#222" stroke-width="6"/>')]
    one, ok, parent, two, corner, within, over, line, stroke, shapes, svg_ok, scaled, path = measured(pages)
    check(kinds(one) == ["はみ出し「罫線 div」"] and "1920×1080 の外へ 140px" in one[0] and "data-bleed-ok" in one[0], str(one))
    check(not ok and not parent and not svg_ok, str((ok, parent, svg_ok)))
    check(kinds(two) == ["はみ出し「罫線 div」"] * 2, str(two))
    check(kinds(corner) == ["はみ出し「塗り div」"], str(corner))
    check(not within and len(over) == 1 and "外へ 2px" in over[0], str((within, over)))   # 右端 1921px は出さず、1922px は出す
    check(kinds(line) == ["はみ出し「線 line」"] and "外へ 80px" in line[0], str(line))
    check(len(stroke) == 1 and "外へ 3px" in stroke[0], str(stroke))                     # 線の太さも数える
    check(len(scaled) == 1 and "外へ 6px" in scaled[0], str(scaled))                     # viewBox で拡大した線
    check(kinds(path) == ["はみ出し「図形 path」"] and "外へ 80px" in path[0], str(path))
    check(sorted(kinds(shapes)) == ["はみ出し「図形 path」", "はみ出し「図形 rect」"], str(shapes))


def t_figures_left_alone():
    """背景・見えない物・途中の箱で隠れた部分・回した図形などは出さない。画面いっぱいの箱の切れは無いものとする"""
    wide = "left:1700px;top:600px;width:360px;height:100px;"
    full = "left:0;top:0;width:1920px;height:1080px;overflow:hidden"
    quiet = [
        box("left:-100px;top:-100px;width:2200px;height:1300px;background:#eee"),                 # 全面の背景
        stage_svg('<rect x="-10" y="-10" width="1940" height="1100" fill="#eee"/>'),
        box(wide),                                                                              # 何も描かない箱
        box(wide + "background:oklch(0.5 0.1 200 / 0);border-top:8px solid transparent"),
        box(wide + "border-top:8px solid #222;opacity:0"),
        box(wide + "border-top:8px solid #222;visibility:hidden"),
        box("left:1500px;top:580px;width:300px;height:200px;overflow:hidden", box("left:200px;top:20px;width:360px;height:100px;border-top:8px solid #222")),
        stage_svg('<line x1="0" y1="10" x2="900" y2="10" stroke="#222" stroke-width="5"/>', "left:1400px;top:600px;width:300px;height:40px"),
        box(wide + "border-top:8px solid #222;transform:rotate(3deg)"),
        box(wide + "background:#c33;clip-path:inset(0 300px 0 0)"),
        f'<img alt="" style="position:absolute;{wide}background:#c33" src="data:image/gif;base64,R0lGODlhAQABAIAAAP///wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==">',
        stage_svg('<rect x="1900" y="10" width="100" height="10" fill="none"/>'),
        stage_svg('<path d="M0 540 H1920" fill="none" stroke="#222" stroke-width="6"/>'),     # 端から端までの線
        stage_svg('<polyline points="0,540 960,400 1920,540" fill="none" stroke="#222" stroke-width="6"/>'),
    ]
    got = measured([*quiet, box(full, box(wide + "border-top:8px solid #222"))])
    for no, lines in enumerate(got[:-1], 1):
        check(not lines, f"p{no}: {lines}")
    check(kinds(got[-1]) == ["はみ出し「罫線 div」"], str(got[-1]))


def t_stroke_of_paths():
    """path・折れ線の太さは、実際に描かれる所まで測る。端から端の横線は出さず、太さ・とがった角・丸い端だけが外へ出る分は出す"""
    line = lambda tag, more: stage_svg(f'<{tag} fill="none" stroke="#222" {more}/>')   # noqa: E731
    quiet = [line("path", 'd="M0 540 H1920" stroke-width="40"'), line("polyline", 'points="0,540 960,400 1920,540" stroke-width="6"')]
    loud = [(line("path", 'd="M1910 200 V600" stroke-width="40"'), "path", 10),
            (line("path", 'd="M100 100 H300 M1910 200 V600" stroke-width="40"'), "path", 10),      # 2 つに分かれた path
            (line("line", 'x1="1700" y1="300" x2="1900" y2="500" stroke-width="60" stroke-linecap="round"'), "line", 10),
            (line("line", 'x1="1500" y1="300" x2="2000" y2="300" stroke-width="1"'), "line", 80),     # 細い線
            (line("path", 'd="M1500 300 H2000" stroke-width="0.8"'), "path", 80)]
    sharp = line("polyline", 'points="1500,400 1900,500 1500,600" stroke-width="20" stroke-miterlimit="10"')
    got = measured([*quiet, *(body for body, _, _ in loud), sharp])
    # とがった角の先は、計算上は約 21px 外。先が細いので、画素で測る値には幅がある
    tip = got.pop()
    check(len(tip) == 1 and 19 <= int(re.search(r"外へ (\d+)px", tip[0]).group(1)) <= 22, str(tip))
    check(not any(got[:2]), str(got[:2]))
    for lines, (_, tag, px) in zip(got[2:], loud):
        name = "線" if tag == "line" else "図形"
        check(len(lines) == 1 and lines[0].startswith(f"はみ出し「{name} {tag}」") and f"外へ {px}px" in lines[0], f"{tag} {px}: {lines}")


def t_nested_viewports():
    """入れ子の <svg> と foreignObject の枠で隠れた図形は出さない。枠ごと舞台の外なら出す"""
    bar = '<rect width="300" height="100" fill="#222"/>'
    inner = lambda x, more="": f'<svg x="{x}" y="100" width="100" height="100" {more}>{bar}</svg>'   # noqa: E731
    html = '<div style="width:400px;height:50px;background:#222"></div>'
    frame = lambda x: f'<foreignObject x="{x}" y="100" width="100" height="100">{html}</foreignObject>'   # noqa: E731
    zoomed = ('<svg viewBox="0 0 960 540" style="position:absolute;left:0;top:0;width:1920px;height:1080px">'
              f'{inner(800)}</svg>')
    *hidden, outside, framed = measured([
        stage_svg(inner(1700)), zoomed, stage_svg(f'<g transform="translate(1000 0)">{inner(700)}</g>'),
        stage_svg(inner(700, 'transform="translate(1000 0)"')), stage_svg(frame(1700)),
        stage_svg(inner(1900)), stage_svg(frame(1850))])
    check(not any(hidden), str(hidden))
    check(kinds(outside) == ["はみ出し「図形 rect」"] and "外へ 80px" in outside[0], str(outside))
    check(kinds(framed) == ["はみ出し「塗り div」"] and "外へ 30px" in framed[0], str(framed))


def t_round_backing():
    """円や角丸の地は、実際に塗った中の字だけを隠れた扱いにする（外接矩形の角の字は、線が通れば出す）"""
    rule = lambda y: stage_svg(f'<line x1="100" y1="{y}" x2="1000" y2="{y}" stroke="#888" stroke-width="4"/>')   # noqa: E731
    dot = '<circle cx="500" cy="500" r="30" fill="#135"/><text x="500" y="510" font-size="30" text-anchor="middle" fill="#fff">12</text>'
    circle = '<circle cx="500" cy="500" r="100" fill="#eee"/><text x="402" y="436" font-size="30">角</text>'
    round_box = box("left:400px;top:400px;width:200px;height:200px;border-radius:50%;background:#eee")
    pill = box("left:280px;top:470px;width:400px;height:60px;border-radius:30px;background:#eee;font-size:30px;line-height:60px;text-align:center", "丸い札の字")
    number, inside, corner, box_corner = measured([
        stage_svg('<line x1="100" y1="500" x2="1000" y2="500" stroke="#888" stroke-width="5"/>' + dot),
        rule(500) + pill,
        stage_svg('<line x1="100" y1="425" x2="1000" y2="425" stroke="#888" stroke-width="4"/>' + circle),
        rule(425) + round_box + text("角", x=402, y=405, style="font-size:30px")])
    crossed = lambda lines: [ln for ln in lines if ln.startswith("線が字を通る「")]   # noqa: E731
    check(not crossed(number) and not crossed(inside), str((number, inside)))
    check(crossed(corner) and crossed(box_corner), str((corner, box_corner)))


def t_beyond_the_measured_band():
    """舞台の外 500px より先にだけ描かれる破線・別の部分の線も出す。先が破線の切れ目だけなら出さない"""
    path = lambda d, more="": stage_svg(f'<path d="{d}" fill="none" stroke="#222" stroke-width="6" {more}/>')   # noqa: E731
    dashed, parts, gap = measured([path("M1000 300 H4000", 'stroke-dasharray="500 2000 500"'), path("M3000 300 H3200 M100 500 H400"),
                                   path("M1000 300 H4000", 'stroke-dasharray="500 5000"')])
    for lines in (dashed, parts):
        check(kinds(lines) == ["はみ出し「図形 path」"] and "外へ 500px 以上" in lines[0], str(lines))
    check(not gap, str(gap))


def t_stroke_of_a_full_stage_shape():
    """舞台を覆う塗りは背景でも、その枠線が外へ 1px を超えて出れば出す"""
    rect = lambda w: stage_svg(f'<rect x="0" y="0" width="1920" height="1080" fill="#eee" stroke="#222" stroke-width="{w}"/>')   # noqa: E731
    shape = stage_svg('<path d="M0 0H1920V1080H0Z" fill="#eee" stroke="#222" stroke-width="40"/>')
    thick, thin, path = measured([rect(40), rect(2), shape])
    check(kinds(thick) == ["はみ出し「図形 rect」"] and "外へ 20px" in thick[0], str(thick))
    check(not thin, str(thin))
    check(kinds(path) == ["はみ出し「図形 path」"] and "外へ 20px" in path[0], str(path))


def t_line_hidden_by_a_box_off_stage():
    """舞台の外の箱に完全に隠れた線は、字を通る線にしない"""
    line = stage_svg('<line x1="100" y1="530" x2="1000" y2="530" stroke="#888" stroke-width="5"/>', "left:{}px;top:0;width:1920px;height:1080px")
    words = text("時間軸の説明の文章です", x=200, y=500)
    hidden = box("left:2000px;top:0;width:10px;height:10px;overflow:hidden", line.format(-2000)) + words
    hid, shown = measured([hidden, line.format(0) + words])
    check(not hid, str(hid))
    check(len(shown) == 1 and shown[0].startswith("線が字を通る「"), str(shown))


def t_backing_with_a_hole():
    """穴のある地は、線が穴を通れば出す。線の通らない穴なら出さない"""
    line = '<line x1="100" y1="500" x2="1000" y2="500" stroke="#888" stroke-width="5"/>'
    plate = lambda y: f'<path fill="#fff" fill-rule="evenodd" d="M280 460H560V545H280Z M348 {y}h8v12h-8Z"/>'   # noqa: E731
    words = '<text x="300" y="515" font-size="40">説明の文章</text>'
    through, clear = measured([stage_svg(line + plate(494) + words), stage_svg(line + plate(465) + words)])
    check(len(through) == 1 and through[0].startswith("線が字を通る「"), str(through))
    check(not clear, str(clear))


def t_hidden_text_near_the_edge():
    """入れ子の枠で完全に隠れた字は、端の余白に数えない。枠の中に見えていれば出す"""
    frame = lambda x, at: stage_svg(f'<svg x="{x}" y="100" width="100" height="100"><text x="{at}" y="60" font-size="30">端</text></svg>')   # noqa: E731
    hidden, shown = measured([frame(1700, 185), frame(1820, 65)])
    check(not any(ln.startswith("端の余白") for ln in hidden), str(hidden))     # 「字が見えない」は、前からある別の判定
    check(len(shown) == 1 and shown[0].startswith("端の余白「端」"), str(shown))


def t_hidden_parts_and_plates():
    """入れ子の枠で隠れた字に線の指摘を出さない。帯より先の塗りは出し、帯の外の枠に触れない斜線は出さない。地は 2 枚にまたがってもよい"""
    line = lambda y: stage_svg(f'<line x1="100" y1="{y}" x2="1000" y2="{y}" stroke="#888" stroke-width="5"/>')   # noqa: E731
    hidden_text = stage_svg('<svg x="200" y="100" width="50" height="100"><text x="100" y="60" font-size="30">隠れた字</text></svg>')
    plate = lambda x, w: f'<rect x="{x}" y="460" width="{w}" height="80" fill="#fff"/>'   # noqa: E731
    far_frame = box("left:3000px;top:0;width:100px;height:100px;overflow:hidden",
                    stage_svg('<line x1="1500" y1="0" x2="3200" y2="1000" stroke="#222" stroke-width="4"/>', "left:-3000px;top:0;width:3200px;height:1080px"))
    hid, fill, plates, far = measured([
        line(150) + hidden_text,
        stage_svg('<path d="M100 100h50v50h-50Z M3000 100h200v100h-200Z" fill="#222"/>'),
        stage_svg('<line x1="100" y1="500" x2="1000" y2="500" stroke="#888" stroke-width="5"/>' + plate(280, 80) + plate(360, 200)
                  + '<text x="300" y="515" font-size="40">説明の文章</text>'),
        far_frame])
    crossed = [ln for ln in hid + plates if ln.startswith("線が字を通る「")]
    check(not crossed, str(crossed))
    check(kinds(fill) == ["はみ出し「図形 path」"] and "外へ 500px 以上" in fill[0], str(fill))
    check(not far, str(far))


def t_line_over_text():
    """細い直線が字の中を通れば出す。字の外・自分の下線・線より上の不透明な地に載る字は出さない"""
    words = lambda style="": text("時間軸の説明の文章です", x=200, y=500, style=style)   # noqa: E731 - 字面は y≈510〜550
    line = lambda y: stage_svg(f'<line x1="100" y1="{y}" x2="1000" y2="{y}" stroke="#888" stroke-width="5"/>')   # noqa: E731
    svg, border, upright, above, own, on_top, under, thick = measured([
        line(530) + words(), words() + box("left:100px;top:528px;width:900px;border-top:4px solid #888"),
        words() + box("left:330px;top:400px;height:300px;border-left:4px solid #888"), line(470) + words(),
        words("border-bottom:4px solid #888"), line(530) + words("background:#fff"), words("background:#fff") + line(530),
        words() + box("left:100px;top:520px;width:900px;border-top:20px solid #eee")])
    for lines, name in ((svg, "線 line"), (border, "罫線 div"), (upright, "罫線 div")):
        check(len(lines) == 1 and lines[0].startswith("線が字を通る「時間軸の説明の文章です」") and f"{name} が字の上を通る" in lines[0], str(lines))
    check(not above and not own and not on_top, str((above, own, on_top)))
    check(any(ln.startswith("線が字を通る「") for ln in under), str(under))
    check(not any(ln.startswith("線が字を通る「") for ln in thick), str(thick))


def t_line_hidden_under_a_backing():
    """字の地が兄弟の図形でも、線より上にあれば出さない。半透明の地と、線より下の地は出す"""
    line = '<line x1="100" y1="500" x2="1000" y2="500" stroke="#888" stroke-width="5"/>'
    words = '<text x="300" y="515" font-size="40">説明の文章</text>'
    plate = lambda more="": f'<rect x="280" y="460" width="260" height="80" fill="#fff" {more}/>'   # noqa: E731
    dot = '<circle cx="500" cy="500" r="30" fill="#135"/><text x="489" y="515" font-size="40" fill="#fff">1</text>'
    sibling = stage_svg(line) + box("left:280px;top:460px;width:260px;height:80px;background:#fff") + text("説明の文章", x=300, y=470)
    *hidden, faint, below = measured([stage_svg(line + plate() + words), stage_svg(line + dot), sibling,
                                      stage_svg(line + plate('fill-opacity="0.3"') + words), stage_svg(plate() + line + words)])
    crossed = lambda lines: [ln for ln in lines if ln.startswith("線が字を通る「")]   # noqa: E731
    check(not any(map(crossed, hidden)), str(hidden))
    check(crossed(faint) and crossed(below), str((faint, below)))


def t_five_and_the_rest():
    """同じ種類が 1 ページに 6 件以上あれば、5 件と残りの件数にする"""
    body = "".join(text(f"小さい字の {i} 行目", y=60 + i * 90, style="font-size:18px") for i in range(8))
    with site({"deck": [body]}) as s:
        out = run("deck", "--url", s.url)
    lines = page_lines(out, 1)
    check(len(lines) == 6 and sum(ln.startswith("小さい字「") for ln in lines) == 5 and lines[-1] == "小さい字 ほか 3 件", out)
    check("指摘 8 件" in out, out)


def t_size_boundary():
    """22px の判定は、実効の大きさを小数第 2 位に丸めてから。表示も同じ値"""
    pages = [text("境界の字の大きさ", style=f"font-size:{px}px") for px in ("22", "21.996", "21.99", "21.96")]
    pages.append(text("縮めて小さくなる字", style="font-size:44px;transform:scale(0.45);transform-origin:0 0"))
    with site({"deck": pages}) as s:
        out = run("deck", "--url", s.url)
    check(not page_lines(out, 1) and not page_lines(out, 2), out)
    for no, shown in ((3, "21.99px"), (4, "21.96px"), (5, "19.8px")):
        check(len(page_lines(out, no)) == 1 and f" {shown}（22px 以上にする）" in page_lines(out, no)[0], out)


def t_motion_is_settled():
    """現れる動きは終わりの形で測り、点滅し続ける字は 2 回流して同じ結果になる"""
    appear = ('<style>@keyframes in{from{opacity:0;transform:translateX(1900px)}to{opacity:1;transform:none}}</style>'
              + text("遅れて現れる見出し", style="animation:in 30s 30s both") + text("移り変わる本文", y=300, style="animation:in 60s both"))
    blink = ('<style>@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}</style>'
             + text("点滅し続ける注記", style="animation:blink .2s infinite") + text("小さい字の注記", y=300, style="font-size:20px"))
    with site({"deck": [appear, blink]}) as s:
        first, second = run("deck", "--url", s.url), run("deck", "--url", s.url)
    strip = lambda out: out.split("PNG")[0]   # noqa: E731
    check(not page_lines(first, 1) and len(page_lines(first, 2)) == 1 and page_lines(first, 2)[0].startswith("小さい字「"), first)
    check(strip(first) == strip(second), first + second)


def t_partial_failure():
    """一部のページが測れなければ、残りを続けて「未完了」と出す。総数が分からなければ 1 行だけ"""
    with site({"deck": [("error", "このページは描けない"), CLEAN, None], "bad": [("error", "全部だめ"), ("error", "これも")]}) as s:
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            old = C.OPEN_TIMEOUT, os.environ.get("QUICK_SLIDE_HOME")
            C.OPEN_TIMEOUT, os.environ["QUICK_SLIDE_HOME"] = 3, str(tmp())
            try:
                check(C.main(["deck", "--url", s.url]) == 0, "rc")
            finally:
                C.OPEN_TIMEOUT, os.environ["QUICK_SLIDE_HOME"] = old[0], old[1] or ""
        out = buf.getvalue()
        check(page_lines(out, 1) == ["測れなかった: このページは描けない"], out)
        check(page_lines(out, 3)[0].startswith("測れなかった: ") and not page_lines(out, 2), out)
        check("3 ページ中、測れた 1・測れなかった 2・指摘 0 件。全ページの検査は未完了です。" in out, out)
        check([p.name for p in png_dir(out).iterdir()] == ["p02.png"], out)
        home = tmp()
        only_line(run("bad", "--url", s.url, home=home), "全部だめ")
        check(not list((home / "open-slide-check").iterdir()), "空のフォルダが残った")


@contextlib.contextmanager
def timeouts(pages: dict):
    """打ち切りの時間を変えて流す。終わったら戻す。(偽の画面, 検査を 1 回流して出力を返す関数) を返す。"""
    saved = {k: getattr(C, k) for k in ("OPEN_TIMEOUT", "PAGE_TIMEOUT", "SPARE_TIMEOUT")}
    home = os.environ.get("QUICK_SLIDE_HOME")
    os.environ["QUICK_SLIDE_HOME"] = str(tmp())
    try:
        with site(pages) as s:
            def said(*argv):
                with contextlib.redirect_stdout(io.StringIO()) as buf:
                    check(C.main([*argv, "--url", s.url]) == 0, "rc")
                return buf.getvalue()

            yield said
    finally:
        for k, v in saved.items():
            setattr(C, k, v)
        os.environ["QUICK_SLIDE_HOME"] = home or ""


def muted(said) -> None:
    """node が黙っている間に打ち切る（node の上限より先）。"""
    C.OPEN_TIMEOUT, C.PAGE_TIMEOUT, C.SPARE_TIMEOUT = 60, 30, -24
    only_line(said("mute"), "時間内に応答がありません")


def t_timeouts():
    """1 ページの上限と、測る処理が黙ったときの打ち切りは、どちらも測れなかったで終わる"""
    with timeouts({"deck": [CLEAN, "<script>for(;;){}</script>", CLEAN], "mute": [None]}) as said:
        C.OPEN_TIMEOUT, C.PAGE_TIMEOUT = 30, 8
        out = said("deck")
        check(page_lines(out, 2) == ["測れなかった: 時間内に測り終わりません"] and "測れた 2・測れなかった 1" in out, out)
        muted(said)


def t_timeouts_leave_no_chrome():
    """黙った測る処理を打ち切ったあと、起こした node と Chrome が残らない"""
    if os.name == "nt":
        isolated.skip("Windows は、起こした Chrome を数えられない")
    with timeouts({"mute": [None]}) as said:
        started, chrome = [], set()
        real = OS.popen_group

        def spy(*a, **k):
            proc = real(*a, **k)
            started.append(proc.pid)
            watch = threading.Timer(4, lambda: chrome.update(descendants(proc.pid)))
            watch.start()
            return proc

        OS.popen_group = spy
        try:
            muted(said)
        finally:
            OS.popen_group = real
        check(started and chrome, "起こした Chrome が見えない")
        deadline = time.monotonic() + 10
        while any(map(OS.pid_alive, chrome)) and time.monotonic() < deadline:
            time.sleep(0.2)
        check(not any(map(OS.pid_alive, chrome)) and not OS.pid_alive(started[0]), f"残った: {chrome}")


def t_server_from_workspace():
    """URL を省くと、作業場所の server.json の画面を使う。--workspace が既定の場所より先、--url がさらに先"""
    home, other = tmp(), tmp()
    with site({"deck": [CLEAN]}, workspace=PL.open_slide_workspace(home)) as default, site({"deck": [CLEAN]}, workspace=other) as mine:
        check("1 ページ・指摘 0 件" in run("deck", home=home), "既定の作業場所")
        check(len(default.seen) == 1 and not mine.seen, "既定の画面を使っていない")
        run("deck", "--workspace", other, home=home)
        check(len(mine.seen) == 1 and len(default.seen) == 1, "--workspace を使っていない")
        run("deck", "--workspace", other, "--url", default.url, home=home)
        check(len(default.seen) == 2 and len(mine.seen) == 1, "--url を使っていない")
    check(not (PL.open_slide_workspace(home) / "slides").exists(), "作業場所に書いた")
    check({p.name for p in (home / "open-slide").iterdir()} == {"workspace"}, "画面の置き場に書いた")


def t_cannot_measure():
    """画面が起動していない・id が無い・ブラウザが無い・URL が違う・置き場に書けないときは、理由の 1 行で rc=0"""
    only_line(run("deck"), "slide.py open-slide")
    only_line(run("deck", "--workspace", tmp()), "起動していません")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    only_line(run("deck", "--url", f"http://127.0.0.1:{port}"), "つながりません")
    only_line(run("deck", "--url", "file:///etc/hosts"), "URL")
    only_line(run("deck", "--url", "http://127.0.0.1:abc"), "")
    only_line(run("..", "--url", f"http://127.0.0.1:{port}"), "id")
    blocked = tmp() / "file"
    blocked.write_text("", encoding="utf-8")
    only_line(run("deck", "--url", f"http://127.0.0.1:{port}", "--out", blocked), "")
    with site({"deck": [CLEAN]}) as s:
        only_line(run("nothing", "--url", s.url), "資料がありません")
        only_line(run("deck", "--url", s.url, HTML_SLIDE_CHROME=str(tmp() / "none")), "Chrome")
        only_line(run("deck", "--url", s.url, HTML_SLIDE_NODE=str(tmp() / "none")), "node")
    check("usage" in run(ok=2), "引数の誤り")


def t_missing_deck_reason():
    """デッキが無いときの英語の文だけを日本語にする。画面の側で文が途中で切れる長い id（144 字以上）も日本語。ほかの文はそのまま"""
    long = "long-" * 36                                    # 180 字
    edge = "e" * 144                                       # 文が 161 字になり、切れ始める長さ
    unrelated = "このページは描けない " + "x" * 200
    decks = {name: [("missing", text)] for name, text in (
        ("gone", "Slide not found: gone"), (long, f"Slide not found: {long}"), (edge, f"Slide not found: {edge}"), ("broken", unrelated),
        ("other", "Slide not found: elsewhere"))}
    with site(decks) as s:
        said = {name: run(name, "--url", s.url).strip() for name in decks}
    check(said["gone"] == "測れなかった: そのデッキがありません（gone）", said["gone"])
    for name in (long, edge):
        check(said[name] == f"測れなかった: そのデッキがありません（{name}）", said[name])
    check(said["broken"] == f"測れなかった: {unrelated[:160]}", said["broken"])
    check(said["other"] == "測れなかった: Slide not found: elsewhere", said["other"])


def t_cut_emoji():
    """node の側が絵文字の途中で切った文も、例外にせず出す（長い id の理由・指摘の字の先頭 20 字）"""
    deck = "a" * 142 + "\U0001F600" + "b" * 30                  # 理由の 160 字目が、絵文字の片割れ
    body = text("あ" * 19 + "\U0001F600の続き", style="font-size:20px")
    with site({deck: [("missing", f"Slide not found: {deck}")], "cut": [body]}) as s:
        for name, want in ((deck, "測れなかった: Slide not found: "), ("cut", "p1: 小さい字「" + "あ" * 19)):
            r = subprocess.run([sys.executable, str(SLIDE), "open-slide-check", name, "--url", s.url],
                               env={**os.environ, "QUICK_SLIDE_HOME": str(tmp())}, stdin=subprocess.DEVNULL, capture_output=True,
                               encoding="utf-8", timeout=300)
            check(r.returncode == 0 and "Traceback" not in r.stderr and r.stdout.startswith(want), f"{r.returncode}\n{r.stdout}\n{r.stderr}")


def t_out_keeps_old_files():
    """--out の下に実行ごとの新しいフォルダを作り、先にある PNG と無関係のファイルは残す"""
    out = tmp()
    (out / "p01.png").write_bytes(b"old")
    (out / "memo.txt").write_text("残す", encoding="utf-8")
    with site({"deck": [CLEAN]}) as s:
        first, second = png_dir(run("deck", "--url", s.url, "--out", out)), png_dir(run("deck", "--url", s.url, "--out", out))
    check(first != second and first.parent == second.parent == out.resolve(), f"{first} {second}")
    check((out / "p01.png").read_bytes() == b"old" and (out / "memo.txt").read_text(encoding="utf-8") == "残す", "消した")
    check((first / "p01.png").stat().st_size > 1000 and (second / "p01.png").is_file(), "PNG が無い")


def wait_gone(pids, why):
    deadline = time.monotonic() + 12          # node が自分の時間切れ（20 秒）で終わるより先に消える
    while any(map(OS.pid_alive, pids)) and time.monotonic() < deadline:
        time.sleep(0.2)
    check(not any(map(OS.pid_alive, pids)), f"{why}: 残った {[p for p in pids if OS.pid_alive(p)]}")


def interrupted(kill):
    """固まるページを測っている最中の検査を起こし、kill(検査の Python, node の PID) で落として、控えた子孫が消えるのを見る。"""
    home, short = tmp(), Path(tempfile.mkdtemp(prefix="q", dir="/tmp"))
    try:
        with site({"deck": ["<script>for(;;){}</script>"]}) as s:     # 読み込みが終わらないので、落とすまで必ず動いている
            proc = subprocess.Popen([sys.executable, str(SLIDE), "open-slide-check", "deck", "--url", s.url],
                                    env={**os.environ, "QUICK_SLIDE_HOME": str(home), "TMPDIR": str(short)},
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    # 試験が裏で流されると SIGINT の無視を引き継ぐので、戻して起こす
                                    preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL), **OS.group_kwargs())
            found = set()
            try:
                deadline = time.monotonic() + 30
                while not s.seen and time.monotonic() < deadline:
                    time.sleep(0.1)
                check(s.seen, "ページを開かない")
                time.sleep(2)
                [node] = [p for p, parent in process_table() if parent == proc.pid]
                found = descendants(proc.pid)
                check(len(found) >= 3, f"Chrome が見えない: {found}")
                check(list((home / "open-slide-check-profiles").iterdir()), "プロファイルがデータの置き場に無い")
                check(not list(short.iterdir()), f"実行中に TMPDIR へ作った: {list(short.iterdir())}")
                kill(proc, node)
                proc.wait(timeout=30)
                wait_gone(found, "子孫")
            finally:
                if proc.poll() is None:
                    proc.kill()                                   # この試験が起こした検査
                    proc.wait()
        return home
    finally:
        shutil.rmtree(short, ignore_errors=True)


def profiles_gone(home: Path):
    folder = home / "open-slide-check-profiles"
    deadline = time.monotonic() + 15
    while any(folder.iterdir()) and time.monotonic() < deadline:
        time.sleep(0.2)
    check(not any(folder.iterdir()), f"プロファイルが残った: {list(folder.iterdir())}")


def t_parent_terminated():
    """検査の Python が SIGTERM で落ちても、node と Chrome は終わり、プロファイルは消える"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    profiles_gone(interrupted(lambda proc, node: os.kill(proc.pid, signal.SIGTERM)))


def t_parent_interrupted():
    """Ctrl-C（検査の組への SIGINT）でも、node と Chrome は終わり、プロファイルは消える"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    profiles_gone(interrupted(lambda proc, node: os.killpg(proc.pid, signal.SIGINT)))


def t_node_killed():
    """node が強制終了されても Chrome は終わり、呼んだ側がプロファイルを消す"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    profiles_gone(interrupted(lambda proc, node: os.kill(node, signal.SIGKILL)))


def t_profile_place():
    """プロファイルは一時の置き場（TMPDIR）にも --out の下にも作らず、終わったら残らない"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    home, out, short = tmp(), tmp(), Path(tempfile.mkdtemp(prefix="q", dir="/tmp"))
    try:
        with site({"deck": [CLEAN]}) as s:
            check("指摘 0 件" in run("deck", "--url", s.url, "--out", out, home=home, TMPDIR=str(short)), "測れない")
        check(not list(short.iterdir()), f"TMPDIR に残った: {list(short.iterdir())}")
        check(not list((home / "open-slide-check-profiles").iterdir()), "プロファイルが残った")
        check([p.suffix for p in out.rglob("*") if p.is_file()] == [".png"], str(list(out.rglob("*"))))
    finally:
        shutil.rmtree(short, ignore_errors=True)


FAKE_DRIVER = """
process.stdin.once("data", () => {
  const lines = [{ total: 2 }, { page: 1, found: [] }, { page: 2, found: [] }, ...(process.env.FAKE_DONE ? [{ done: true }] : [])];
  process.stdout.write(lines.map((m) => `@@ ${JSON.stringify(m)}\\n`).join(""), () => {
    if (process.env.FAKE_END === "kill") process.kill(process.pid, "SIGKILL");
    process.exit(Number(process.env.FAKE_END || 0));
  });
});
"""


def t_end_must_be_clean():
    """全ページの結果があっても、完了の知らせと終了コード 0 がそろわなければ「未完了」"""
    ends([("1", "0", True), ("", "0", False), ("1", "3", False), ("", "1", False)])


def t_killed_end_is_unfinished():
    """測る処理が強制終了されたときも「未完了」"""
    if os.name == "nt":
        isolated.skip("Windows に SIGKILL の終わり方は無い")
    ends([("", "kill", False)])


def ends(cases: list) -> None:
    """(完了の知らせ, 終わり方, 未完了でないか) の組を、偽の測る処理で確かめる。"""
    fake = tmp() / "fake.mjs"
    fake.write_text(FAKE_DRIVER, encoding="utf-8")
    old = {k: os.environ.get(k) for k in ("QUICK_SLIDE_HOME", "FAKE_DONE", "FAKE_END")}
    real = C.DRIVER
    C.DRIVER = fake
    try:
        for done, end, clean in cases:
            os.environ.update(QUICK_SLIDE_HOME=str(tmp()), FAKE_DONE=done, FAKE_END=end)
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                check(C.main(["deck", "--url", "http://127.0.0.1:1"]) == 0, "rc")
            out = buf.getvalue()
            check(("2 ページ・指摘 0 件" in out) is clean and ("未完了" in out) is not clean, f"{done!r} {end}: {out}")
    finally:
        C.DRIVER = real
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def t_stale_server_record():
    """作業場所に古い server.json だけが残っていれば、「起動していません」"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    home = tmp()

    def record(ws, port):
        f = ws / "node_modules" / ".open-slide" / "server.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"port": port, "pid": os.getpid(), "token": "前の印", "url": f"http://127.0.0.1:{port}/"}), encoding="utf-8")

    record(PL.open_slide_workspace(home), port)
    only_line(run("deck", home=home), "起動していません")
    ws = tmp()
    with site({"deck": [CLEAN]}, workspace=tmp(), token="今の印") as s:      # 同じポートに、別の画面が居る
        record(ws, s.server.server_address[1])
        only_line(run("deck", "--workspace", ws), "起動していません")
        check(not s.seen, "別の画面を測った")


def t_check_leaves_workspace_alone():
    """--workspace の検査を流す前後で、作業場所の全ファイルは内容も更新時刻も変わらない"""
    left_alone(link=False)


def t_check_leaves_workspace_links_alone():
    """作業場所のリンクも、--workspace の検査で変わらない"""
    if os.name == "nt":
        isolated.skip("Windows はリンクを作るのに権限が要る")
    left_alone(link=True)


def left_alone(link: bool) -> None:
    ws = tmp()
    (ws / "slides" / "deck").mkdir(parents=True)
    (ws / "slides" / "deck" / "index.tsx").write_text("export default [];\n", encoding="utf-8")
    (ws / "AGENTS.md").write_text("自分の案内\n", encoding="utf-8")
    if link:
        (ws / "CLAUDE.md").symlink_to("AGENTS.md")
    with site({"deck": [CLEAN]}, workspace=ws) as s:
        before = snapshot_all(ws)
        check("指摘 0 件" in run("deck", "--workspace", ws), "測れない")
        check(len(s.seen) == 1 and snapshot_all(ws) == before, "作業場所が変わった")


# プロファイルを作り、知らせを出して終わる代わりの node の処理
LEFTOVER_DRIVER = """
import fs from "node:fs";
process.stdin.once("data", (line) => {
  const job = JSON.parse(line);
  fs.mkdirSync(job.profile, { recursive: true });
  const chrome = process.env.FAKE_CHROME ? [{ chrome: Number(process.env.FAKE_CHROME) }] : [];
  const rest = process.env.FAKE_FATAL ? [{ fatal: "始められない" }] : [{ total: 1 }, { page: 1, found: [] }, { done: true }];
  process.stdout.write([...chrome, ...rest].map((m) => `@@ ${JSON.stringify(m)}\\n`).join(""), () => process.exit(0));
});
"""


@contextlib.contextmanager
def leftover_driver(**env):
    home, fake = tmp(), tmp() / "fake.mjs"
    fake.write_text(LEFTOVER_DRIVER, encoding="utf-8")
    env["QUICK_SLIDE_HOME"] = str(home)
    old = {k: os.environ.get(k) for k in env}
    real = C.DRIVER, C.STOP_TIMEOUT
    C.DRIVER, C.STOP_TIMEOUT = fake, 3
    os.environ.update(env)

    def said():
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            check(C.main(["deck", "--url", "http://127.0.0.1:1"]) == 0, "rc")
        return buf.getvalue().strip().splitlines()

    try:
        yield home / "open-slide-check-profiles", said
    finally:
        C.DRIVER, C.STOP_TIMEOUT = real
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def t_profile_cannot_be_removed():
    """プロファイルを消せなければ、最後の行で理由と場所を言う。「測れなかった」と重なっても 1 行"""
    def refuse(path, *a, **k):
        raise PermissionError(errno.EACCES, "Permission denied", str(path))

    for fatal in ("", "1"):
        with leftover_driver(FAKE_FATAL=fatal) as (folder, said):
            real = shutil.rmtree
            shutil.rmtree = refuse
            try:
                lines = said()
            finally:
                shutil.rmtree = real
            [profile] = folder.iterdir()
            want = f"片付けが終わっていません: プロファイルを消せません: 権限がない（{profile.resolve()}）"
            if fatal:
                check(lines == [f"測れなかった: 始められない {want}"], str(lines))
            else:
                check(lines[-1] == want and "指摘 0 件" in lines[-2] and "未完了" not in "".join(lines), str(lines))


def t_chrome_outlives_the_wait():
    """Chrome の PID が待ち時間を過ぎても生きていれば、消さずに言う。そのプロセスには何も送らない"""
    stand_in = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], **OS.group_kwargs())
    try:
        for fatal in ("", "1"):
            with leftover_driver(FAKE_CHROME=str(stand_in.pid), FAKE_FATAL=fatal) as (folder, said):
                lines = said()
                [profile] = folder.iterdir()
                want = f"片付けが終わっていません: Chrome（PID {stand_in.pid}）の終了を確認できないので、プロファイルを消していません（{profile.resolve()}）"
                check(lines[-1].endswith(want) and (len(lines) == 1) is bool(fatal), str(lines))
                check(stand_in.poll() is None, "代わりのプロセスが止まった")
    finally:
        stand_in.kill()                                   # この試験が起こしたプロセス
        stand_in.wait()


def t_no_node_no_profile():
    """node が起きなければ、プロファイルのフォルダは何もできない"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    broken, quits = tmp() / "node", tmp() / "node"
    broken.write_text("実行できない", encoding="utf-8")
    quits.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    quits.chmod(0o755)
    for node in (broken, quits):
        home = tmp()
        only_line(run("deck", "--url", "http://127.0.0.1:1", home=home, HTML_SLIDE_NODE=str(node)), "")
        check(not (home / "open-slide-check-profiles").exists(), f"{node}: フォルダができた")


REAL_BROKEN = """import type { Page } from '@open-slide/core';

const One: Page = () => (
  <div style={{ width: '100%', height: '100%', background: '#fff', color: '#111', position: 'relative' }}>
    <div style={{ position: 'absolute', left: 100, top: 100, width: 300, height: 90, overflow: 'hidden', whiteSpace: 'nowrap', fontSize: 60 }}>箱より長い一行の見出しです</div>
    <div style={{ position: 'absolute', left: 1700, top: 400, whiteSpace: 'nowrap', fontSize: 60 }}>舞台の外へ出る文</div>
    <div style={{ position: 'absolute', left: 100, top: 700, fontSize: 20 }}>小さい注記</div>
  </div>
);

const Two: Page = () => (
  <div style={{ width: '100%', height: '100%', background: '#fff', color: '#111', position: 'relative' }}>
    <div style={{ position: 'absolute', left: 100, top: 200, fontSize: 60 }}>重なる片方の文</div>
    <div style={{ position: 'absolute', left: 140, top: 210, fontSize: 60 }}>重なるもう片方</div>
    <div style={{ position: 'absolute', left: 100, top: 500, fontSize: 60, color: '#d8d8d8' }}>薄い色の文</div>
    <div style={{ position: 'absolute', left: 100, top: 800, fontSize: 60, color: '#fff' }}>見えない文</div>
  </div>
);

export default [One, Two];
"""

REAL_FIXED = """import type { Page } from '@open-slide/core';

const style = { width: '100%', height: '100%', background: '#fff', color: '#111', padding: 120, fontSize: 48, boxSizing: 'border-box' } as const;
const One: Page = () => <div style={style}>直した 1 ページ目</div>;
const Two: Page = () => <div style={style}>直した 2 ページ目</div>;

export default [One, Two];
"""


# 端・舞台の外・線。1 ページ目と 3 ページ目だけに指摘が出る
REAL_EDGE = """import type { Page } from '@open-slide/core';

const page = { width: '100%', height: '100%', background: '#fff', color: '#111', fontSize: 48, position: 'relative' } as const;
const at = (top: number) => ({ position: 'absolute', top } as const);
const rule = { ...at(600), left: 1700, width: 360, height: 100, borderTop: '8px solid #222' } as const;
const Edge: Page = () => <div style={page}><div style={{ ...at(300), right: 20 }}>端に寄る字</div><div style={rule} /></div>;
const Free: Page = () => <div style={page}><div style={{ ...at(300), right: 40 }}>内側の字</div>
  <div data-bleed-ok><div style={{ ...at(500), right: 20 }}>わざと端の字</div><div style={rule} /></div></div>;
const Line: Page = () => <div style={page}><svg width="1920" height="1080" style={{ position: 'absolute', left: 0, top: 0 }}>
  <line x1="100" y1="330" x2="900" y2="330" stroke="#888" strokeWidth="5" /></svg><div style={{ ...at(300), left: 200 }}>線が通る説明文</div></div>;

export default [Edge, Free, Line];
"""


def t_real_open_slide():
    """本物の作業場所で、崩した 2 ページの指摘が出て、直すと 0 件（QUICK_SLIDE_OPEN_SLIDE_E2E=1 のとき）"""
    if os.environ.get("QUICK_SLIDE_OPEN_SLIDE_E2E") != "1":
        isolated.skip("QUICK_SLIDE_OPEN_SLIDE_E2E=1 で、本物の open-slide を使って通す")
    home = tmp()
    env = {**os.environ, "QUICK_SLIDE_HOME": str(home)}

    def slide(*args):
        return subprocess.run([sys.executable, str(SLIDE), *args], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              encoding="utf-8", timeout=900)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    try:
        r = slide("open-slide", "--no-open", "--port", str(port))
        check(r.returncode == 0, r.stdout + r.stderr)
        ws = PL.open_slide_workspace(home)
        agents = (ws / "AGENTS.md").read_text(encoding="utf-8")
        check(agents.count(W.CHECK_NOTE) == 1 and (ws / "CLAUDE.md").is_symlink(), agents)
        deck = ws / "slides" / "check-e2e"
        deck.mkdir()
        (deck / "index.tsx").write_text(REAL_BROKEN, encoding="utf-8")
        out = run("check-e2e", home=home)
        print(out)
        kinds = {no: {ln.split("「")[0] for ln in page_lines(out, no)} for no in (1, 2)}
        check(kinds == {1: {"字が切れている", "はみ出し", "小さい字"}, 2: {"字の重なり", "薄い字", "字が見えない"}}, out)
        (deck / "index.tsx").write_text(REAL_FIXED, encoding="utf-8")
        out = run("check-e2e", home=home)
        print(out)
        check("2 ページ・指摘 0 件" in out, out)
        edge = ws / "slides" / "edge-e2e"
        edge.mkdir()
        (edge / "index.tsx").write_text(REAL_EDGE, encoding="utf-8")
        out = run("edge-e2e", home=home)
        print(out)
        kinds_edge = [sorted(ln.split("「")[0] for ln in page_lines(out, no)) for no in (1, 2, 3)]
        check(kinds_edge == [["はみ出し", "端の余白"], [], ["線が字を通る"]], out)
        out = run("no-such-deck", home=home)
        print(out)
        only_line(out, "そのデッキがありません（no-such-deck）")
    finally:
        r = slide("open-slide", "--stop")
        print(r.stdout + r.stderr)

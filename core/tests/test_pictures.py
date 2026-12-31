"""絵の層（背景・部品・場面）・fill・revise・images と、レビューの画面。本物の Codex は呼ばない（偽物の fake_codex.py）。"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from common import CLI, check, cli, deck, inspect, png, rules, tmp
from fake_drawer import FLAKY, READ_ERRORS, STUCK

from slidecore import cache as K

HERE = Path(__file__).resolve().parent
BG, WHO, DESK = "窓のある部屋", "手を伸ばす人", "木の机"
SCENE = (f'<section><img data-gen="{BG}" data-gen-role="background" data-gen-scene="部屋" data-slot="bg" alt="">'
         f'<img data-gen="{WHO}" data-gen-role="object" data-gen-scene="部屋" data-slot="person" alt="人" style="left:%dpx;top:400px;width:500px">'
         f'<img data-gen="{DESK}" data-gen-role="object" data-gen-scene="部屋" data-slot="desk" alt="机" style="left:1400px;top:600px;width:300px">'
         '<h2>場面を分けて持つ</h2></section>')


def runnable(script: Path) -> str:
    """偽物（.py）を、コマンドとして起こせる形にする（Windows は .cmd の包みを作る）。"""
    if os.name != "nt":
        return str(script)
    cmd = Path(tempfile.mkdtemp(prefix="hsn-launch-")) / f"{script.stem}.cmd"
    cmd.write_text(f'@"{sys.executable}" -X utf8 "{script}" %*\r\n', encoding="oem", newline="")
    return str(cmd)


class Studio:
    """偽物の codex で入口を流す。calls は、この回に頼んだ絵（頼んだ順）。"""

    def __init__(self):
        enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")  # noqa: E731
        self.home, self.log = tmp(), tmp() / "calls"
        (self.home / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tokens": {
            "id_token": "x", "access_token": f"{enc({'alg': 'none'})}.{enc({'exp': int(time.time()) + 5 * 86400})}.sig", "refresh_token": "r", "account_id": "a"}}), encoding="utf-8")
        self.calls = []

    def __call__(self, *args, mode="ok", ok=0, env=None):
        shutil.rmtree(self.log, ignore_errors=True)
        rc, o, e = cli(*args, ok=ok, env={"HTML_SLIDE_CODEX": runnable(HERE / "fake_codex.py"), "FAKE_CODEX_LOG": str(self.log), "FAKE_CODEX_MODE": mode,
                                          "CODEX_HOME": str(self.home), "OPENAI_API_KEY": "sk-test-should-not-pass", **(env or {})})
        self.calls = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.log.glob("*.json"))] if self.log.exists() else []
        return o + e

    def slots(self, root, *args):
        f = tmp() / "slots.json"
        self("images", root, "--json", f, *args)
        return {f"{s['page']}/{s['slot']}": s for s in json.loads(f.read_text(encoding="utf-8"))}


def t_scene():
    """場面を背景と部品に分けて描く: 背景が先・部品は背景を画風の見本に添える・ほかの部品は「入れない」と伝える・部品は透過で周りを切り落とす"""
    from PIL import Image
    st, root = Studio(), deck({"a": SCENE % 200})
    out = tmp()
    st("build", root, "--out", out, "--format", "png")
    check([c["first"] for c in st.calls][0] == BG and sorted(c["first"] for c in st.calls[1:]) == sorted([WHO, DESK]), str([c["first"] for c in st.calls]))
    bg, who = st.calls[0], next(c for c in st.calls if c["first"] == WHO)
    check(bg["refs"] == 0 and who["refs"] == 1 and "画風" in who["text"], "画風の見本を添えていない")
    check(f"- {DESK}" in who["text"] and f"- {BG}" in who["text"] and f"- {WHO}" not in who["text"], who["text"])
    check("アルファ" in who["text"] and "アルファ" not in bg["text"] and not who["api_key"], "透過の頼み方か、API キーの扱いが違う")
    s = st.slots(root)
    with Image.open(s["a/person"]["path"]) as im:
        check(im.mode == "RGBA" and 400 <= im.width <= 412 and im.getpixel((0, 0))[3] == 0 and im.getpixel((im.width // 2, im.height // 2))[3] == 255, f"{im.mode} {im.size}")
    html = (out / "deck.html").read_text(encoding="utf-8")
    check(WHO not in html.replace('alt="人"', "") and "data-gen-scene" not in html, "描く指示が配る HTML に残っている")


def t_only_the_layer():
    """変えた層だけが変わる: 部品を動かしても、見出しを直しても、テイストを替えても描き直さない。部品だけ直すと背景はそのまま"""
    st, root = Studio(), deck({"a": SCENE % 200})
    st("fill", root)
    check(len(st.calls) == 3, f"{len(st.calls)} 枚")
    page = root / "pages" / "a.html"
    page.write_text((SCENE % 700).replace("場面を分けて持つ", "見出しだけ直した").replace("width:500px", "width:300px;height:600px"), encoding="utf-8")
    for args in ((), ("--taste", "pitch")):
        said = st("fill", root, *args)
        check(not st.calls, f"描き直した: {args}")
    check("--restyle" in said, "別のテイストの絵だと知らせていない")
    before = {k: Path(s["path"]).read_bytes() for k, s in st.slots(root).items()}
    st("revise", root, "--page", "a", "--slot", "person", "--note", "右を向く")
    check([c["first"] for c in st.calls] == [WHO] and "右を向く" in st.calls[0]["text"] and st.calls[0]["refs"] == 1, str(st.calls))
    path = Path(st.slots(root)["a/person"]["path"])
    check(len(list((path.parent / "history").glob("*.png"))) == 1, "前の絵が残っていない")
    check(all(Path(s["path"]).read_bytes() == before[k] for k, s in st.slots(root).items() if k != "a/person"), "ほかの層が変わった")
    st("fill", root, "--taste", "pitch", "--restyle")
    check(len(st.calls) == 3, f"--restyle で {len(st.calls)} 枚")
    said = st("revise", root, "--page", "a", "--note", "x", ok=2)
    check("person＝部品" in said and "bg＝背景" in said, said)


def t_reuse_and_origin():
    """同じ文の部品は、ほかのページでも同じ 1 枚を使う。置いた絵・持ち込みの絵は描かない"""
    img = '<section><img data-gen="{}" data-gen-role="object" data-slot="x" alt="" style="left:900px;top:300px;width:400px"><h2>題は左にある</h2></section>'
    st = Studio()
    root = deck({"a": img.format("赤い傘"), "b": img.format("赤い傘").replace("900px", "1200px"), "c": img.format("青い傘"),
                 "d": '<section><img data-gen="黄色い傘" src="assets/own.png" alt="" width="400"><h2>持ち込みの絵</h2></section>'})
    png(root / "assets" / "own.png")
    png(root / "assets" / "gen" / "c-x.png")
    st("build", root, "--out", tmp(), "--format", "png")
    check([c["first"] for c in st.calls] == ["赤い傘"], str([c["first"] for c in st.calls]))
    s = st.slots(root)
    check(s["a/x"]["path"] == s["b/x"]["path"] and s["c/x"]["origin"] == "placed" and s["d/image1"]["origin"] == "own", str(s))
    st("revise", root, "--page", "c", "--note", "x", ok=2)


def t_scene_lead():
    """持ち込みの背景も画風の見本に添える。同じ場面の名前でも、ほかのページの絵は見本にも「入れない」にも使わない。枠の書き方が誤りのページは描かない（fill も revise も）"""
    part = '<img data-gen="{}" data-gen-role="object" data-gen-scene="部屋" data-slot="{}" alt="" style="left:1000px;top:300px;width:300px">'
    st = Studio()
    root = deck({"a": '<section><img src="assets/own.png" data-gen-role="background" data-gen-scene="部屋" alt="海">' + part.format("赤い椅子", "x") + "<h2>題は左</h2></section>",
                 "b": "<section>" + part.format("丸い机", "x") + "<h2>題は左</h2></section>",
                 "c": "<section>" + part.format("棚", "x") + part.format("時計", "x") + "<h2>題は左</h2></section>"})
    png(root / "assets" / "own.png", (235, 240, 250))
    st("fill", root, ok=2)
    by = {c["first"]: c for c in st.calls}
    check(sorted(by) == sorted(["赤い椅子", "丸い机"]) and by["赤い椅子"]["refs"] == 1 and by["丸い机"]["refs"] == 0, str([(c["first"], c["refs"]) for c in st.calls]))
    check("- 海" in by["赤い椅子"]["text"] and "丸い机" not in by["赤い椅子"]["text"], by["赤い椅子"]["text"])
    for more in (["--slot", "x"], []):
        check("書き方に誤り" in st("revise", root, "--page", "c", *more, "--note", "青くする", "--remake", ok=2) and not st.calls, "誤りのあるページを描いた")
    odd = deck({"d": "<section>" + part.format("鉢", "x").replace('"object"', '"hero"') + part.format("本", "y") + "<h2>題は左</h2></section>"})
    check("書き方に誤り" in st("revise", odd, "--page", "d", "--note", "x", ok=2) and not st.calls, "役の誤りで止まらない")
    (root / "pages" / "b.html").write_text("<section>" + part.format("別の椅子", "x") + "<h2>題は左</h2></section>", encoding="utf-8")
    st("fill", root, mode="opaque", ok=2)           # 描けない絵（1）より、書き方の誤り（2）が強い


def t_failures():
    """透過で返らなければ描き直す。描けない絵は仮の面で出して rc=1。失効は rc=4 で前の出力に触らない。--no-fill は描かない"""
    one = '<section><img data-gen="小さな舟" data-gen-role="object" alt="" style="left:900px;top:300px;width:400px"><h2>題は左にある</h2></section>'
    st = Studio()
    st("fill", deck({"a": one}), mode="opaque_first")
    check(len(st.calls) == 2, "塗った絵をやり直していない")
    root, out = deck({"a": one}), tmp()
    said = st("build", root, "--out", out, "--format", "png", mode="opaque", ok=1)
    check((out / "slides" / "slide-01.png").is_file() and "empty-slot" in said and "透過" in said, said)
    check(not list(K.area_path(K.root("slide", {}), root).glob(".try-*")), "使わない候補が残っている")
    said = st("build", root, "--out", out, "--format", "png", mode="auth", ok=4)
    check((out / "slides" / "slide-01.png").is_file(), "失効したのに前の出力を消した")
    st("build", root, "--out", out, "--format", "png", "--no-fill", ok=1)
    check(not st.calls, "--no-fill なのに描いた")
    st("fill", deck({"a": one.replace("小さな舟", "")}), ok=2)


def t_characters():
    """_characters の絵は、ページの最初の部品に参照として添える。書き方の誤りは rc=2"""
    st = Studio()
    root = deck({"a": (SCENE % 200, {"_characters": [{"name": "案内役", "image": "assets/c.png", "pose": "手を挙げる"}]})})
    png(root / "assets" / "c.png", alpha=True, color=(9, 9, 9, 255))
    st("fill", root)
    who = next(c for c in st.calls if c["first"] == WHO)
    check(who["refs"] == 2 and "案内役" in who["text"] and "手を挙げる" in who["text"], str(who))
    check(all("案内役" not in c["text"] for c in st.calls if c is not who), "ほかの絵にもキャラを描いた")
    (root / "assets" / "c.png").unlink()
    st("fill", root, ok=2)


def t_part_overlap():
    """文字の下に部品が来たら誤り（透けた所・板を敷いた所・data-overlap-ok は数えない）。背景の上の文字は誤りにしない"""
    from PIL import Image, ImageDraw
    img = '<section><img src="assets/{}.png" data-gen-role="{}" alt="人" style="left:300px;top:300px;width:600px;height:600px">{}</section>'
    text = '<p style="position:absolute;left:480px;top:580px;color:var(--bg);{}">部品の上に来た文</p>'
    pages = {"over": img.format("disc", "object", text.format("")), "corner": img.format("disc", "object", '<p style="position:absolute;left:310px;top:310px">角の空き</p>'),
             "plate": img.format("disc", "object", text.format("background:var(--ink);padding:12px")), "ok": img.format("disc", "object", text.format("").replace("<p ", "<p data-overlap-ok ")),
             "cut": img.format("disc", "object", "<p>足元が切れる</p>").replace("top:300px", "top:600px"),
             "bg": img.format("disc", "background", text.format("")), "role": img.format("disc", "hero", "<p>役の名前の誤り</p>"),
             "empty": '<section><img data-gen="人" data-gen-role="object" alt="" style="left:300px;top:300px;width:600px;height:600px">' + text.format("") + "</section>"}
    side = img.format("half", "object", '<p style="position:absolute;left:{}px;top:560px">絵の横の文</p>').replace("width:600px;height:600px", "width:900px;height:600px;object-fit:contain;object-position:left")
    pages |= {"left": side.format(400), "free": side.format(960), "front": img.format("disc", "object", '<p style="position:absolute;z-index:1;left:480px;top:580px">隠れた文</p>').replace("left:300px;top:300px", "z-index:2;left:300px;top:300px")}
    pages["ghost"] = pages["front"].replace("z-index:2;", "z-index:2;pointer-events:none;")
    pages["right"] = side.format(800).replace("object-position:left", "object-position:right 20px bottom 10px")
    pages["zero"] = img.format("disc", "object", "<p>幅の無い絵</p>").replace("width:600px", "width:0")
    root = deck(pages)
    png(root / "assets" / "half.png", (220, 225, 235), (400, 400))
    im = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((20, 20, 580, 580), fill=(20, 60, 90, 255))
    im.save(root / "assets" / "disc.png")
    rep = inspect(root)
    check({k: "part-overlap" in rules(rep, k) for k in pages} == {k: k in ("over", "left", "right") for k in pages}, str({k: rules(rep, k) for k in pages}))
    check([rules(rep, k) for k in ("corner", "plate", "ok", "bg")] == [[]] * 4, str({k: rules(rep, k) for k in pages}))
    check(rules(rep, "front") == ["hidden-text"], str(rules(rep, "front")))
    check(rules(rep, "cut", "warn") == ["part-cropped"], str(rules(rep, "cut", "warn")))
    check("slot" in rules(rep, "role") and {"empty-slot", "part-overlap"} <= set(rules(rep, "empty", "warn")), str(rep["pages"][-1]))


def t_review():
    """review.html: 全ページ・メモ・検査の結果と場所の枠・OK は畳む・メモに書いたタグは文字のまま。絵は描かない"""
    st = Studio()
    root = deck({"a": ("<section><p style='font-size:12px'>小さい字のページ</p></section>", {"_memo": "<b>ここを直す</b>{{PAGES}}", "talk": "話す文"}),
                 "b": (SCENE % 200, {"_ok": True})})
    out = tmp()
    st("review", root, "--out", out, ok=2)
    t = (out / "review.html").read_text(encoding="utf-8")
    check(not st.calls, "review で絵を描いた")
    check("&lt;b&gt;ここを直す&lt;/b&gt;{{PAGES}}" in t and "話す文" in t and t.count("<details class=\"page") == 2, "メモか台本が出ていない")
    check('class="mark lv-error"' in t and 'id="p2">' in t and "（部品）" in t and (out / "slides" / "slide-02.png").is_file(), "枠・畳み・絵の一覧が違う")


def t_broken_attach():
    """資料のフォルダの revise --attach: 途中で切れた JPEG は日本語の 1 行で止め、前の絵を控えにも写さない"""
    from PIL import Image
    st, root = Studio(), deck({"a": SCENE % 200})
    st("fill", root)
    bad = tmp() / "cut.jpg"
    Image.linear_gradient("L").resize((300, 200)).convert("RGB").save(bad)
    bad.write_bytes(bad.read_bytes()[:-2])
    path = Path(st.slots(root)["a/person"]["path"])
    said = st("revise", root, "--page", "a", "--slot", "person", "--note", "x", "--attach", bad, ok=2)
    check("画像が壊れている: cut.jpg" in said and "Traceback" not in said and not st.calls and not (path.parent / "history").exists(), said)
    st("revise", root, "--page", "a", "--slot", "person", "--note", "x", "--attach", png(tmp() / "ok.png"))
    check(len(st.calls) == 1, "正常な参考画像で描かなかった")


ONE = '<section><img data-gen="小さな舟" data-slot="x" alt="" style="left:900px;top:300px;width:400px"><h2>題は左にある</h2></section>'


def _draw(st, drawer: str, plan: str, *args, ok: int, inject: str = ""):
    """偽の描き手に plan の通りに振る舞わせて、入口を流す。(出力, 呼んだ回数)。inject は入口の前に実行する。"""
    log = tmp() / "plan"
    fake = runnable(HERE / "fake_drawer.py")
    env = {**os.environ, "PLAN": plan, "PLAN_LOG": str(log), "FAKE_CODEX_LOG": str(st.log), "CODEX_HOME": str(st.home),
           **({"SLIDE_PAINTER": fake} if drawer == "painter" else {"HTML_SLIDE_CODEX": fake})}
    entry = str(CLI)
    argv = [entry, *map(str, args)]
    code = inject + f"\nimport runpy, sys\nsys.argv = {argv!r}\nrunpy.run_path({entry!r}, run_name='__main__')\n"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env, timeout=500)
    said = (r.stdout + r.stderr).decode("utf-8", "replace")
    check(r.returncode == ok and "Traceback" not in said, f"{drawer} {plan} {args[0]}: rc={r.returncode}（{ok} のはず）\n{said}")
    return said, len(list(log.iterdir())) if log.exists() else 0


def _area(root: Path) -> Path:
    return K.area_path(K.root("slide", {}), root)


def _final(root: Path) -> list:
    return [(p.name, p.read_bytes()) for p in sorted(_area(root).glob("gen-*.png"))]


def t_broken_candidate():
    """描き手が切れた絵を返したら採用せず描き直す。描き直せなければ前の絵のまま。試行のフォルダは残らない"""
    for drawer in ("painter", "codex"):
        st, root = Studio(), deck({"a": ONE})
        said, calls = _draw(st, drawer, "cut", "fill", root, ok=1)                  # 初回: 前の絵が無い
        check(calls == 2 and not _final(root) and "壊れている" in said, f"{drawer}: {calls} {said}")
        _, calls = _draw(st, drawer, "cut,nothing", "fill", root, ok=1)
        check(calls == 2 and not _final(root), f"{drawer}: {calls}")
        _, calls = _draw(st, drawer, "cut,fail", "fill", root, ok=1)
        check(calls == 2 and not _final(root), f"{drawer}: {calls}")
        _, calls = _draw(st, drawer, "cut,good", "fill", root, ok=0)
        first = _final(root)
        check(calls == 2 and len(first) == 1 and not list(_area(root).glob(".try-*")), f"{drawer}: {calls} {first}")
        _, calls = _draw(st, drawer, "nothing", "fill", root, ok=0)                 # 使い回す（鍵に候補の場所は入らない）
        check(calls == 0 and _final(root) == first, f"{drawer}: 描き直した {calls}")
        for plan in ("cut,nothing", "cut,fail", "nothing", "fail"):
            _, calls = _draw(st, drawer, plan, "revise", root, "--page", "a", "--note", "x", "--remake", ok=1)
            check(calls == 2 and _final(root) == first and not list(_area(root).glob(".try-*")), f"{drawer} {plan}: {calls}")
        if drawer == "codex":
            logs = sorted(p.name for p in (_area(root) / "logs").iterdir())
            check(logs == sorted(first[0][0].replace(".png", ext) for ext in (".jsonl", ".stderr.txt")), str(logs))
    st, root = Studio(), deck({"a": ONE})
    _, calls = _draw(st, "painter", "good_fail,nothing", "fill", root, ok=1)     # 失敗した回の絵を、次の回が拾わない
    check(calls == 2 and not _final(root), f"{calls} {_final(root)}")


def t_stuck_candidate():
    """検査で壊れと分かった候補を消せず退けられなくても、その回の描き直しでも次の命令でも、壊れた絵は採用しない"""
    stuck = STUCK.format(core=str(HERE.parent))
    for drawer in ("painter", "codex"):
        st, root = Studio(), deck({"a": ONE})
        said, calls = _draw(st, drawer, "cut", "fill", root, ok=1, inject=stuck)
        check(calls == 2 and not _final(root) and "消せなかったので残った" in said and list(_area(root).glob(".try-*/*")), f"{drawer}: {calls} {said}")
        _, calls = _draw(st, drawer, "nothing", "fill", root, ok=1)               # 別の命令: 残った候補を拾わない
        check(calls == 2 and not _final(root), f"{drawer}: {calls} {_final(root)}")
        _, calls = _draw(st, drawer, "cut,good", "fill", root, ok=0, inject=stuck)
        first = _final(root)
        check(calls == 2 and len(first) == 1, f"{drawer}: {calls}")
        for plan in ("cut,nothing", "cut,fail"):
            _, calls = _draw(st, drawer, plan, "revise", root, "--page", "a", "--note", "x", "--remake", ok=1, inject=stuck)
            check(calls == 2 and _final(root) == first, f"{drawer} {plan}: {calls}")
        _draw(st, drawer, "nothing", "revise", root, "--page", "a", "--note", "x", "--remake", ok=1)
        check(_final(root) == first, f"{drawer}: 前の絵が替わった")


def t_unchecked_candidate():
    """検査できない絵（画素数の上限）は、残して描き直さず、前の絵を替えない。次の命令でも採用しない"""
    limit = "from PIL import Image\nImage.MAX_IMAGE_PIXELS = 100\n"
    for drawer in ("painter", "codex"):
        st, root = Studio(), deck({"a": ONE})
        said, calls = _draw(st, drawer, "good", "fill", root, ok=1, inject=limit)
        left = list(_area(root).glob(".try-*/*"))
        check(calls == 1 and not _final(root) and len(left) == 1 and "検査できない" in said and f"{left[0]}）" in said, f"{drawer}: {calls} {left} {said}")
        _draw(st, drawer, "nothing", "fill", root, ok=1)
        check(not _final(root), f"{drawer}: 残した候補を拾った")
        _draw(st, drawer, "good", "fill", root, ok=0)
        first = _final(root)
        _, calls = _draw(st, drawer, "good", "revise", root, "--page", "a", "--note", "x", "--remake", ok=1, inject=limit)
        check(calls == 1 and _final(root) == first, f"{drawer}: {calls}")


def t_unreadable_candidate():
    """1 回だけ読み出しに失敗した（I/O・ValueError）ときは、その候補を採用せず描き直す"""
    for drawer in ("painter", "codex"):
        for error in READ_ERRORS:
            st, root = Studio(), deck({"a": ONE})
            _, calls = _draw(st, drawer, "good", "fill", root, ok=0, inject=FLAKY.format(error=error))
            check(calls == 2 and len(_final(root)) == 1 and not list(_area(root).glob(".try-*")), f"{drawer} {error}: {calls}")


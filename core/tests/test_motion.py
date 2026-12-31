"""時間の指定（motion）: 段ごとの見た目・検査・発表の部品・動画（ADR 0040 §3）。"""
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import ROOT, check, cli, deck, inspect, png, rules, run_probe, tmp
import isolated
from slidecore import browser as B

STEPS = ROOT / "samples" / "decks" / "steps"
MOTION = ROOT / "skills" / "motion-slide" / "scripts" / "motion_slide.py"
FLOW = """<section data-chapter="流れ" data-term="窓口" data-times="400,400,400,400,400"><style>
.m{position:relative;flex:1}.b{position:absolute;padding:24px 40px;border:3px solid var(--rule-color)}
#a{left:0;top:100px}#b{left:640px;top:360px}#c{left:1240px;top:100px}.old{position:absolute;left:640px;top:0}#to{position:absolute;left:1240px;top:560px}
</style><h2>申請は窓口を順に通る</h2><div class="m"><div class="b" id="a" data-hl="1">申請者</div><div class="b" id="b" data-step="1" data-dim="2-3">上長</div>
<div class="b" id="c" data-step="2" data-ring="4">経理</div><p class="old" data-until="1">途中で消える文</p><p id="to" data-fly="3" data-from="#a">申請書</p>
<p style="position:absolute;left:0;top:560px"><span data-strike="4">紙で出す</span></p>
<i data-wire="1" data-from="#a" data-to="#b"></i><i data-wire="2" data-from="#b" data-to="#c"></i></div></section>"""
NUM = """<section><h2>件数は半分になった</h2><p id="a" style="font-size:var(--t-giant)"><span data-count="1">1,234.5</span>件</p><p data-step="2">前の年と比べた</p><label><input type="checkbox"> 確かめた</label>
<svg width="200" height="60"><defs><linearGradient id="g"><stop stop-color="rgb(200,0,0)"/></linearGradient></defs><rect width="200" height="60" fill="url(#g)"/></svg></section>"""


def probe(name, *args, timeout=300):
    cfg = B.core_cfg()
    r = run_probe([B.node(cfg)[0], str(ROOT / "core" / "tests" / name), *map(str, args)], env=B.child_env(cfg), timeout=timeout)
    check(r.returncode == 0, r.stderr.decode("utf-8", "replace"))
    return json.loads(r.stdout.decode("utf-8").splitlines()[-1])


def built(root, *args):
    out = tmp()
    cli("build", root, "--out", out, "--no-fill", *args, ok=0)
    return out


def t_motion_player():
    """段の見た目は、歩いても戻っても飛んでも同じ。一覧・自動再生・話す台本・音・印刷・開いた画面の検査・埋め込みの口が動く"""
    root = deck({"flow": (FLOW, {"talk": ["最初", "一", "二", "三", "四"]}), "num": NUM}, mode="motion", player={"notes": True})
    got = probe("motion_probe.mjs", built(root, "--format", "png") / "deck.html")
    check(not got["errors"] and not got["asked"], str(got))
    check(got["stops"] == 5 and all(got["same"]) and got["differ"] == 5, f"来た道で見た目が違う: {got['same']} {got['differ']}")
    check(got["counting"] != "1,234.5" and got["counted"] == "1,234.5", f"{got['counting']} → {got['counted']}")
    check(got["over"]["cards"] == 2 and got["over"]["names"] and got["overHeld"] and got["jumped"] == ["#1.2", True], str(got))
    check(got["notes"] == "二" and {"前へ", "次へ", "一覧", "自動再生", "話す台本", "音", "全画面"} <= set(got["buttons"]), str(got["buttons"]))
    check({"step", "fly"} <= set(got["sounds"]), str(got["sounds"]))
    check(got["auto"][0] >= 2 and got["auto"][1], f"自動再生が進まない: {got['auto']}")
    check(got["held"][0] and got["held"][1] > got["held"][2], f"検査のあと、自動再生が進まない: {got['held']}")
    check(got["pressed"] == ["#1.1", "#1.2"], f"ボタンを押したあと、矢印で送れない: {got['pressed']}")
    check(got["thumb"], "一覧の縮めた絵で、グラデーションが消えた")
    check(got["touch"] == [True, True], "触れる部品を押したら次へ進んだ")
    check(got["print"] == {"guide": False, "wires": 2, "wait": 1}, str(got["print"]))
    check(got["live"] == {"rules": [[], []], "at": [1, "1"]}, str(got["live"]))
    check(got["embed"][0] == ["ready", 8] and ["change", 1] in got["embed"] and got["embed"][-1][1] == 1, str(got["embed"]))


def t_motion_quiet():
    """話す台本は、書いたときだけ配る 1 枚に入る。motion のページの無い資料には、発表の部品が入らない。player の書き間違いは rc=2"""
    talk = {"talk": "社外に見せない語り"}
    plain = built(deck({"a": ("<section><h2>題が決まる</h2></section>", talk)}), "--format", "png")
    moving = built(deck({"a": ("<section><h2>題が決まる</h2></section>", {**talk, "mode": "motion"})}), "--format", "png")
    a, b = [(d / "deck.html").read_text(encoding="utf-8") for d in (plain, moving)]
    check("QSStage" not in a and "QSStage" in b and talk["talk"] not in a + b, "語りが漏れたか、部品の入り方が違う")
    for bad, word in (({"note": True}, "知らないキー"), ({"sound": 1}, "true か false"), ({"dur": 10}, "ミリ秒"), ({"bgm": "../x.mp3"}, "資料のフォルダに無い"), ({"bgm_volume": 3}, "0 から 1"), ("x", "書く")):
        check(word in cli("check", deck({"a": "<section><h2>題</h2></section>"}, player=bad), ok=2)[2], f"{bad} を通した")


def t_motion_checks():
    """途中の段だけの誤りを、段の番号を付けて言う。薄くした字は途中では数えず、最後の段でも薄ければ誤り。書き方の誤りを名指しする"""
    cover = '<section><h2>題が決まる</h2><div style="position:relative;height:300px"><p style="position:absolute;top:0;left:0" data-until="1">先に出る文</p><p style="position:absolute;top:0;left:0" data-step="{n}">あとで出る文</p></div><p data-step="3">締めの文</p></section>'
    bad = """<section data-times="100,100"><h2 data-enter="spin">題が決まる</h2><p data-step="x">一</p><p data-until="9">二</p><p data-step="3" data-until="1">三</p>
<i data-wire="1" data-from="#none" data-to="#here"></i><p id="here" data-count="2">数の無い文</p></section>"""
    rep = inspect(deck({"clash": cover.format(n=1), "swap": cover.format(n=2), "faded": '<section><h2>題が決まる</h2><p data-dim="1-">薄いまま</p></section>',
                        "passing": '<section><h2>題が決まる</h2><p data-dim="1">一度だけ薄い</p><p data-step="2">次の文</p></section>', "bad": bad}), rc=2)
    page = {p["id"]: p for p in rep["pages"]}
    err = [f for f in page["clash"]["findings"] if f["level"] == "error"]
    check([f["rule"] for f in err] == ["text-overlap"] and err[0]["detail"].startswith("1 番目の動きで") and err[0]["stop"] == 1, str(err))
    check(not rules(rep, "swap") and rules(rep, "faded") == ["low-contrast"] and not rules(rep, "passing"), str([rules(rep, k) for k in ("swap", "faded", "passing")]))
    said = " ".join(f["detail"] for f in page["bad"]["findings"] if f["rule"] == "motion")
    for word in ('data-enter="spin"', 'data-step="x"', 'data-from="#none"', "一度も見えない", "消えない", "数字が無い", "data-times が 2 個"):
        check(word in said, f"「{word}」を言わない: {said}")


def t_motion_no_title():
    """動きのページの最初の画面に見える題が無ければ注意。後から出る題・空の題も数えない。図解のページには言わない"""
    step = '<p data-step="1">次の文</p></section>'
    rep = inspect(deck({"ok": f"<section><h2>題が決まる</h2>{step}", "none": f"<section><p>題の無い文</p>{step}", "late": '<section><p>先の文</p><h2 data-step="1">後から出る題</h2></section>',
                        "gone": f'<section><h2 data-until="0">消える題</h2>{step}', "clear": f'<section><h2 style="opacity:0">見えない題</h2>{step}', "empty": f"<section><h2></h2><p>文</p>{step}", "fig": (f"<section><p>図解</p>{step}", {"mode": "html"})}, mode="motion"))
    got = {p["id"]: [(f["level"], f.get("stop")) for f in p["findings"] if f["rule"] == "no-title"] for p in rep["pages"]}
    check(got == {"ok": [], "none": [("warn", 0)], "late": [("warn", 0)], "gone": [], "clear": [("warn", 0)], "empty": [("warn", 0)], "fig": []}, str(got))


def t_motion_no_motion():
    """動きのページに止まる所が 1 つも無ければ注意（rc は 0 のまま）。図解のページには言わない"""
    still = "<section><h2>題が決まる</h2><p>止まった文</p></section>"
    rep = inspect(deck({"still": still, "bare": "<section><p>止まった文</p></section>", "css": '<section><h2>題が決まる</h2><i data-step="1" data-enter="none"></i></section>', "fig": (still, {"mode": "html"})}, mode="motion"), rc=0)
    got = {p["id"]: sorted(f["rule"] for f in p["findings"] if f["rule"] in ("no-title", "no-motion") and f["level"] == "warn") for p in rep["pages"]}
    check(got == {"still": ["no-motion"], "bare": ["no-motion", "no-title"], "css": [], "fig": []}, str(got))


def check_probe(html: Path, timeout: float = 120) -> subprocess.CompletedProcess:
    return run_probe(["node", str(Path(__file__).with_name("motion_probe.mjs")), str(html), "check"], text=True, encoding="utf-8", timeout=timeout)


def t_motion_every_stop():
    """足すだけの段も測る（後から出る地の上の白い字）。同じ名前の別の要素の誤りも残す。画面の検査は、指摘を押すとその段へ移って枠を出す"""
    late = '<section><h2>題が決まる</h2><div style="position:relative;width:900px;height:200px"><div data-step="1" style="position:absolute;inset:0;background:#123"></div><p style="position:relative;color:#fff;padding:40px">先に出ている白い文</p></div></section>'
    twin = '<section><h2>題が決まる</h2><p id="src">元</p><p>' + "長い文の中で" * 12 + '<span data-fly="1" data-from="#src">飛んでくる長めの語句</span>' + "続きの文" * 12 + '</p><p class="s" data-until="1" style="font-size:9px">同じ字の文</p><p class="s" data-step="2" style="font-size:9px">同じ字の文</p></section>'
    out = tmp()
    pair = '<section><h2>題が決まる</h2><div style="position:relative;height:200px"><p style="position:absolute;left:0;top:0">固定の文</p><p data-until="1" style="position:absolute;left:0;top:0">1</p><p data-step="2" style="position:absolute;left:0;top:0">2</p></div></section>'
    cli("build", deck({"late": late, "twin": twin, "pair": pair}), "--out", out, "--format", "png", ok=2)
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    late_f, twin_f, pair_f = [[(f["rule"], f.get("stop")) for f in p["findings"] if f["level"] == "error"] for p in rep["pages"]]
    check(late_f and all(s == 0 for _, s in late_f), str(late_f))
    check(sorted((r, s is None) for r, s in twin_f if r == "small-text") == [("small-text", False), ("small-text", True)], str(twin_f))
    check(len({s for r, s in pair_f if r == "text-overlap"}) == 2, f"重なる相手の違う誤りが消えた: {pair_f}")
    r = check_probe(out / "deck.html")
    check(r.returncode == 0, r.stderr)
    got = json.loads(r.stdout)
    check(got["went"]["said"][0][1] == "#1" and all(n > 0 for *_, n in got["went"]["said"]) and {h for _, h, _ in got["went"]["said"]} == {"#1", "#2", "#2.2", "#3", "#3.1"}, str(got["went"]))
    check(not any(x[2] for p in got["went"]["found"] for x in p) and "ref" not in json.dumps([p["findings"] for p in rep["pages"]]), "照合用の番号が結果に残った")
    check(got["paper"][0] is not None and got["paper"][1] > 0 and got["paper"][2], str(got["paper"]))
    check(got["fly"][0] == got["fly"][1], str(got["fly"]))


def t_motion_tempo():
    """動きの長さと段の間は、テイストの motion で変わる。書いた長さ（data-dur・data-times・player.dur）と、語りから決まる長さは変わらない。範囲の外は rc=2"""
    page = """<section><h2>題が決まる</h2><p id="a">元の箱</p><p data-step="1">一</p><p data-fly="2" data-from="#a">飛ぶ</p><p data-step="3" data-dur="500" data-delay="50">書いた長さ</p><p id="b" style="margin-left:900px">先</p>
<i data-wire="4" data-from="#a" data-to="#b"></i><p><span data-count="5">1,200</span>件</p></section>"""
    timed, spoken = page.replace("<section>", '<section data-times="700,700,700,700,700,700">'), (page, {"talk": ["あ" * 60] * 6})
    pages = {"plain": page, "timed": timed, "spoken": spoken}
    own = tmp() / "calm"
    shutil.copytree(ROOT / "core" / "tastes" / "quiet", own)
    raw = json.loads((own / "taste.json").read_text(encoding="utf-8"))
    (own / "taste.json").write_text(json.dumps({**raw, "motion": {"move": 2, "pause": 1.5}}, ensure_ascii=False), encoding="utf-8")
    base, calm = [probe("motion_probe.mjs", built(deck(pages, mode="motion", taste=str(t)), "--format", "png") / "deck.html", "tempo") for t in ("quiet", own)]
    check(base["moves"] == {"1": [560], "2": [900], "3": [500], "4": [800, 160], "4wait": [0, 700], "3wait": [50]}, str(base["moves"]))
    check(calm["moves"] == {"1": [1120], "2": [1800], "3": [500], "4": [1600, 320], "4wait": [0, 1400], "3wait": [50]}, str(calm["moves"]))
    check(base["counted"] and not calm["counted"], f"数え上げの長さが変わらない: {base['counted']} {calm['counted']}")
    check(base["times"] == [4200, 700, 10000] and calm["times"] == [6300, 700, 10000], f"{base['times']} {calm['times']}")
    fixed = probe("motion_probe.mjs", built(deck({"plain": page}, mode="motion", taste=str(own), player={"dur": 3000}), "--format", "png") / "deck.html", "tempo")
    check(fixed["times"] == [3000], str(fixed["times"]))
    for bad in ({"move": 9}, {"pause": 0}, {"speed": 1}, {"move": True}, [1]):
        (own / "taste.json").write_text(json.dumps({**raw, "motion": bad}, ensure_ascii=False), encoding="utf-8")
        check("motion" in cli("check", deck({"plain": page}, taste=str(own)), ok=2)[2], f"{bad} を通した")
    from slidecore import tastes as T
    got = {n: T.load(n, ROOT).motion["move"] for n in T.bundled()}
    check(got["pitch"] < got["quiet"] == 1 < got["paper"], str(got))


def t_motion_stop_css():
    """ページの CSS が、いまの段の印で変わる（:scope[data-qs-stop]・.qs-page[data-qs-stop]）。戻すと戻り、ほかのページには効かず、段の検査はその形を見る"""
    page = """<section><style>.b{position:absolute;left:0;top:300px;transform:translateX(100px);transition:transform .4s}
:scope[data-qs-stop="1"] .a{transform:translateX(200px)}.qs-page[data-qs-stop="1"] .c,.qs-page[data-qs-stop="2"] .c{transform:translateX(300px)}
.qs-page[data-qs-stop="2"] > section .d{transform:translateX(2500px)}</style><h2>印で動く</h2><i data-step="1" data-enter="none"></i><i data-step="2" data-enter="none"></i>
<p class="b a">甲</p><p class="b c" style="top:500px">乙</p><p class="b d" style="top:700px">丙</p></section>"""
    out = tmp()
    cli("build", deck({"p1": page, "p2": '<section><h2>別のページ</h2><p class="b a">甲</p><p class="b c">乙</p></section>'}, mode="motion"), "--out", out, "--no-fill", "--format", "png", ok=2)
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    got = probe("motion_probe.mjs", out / "deck.html", "stop")
    check(got["xs"] == [[100, 100, 100], [200, 300, 100], [100, 300, 2500]], str(got["xs"]))
    check(got["back"] == got["xs"][1] and got["runs"] and got["other"] == [0, 0], str(got))
    check("stage-overflow" in rules(rep, "p1") and not rules(rep, "p2"), str(rep))


def t_motion_review():
    """review は、段のあるページの下に、段の順に画面と語りを並べる。段の番号が飛んでいても、画像は出る順。押すと大きな枠に映る。動かないページには出さない"""
    import re
    page = '<section><h2>題が決まる</h2><p data-step="1">一</p><p data-step="3" data-until="3" style="font-size:9px">小さすぎる字</p><p data-step="5">五</p></section>'
    out = tmp()
    cli("review", deck({"move": (page, {"talk": ["始め", "<b>一つ目", "二つ目", "三つ目"]}), "still": "<section><h2>止まったまま</h2></section>"}, mode="motion"), "--out", out, ok=2)
    t = (out / "review.html").read_text(encoding="utf-8")
    seen = re.findall(r'data-step-src="([^"?]+)', t)
    check(seen == [f"slides/steps/slide-01-{k}.png" for k in range(4)] and all((out / x).is_file() for x in seen), str(seen))
    cells = re.findall(r"<li><button.*?</li>", t, re.S)
    # 数は決め打ちしない。線の細い代わりの字体（Windows の游ゴシック）では、9px の字に「コントラスト不足」も付く
    check(len(cells) == 4 and "最初の画面" in cells[0] and "2 番目の動き（data-step 3）" in cells[2] and "誤り " in cells[2] and "誤り" not in cells[1] + cells[3], str([re.sub("<[^>]+>", " ", c) for c in cells]) + "\n" + re.sub("<[^>]+>", " ", t[-6000:]))
    check("&lt;b&gt;一つ目" in cells[1] and "三つ目" in cells[3], cells[1])
    got = probe("motion_probe.mjs", out / "review.html", "review")
    check(got["shown"] == ["slide-01-2.png", True, "true"] and got["back"] == ["slide-01-3.png", False] and got["wide"] and not got["errors"], str(got))


def moving_deck() -> Path:
    return deck({"a": ("<section data-times=\"400,400\"><h2>題が決まる</h2><p data-step=\"1\">一</p></section>", {"mode": "motion"})})


def t_motion_mp4():
    """動画は、省いたときは撮らない。動くページの無い資料・ffmpeg の無い機械では、前の出力に触らずに断る"""
    moving = moving_deck()
    out = tmp()
    cli("build", deck({"a": "<section><h2>題が決まる</h2></section>"}), "--out", out, "--format", "png", ok=0)
    before = {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file() and p.name != ".build.lock"}
    check("順に出るページ" in cli("build", deck({"a": "<section><h2>題が決まる</h2></section>"}), "--out", out, "--format", "mp4", ok=2)[2], "動かない資料を通した")
    check("ffmpeg" in cli("build", moving, "--out", out, "--format", "pdf,mp4", env={"PATH": str(tmp())}, ok=4)[2], "ffmpeg が無いと言わない")
    check(before == {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file() and p.name != ".build.lock"}, "断ったのに、前の出力に触った")
    check("mp4" in cli("build", moving, "--out", out, "--format", "mov", ok=2)[2], "選べる形を言わない")
    from slidecore import outputs as OUT
    check("mp4" not in OUT.formats_of(None, ("mp4",)) and OUT.formats_of("mp4,pdf", ("mp4",)) == ("pdf", "mp4"), "省いたのに撮る")
    try:
        OUT.formats_of("mp4")
        raise AssertionError("前からの口が mp4 を受けた")
    except ValueError as e:
        check("mp4 /" not in str(e) and "/ mp4" not in str(e), str(e))


def t_motion_mp4_file():
    """動画は build --format mp4 でも出る。古くなった動画は消える"""
    if not shutil.which("ffmpeg"):
        isolated.skip("ffmpeg が無い")
    moving = moving_deck()
    out = tmp()
    _, o, _ = cli("build", moving, "--out", out, "--format", "pdf,mp4", ok=0)
    check("mp4: deck.mp4" in o and (out / "deck.mp4").stat().st_size > 1000 and (out / "deck.pdf").is_file(), o)
    page = moving / "pages" / "a.html"
    page.write_text(page.read_text(encoding="utf-8").replace("一", "二"), encoding="utf-8")
    check("deck.mp4" in cli("build", moving, "--out", out, "--changed", ok=0)[2] and not (out / "deck.mp4").exists(), "古い動画が残った")


def t_motion_still():
    """時間の指定を消しても、最後の段と同じ 1 枚になる（線・丸・消し線・強めるを除く）"""
    import re
    from PIL import Image, ImageChops
    page = '<section><h2>題が決まる</h2><p data-step="1">一</p><p id="x">元の値</p><p data-fly="2" data-from="#x">着いた値</p><p><span data-count="3">1,200</span>件</p><p data-dim="1-2">一度薄い</p></section>'
    out = built(deck({"a": (page, {"mode": "motion"}), "b": re.sub(r' data-(step|fly|from|count|dim)="[^"]*"', "", page)}, page_numbers=False), "--format", "png")
    a, b = [Image.open(out / "slides" / f"slide-0{n}.png").convert("RGB") for n in (1, 2)]
    check(ImageChops.difference(a, b).getbbox() is None, "止めた形が違う")
    check(len(list((out / "slides" / "steps").glob("slide-01-*.png"))) == 4, "段ごとの画像が無い")


def t_motion_example():
    """見本は、3 つのブランド×3 つのテイストで HTML を変えずに誤りなし。前の版の見本にあった動きが全部入っている"""
    html = "".join(p.read_text(encoding="utf-8") for p in (STEPS / "pages").glob("*.html"))
    check(all(f"data-{k}=" in html for k in ("step", "hl", "dim", "strike", "count", "fly", "wire", "ring", "chapter", "term", "times")), "見本に無い動きがある")

    def one(c):
        rep = inspect(STEPS, "--brand", c[0], "--taste", c[1])
        return c, rep["errors"], [f"{p['id']} {f['rule']} {f['detail']}" for p in rep["pages"] for f in p["findings"] if f["level"] == "error"]
    with ThreadPoolExecutor(3) as ex:
        for c, n, why in ex.map(one, [(b, t) for b in ("#0b7285", "#e8590c", "#f2c500") for t in ("quiet", "pitch", "paper")]):
            check(not n, f"{c}: {why}")


def t_mixed_deck():
    """1 枚絵・図解・動きのページを混ぜた 1 冊が、1 回の build で HTML・PDF・画像まで出る。段ごとの検査は動くページだけ"""
    from PIL import Image
    root = deck({"cover": ("", {"mode": "image", "draw": {"words": ["受付を、ひとつに"], "scene": "朝の受付"}}), "fig": "<section><h2>窓口は3つある</h2><p>図解のページ</p></section>", "flow": (FLOW, {"mode": "motion"})})
    png(root / "assets" / "gen" / "cover-page.png", size=(1600, 900))
    out = tmp()
    cli("build", root, "--out", out, "--format", "pdf,png,thumbs", ok=0)
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    check([p["mode"] for p in rep["pages"]] == ["image", "html", "motion"] and [len(p["steps"]) for p in rep["pages"]] == [0, 0, 4], str(rep["pages"]))
    check((out / "deck.pdf").read_bytes()[:4] == b"%PDF" and len(list((out / "slides").glob("slide-*.png"))) == 3 and Image.open(out / "slides" / "slide-01.png").size == (1920, 1080), "出力が足りない")
    check({p.name[:8] for p in (out / "slides" / "steps").iterdir()} == {"slide-03"}, "動かないページまで段ごとに撮った")
    check(b"QSStage" in (out / "deck.html").read_bytes(), "発表の部品が無い")


def motion(*a, ok=0) -> str:
    r = subprocess.run([sys.executable, str(MOTION), *map(str, a)], capture_output=True, timeout=300)
    check(r.returncode == ok, (r.stdout + r.stderr).decode("utf-8", "replace"))
    return (r.stdout + r.stderr).decode("utf-8")


def talk():
    """(語りの無い 2 ページの動く資料, それを書き出したフォルダ)。"""
    src = deck({"flow": FLOW, "num": NUM}, mode="motion", player={"sound": True})
    return src, built(src, "--format", "png")


def t_motion_new_video():
    """`new` の雛形は motion と player を書き込み、作った直後の検査は誤り 0・注意 0。動画の時刻表は、撮らなくても（ffmpeg が無くても）出る"""
    root = tmp() / "talk"
    motion("new", root, "--title", "話の題")
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    check(raw["mode"] == "motion" and raw["player"] == {"notes": True, "sound": True}, str(raw))
    rep = inspect(root, rc=0)
    check(rep["errors"] == rep["warnings"] == 0 and [p["mode"] for p in rep["pages"]] == ["html"], str(rep["pages"]))
    src, out = talk()
    table = motion("video", out / "deck.html", "--times")
    check("    0.8  1.2" in table and "   14.6  終わり" in table, table)
    check(".mp4" in motion("video", out / "deck.html", "--out", out / "deck.html", ok=2) and b"QSStage" in (out / "deck.html").read_bytes(), "書き出した HTML を動画で上書きした")
    quiet = motion("video", built(deck({"a": ("<section><h2>題</h2><p data-step=\"1\">一</p></section>", {"mode": "motion", "talk": ["", "あ" * 60]})}), "--format", "png") / "deck.html", "--times")
    check("   14.2  終わり" in quiet, f"語りの字数が、自動再生の長さに効かない: {quiet}")
    motion("build", src, "--here", "--no-fill", "--format", "png")
    check("終わり" in motion("video", src, "--times"), "--here の出力を、資料のフォルダから見つけられない")
    if not shutil.which("ffmpeg"):                      # 無い機械では、撮る前に rc=4 で断る
        motion("video", out / "deck.html", "--from", "9.1", ok=4)


def t_motion_new_video_refusals():
    """撮る前に断る: 同じ名前の別のファイル・資料の外の --from（ffmpeg があるとき）"""
    if not shutil.which("ffmpeg"):
        isolated.skip("ffmpeg が無い")
    _, out = talk()
    (out / "mine.mp4").write_bytes(b"x")
    check("--overwrite" in motion("video", out / "deck.html", "--out", out / "mine.mp4", ok=2) and (out / "mine.mp4").read_bytes() == b"x", "別のファイルを黙って置き換えた")
    check("外" in motion("video", out / "deck.html", "--from", "9.1", ok=2), "資料の外を通した")


def t_motion_new_video_length():
    """撮った動画は指定の長さで、音が重なる（ffmpeg と ffprobe があるとき）"""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        isolated.skip("ffmpeg か ffprobe が無い")
    _, out = talk()
    motion("video", out / "deck.html", "--fps", "10", "--from", "2.2", "--seconds", "2", "--out", out / "v.mp4")
    got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "csv=p=0", str(out / "v.mp4")], capture_output=True, text=True, encoding="utf-8").stdout.split()
    check(sorted(x.split(",")[0] for x in got) == ["audio", "video"] and all(abs(float(x.split(",")[1]) - 2) < 0.15 for x in got), str(got))
    motion("video", out / "deck.html", "--fps", "5", "--seconds", "1", "--no-sound", "--out", out / "s.mp4")
    got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out / "s.mp4")], capture_output=True, text=True, encoding="utf-8").stdout.split()
    check([x.strip(",") for x in got] == ["video"], str(got))

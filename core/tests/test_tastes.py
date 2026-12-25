"""テイスト（同梱・持ち込み・ブランドの上書き）・組み見本・警告の規則。"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from common import CORE, EXAMPLE, WEB, check, cli, deck, inspect, png, rules, tmp

from slidecore import gallery, modes
from slidecore import palette as P
from slidecore import tastes as T

BOX = '<div style="background:var(--surface);padding:24px;width:360px;height:200px">{}</div>'
ROW = '<div style="display:flex;gap:24px;align-items:flex-start">{}</div>'
ICON = '<svg width="48" height="48"><circle cx="24" cy="24" r="20" fill="var(--key)"/></svg><h3>短い見出し</h3><p>短い文</p>'
# 規則 → (出る HTML, 出ない HTML)。どちらも誤りにはしない
WARN = {
    "off-taste-color": ('<p style="color:#223344">色を直に書いた文</p>', '<p style="color:color-mix(in srgb,var(--ink) 80%,var(--bg))">変数から混ぜた色の文</p>'),
    "off-taste-font": ('<p style="font-family:Arial">字体を直に書いた文</p>', '<p style="font-family:var(--font-num)">変数の字体の文</p>'),
    "off-taste-size": ('<p style="font-size:41px">大きさを直に書いた文</p>', '<p style="font-size:calc(var(--t-lead) * 1.1)">段から計算した大きさの文</p>'),
    "same-boxes": (ROW.format(BOX.format("一つめの話") * 3), ROW.format(BOX.format("前の姿") + BOX.format("後の姿"))),
    "nested-boxes": ('<div style="background:var(--surface);padding:40px;width:900px;height:400px"><div style="background:var(--bg);border:2px solid var(--hair-color);padding:24px;width:500px;height:200px">箱の中の箱</div></div>',
                     '<div style="background:var(--surface);padding:40px;width:900px;height:400px"><p style="border-top:2px solid var(--rule-color)">面の中を罫で分ける</p></div>'),
    "icon-cards": (ROW.format(BOX.replace("200px", "260px").format(ICON) * 3), f"<div>{ICON}</div>"),
    "side-line-box": ('<div style="border-left:8px solid var(--key);border-radius:12px;background:var(--surface);padding:24px;width:600px">左だけに色の線がある箱</div>',
                      '<div style="border-left:8px solid var(--key);padding:0 24px;width:600px">角も地も無い引用の線</div>'),
    "numbering": ('<div style="display:grid;grid-template-columns:120px 1fr"><b>01</b><p>一つめの話</p><b>02</b><p>二つめの話</p><b>03</b><p>三つめの話</p></div>',
                  '<div data-ordered style="display:grid;grid-template-columns:120px 1fr"><b>01</b><p>はじめにする</p><b>02</b><p>次にする</p><b>03</b><p>最後にする</p></div>'),
    "emoji": ("<p>できました🎉</p><p>ありがとう❤️👨‍👩‍👧</p><p>⚠️</p>", "<p>できました → 次へ ✓ ©</p>"),
    "too-much-text": ("<p style='font-size:var(--t-body);line-height:1.4'>" + "長い文が続くと読み切れない。" * 32 + "</p>", "<p>" + "短く言い切る。" * 6 + "</p>"),
}


def t_warnings():
    """警告は、当たる組み方にだけ出る（出る例と出ない例を対で）。rc は 0 のまま"""
    root = deck({f"{'hit' if i == 0 else 'ok'}-{k}": f"<section><h2>この見出しは主張の文です</h2>{v[i]}</section>" for k, v in WARN.items() for i in (0, 1)})
    rep = inspect(root, rc=0)
    out = []
    for k in WARN:
        got = rules(rep, f"hit-{k}", "warn")
        if k not in got:
            out.append(f"{k}: 出ない（出たのは {got}）")
        got = rules(rep, f"ok-{k}", "warn")
        if set(got) - {"same-layout"}:
            out.append(f"{k} の出ない例に出た: {got}")
    check(not out, "\n".join(out))


def t_deck_warnings():
    """資料全体の警告: 主張でない見出し・同じ組み方が 3 枚続く"""
    body = '<section><h2>{}</h2><div style="width:900px;height:400px;background:var(--surface)"></div></section>'
    root = deck({k: (body.format(t), {"title": t}) for k, t in (("a", "手間は半分になる"), ("b", "導入の効果"), ("c", "手間は減っている"), ("d", "費用は変わらない"))})
    rep = inspect(root, rc=0)
    got = {p["id"]: rules(rep, p["id"], "warn") for p in rep["pages"]}
    check("title-not-claim" in got["b"] and not any("title-not-claim" in got[k] for k in "acd"), str(got))
    check("same-layout" in got["c"] and "same-layout" not in got["b"], str(got))
    says = {"売上は 2 割伸びた": True, "市場の概要": False, "スケジュール": False, "11.5時間を会議に使う": True, "会議を半分に": True, "体制": False}
    js = "globalThis.window = globalThis; eval(require('fs').readFileSync(process.argv[1], 'utf8')); console.log(JSON.stringify(JSON.parse(process.argv[2]).map(QSCheck.claims)))"
    r = subprocess.run(["node", "-e", js, str(WEB / "check.js"), json.dumps(list(says))], capture_output=True, text=True, encoding="utf-8")
    check(r.returncode == 0 and json.loads(r.stdout) == list(says.values()), r.stdout + r.stderr)


def _recipes(taste):
    names = [r["name"] for r in gallery.recipes()]
    check(len(names) >= 12 and all(r[k] for r in gallery.recipes() for k in gallery.KEYS), "見本が足りないか、先頭のコメントが欠けている")
    with tempfile.TemporaryDirectory() as t:
        gallery.recipe_deck(taste, Path(t))
        rep = inspect(Path(t))
    bad = [f"{p['id']}: {f['rule']} {f['target']} {f['detail']}" for p in rep["pages"] for f in p["findings"] if f["level"] != "info" and f["rule"] != "empty-slot"]
    check(not bad, "\n".join(bad))


def t_recipes_quiet():
    """組み見本は 12 以上あり、どれも誤りも警告も出ない: quiet"""
    _recipes("quiet")


def t_recipes_pitch():
    """組み見本はどれも誤りも警告も出ない: pitch"""
    _recipes("pitch")


def t_recipes_paper():
    """組み見本はどれも誤りも警告も出ない: paper"""
    _recipes("paper")


def t_dictionary_ways():
    """辞書の 1 件は、同じ id で描き方ごとの実現につながる。1 枚の絵の型は全部が 1 件ずつ出て、組み方の文は描く指示と同じ。芯の無い id を指さない"""
    image = modes.image()
    types, core = image.types(), {r["name"]: r for r in gallery.recipes()}
    check([t["id"] for t in types] == list(image.S.TYPES), "型と辞書の並びが違う")
    check(all(t["composition"] == image.P.TYPE_NOTES[t["id"]] for t in types), "描く指示と違う文を出している")
    for t in types:
        check(t["of"] in core and set(t) == {"id", "of", "composition"} if "of" in t else all(t.get(k) for k in ("title", "choose", "avoid")) and t["id"] not in core, f"{t['id']}: 芯に同じ見せ方があれば of、無ければ title・choose・avoid を書く")
    got = gallery.entries()
    check(sum(len(r["ways"].get("image", [])) for r in got) == len(types) and len({r["name"] for r in got}) == len(got), "型が抜けたか、id が重なった")
    check(all(r[k] for r in got for k in ("title", "choose", "avoid", "composition")), "共通の項目が空の件がある")
    _, o, _ = cli("catalog", "--text", ok=0)
    check(all(f"型 {t['id']}" in o for t in types) and "描き方: 図解＝見本あり・1 枚の絵＝型 bar-chart・動き＝段の付いた見本あり" in o, o[-500:])
    _, o, _ = cli("catalog", "--mode", "image", ok=0)
    check(f"同梱 {len(types)} 件" in o and "loop（" not in o and ".png" not in o, o[-300:])


def t_dictionary_moving():
    """動きの見本は、時間の属性を消すと芯の見本と 1 字も違わない。3 つのテイストで、どの段にも誤りも警告も無い"""
    from concurrent.futures import ThreadPoolExecutor
    rs = gallery.moving()
    check(len(rs) >= 3 and all(r["ways"]["motion"][k] for r in rs for k in ("orders", "pause")), str(len(rs)))
    body = lambda f: Path(f).read_text(encoding="utf-8").split("-->", 1)[1].strip()
    for r in rs:
        check(re.sub(r' data-(?:step|until|hl|dim|strike|count|enter|delay|dur|times)="[^"]*"', "", body(r["file"])) == body(r["ways"]["html"]), f"{r['name']}: 芯の見本と、時間の属性のほかが違う")

    def one(taste):
        with tempfile.TemporaryDirectory() as t:
            gallery.recipe_deck(taste, Path(t), rs)
            rep = inspect(Path(t))
        check(all(len(p["steps"]) >= 2 and p["mode"] == "motion" for p in rep["pages"]), str([(p["id"], p["steps"]) for p in rep["pages"]]))
        return [f"{taste} {p['id']}: {f['rule']} {f['target']} {f['detail']}" for p in rep["pages"] for f in p["findings"] if f["level"] != "info"]
    with ThreadPoolExecutor(3) as ex:
        bad = [x for xs in ex.map(one, ("quiet", "pitch", "paper")) for x in xs]
    check(not bad, "\n".join(bad))


def t_own_taste():
    """持ち込みのテイスト（フォルダ）を使える。taste.css に書いた色は決まった色になる。変数の欠け・式の誤り・知らない上限は rc=2 で名指しする"""
    root = tmp() / "deck"
    shutil.copytree(EXAMPLE, root)
    shutil.copytree(CORE / "tastes" / "quiet", root / "my-taste")
    css, meta = root / "my-taste" / "taste.css", root / "my-taste" / "taste.json"
    css.write_text(css.read_text(encoding="utf-8") + "\n:root{--key:#7a1f5c}\n", encoding="utf-8")
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    (root / "deck.json").write_text(json.dumps({**raw, "taste": "./my-taste"}), encoding="utf-8")
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=0)
    check("#7a1f5c" in (out / "deck.html").read_text(encoding="utf-8"), "持ち込みの色が効いていない")
    t = T.load("./my-taste", root, "#0a6b4f")
    check(t.colors["--key"] == "#7a1f5c" and any("主役の色を #7a1f5c に決めている" in n for n in t.notes), str(t.notes))

    def fails(word):
        try:
            T.load("./my-taste", root)
        except T.DeckError as e:
            check(word in str(e), str(e))
        else:
            check(False, f"{word} の誤りが通った")
    keep = css.read_text(encoding="utf-8")
    css.write_text(keep.replace("--track-head:", "--tracks:"), encoding="utf-8")
    rc, _, e = cli("check", root, "--out", tmp())
    check(rc == 2 and "--track-head" in e, e)
    css.write_text(keep + ":root{--bg:white}", encoding="utf-8")
    fails("--bg")
    css.write_text(keep + ":root{--key-text:#ffff00}", encoding="utf-8")
    fails("--key-text")
    css.write_text(keep, encoding="utf-8")
    for bad, word in (({"limits": {"min_texts": 10}}, "min_texts"), ({"colors": {"--bg": "white"}}, "colors"), ({"colors": {"--back": "brand"}}, "colors"), ({"colors": {"--ink": "veil 0.1"}}, "--ink")):
        meta.write_text(json.dumps(bad), encoding="utf-8")
        fails(word)


def t_palette():
    """導出: 往復で色が変わらない・字は 4.5:1・面の縁は 3:1・ブランドの色は書き換えない・差し色が無ければ別の色相を足さない"""
    for c in ("#000000", "#ffffff", "#1c4fd6", "#ffd400", "#0db4f2", "#7a1f5c", "#808080"):
        check(P.lch(*P.to_lch(c)) == c, f"{c} → {P.lch(*P.to_lch(c))}")
    hue = lambda c: P.to_lch(c)[2]  # noqa: E731
    for name in T.bundled():
        for b in ("#1c4fd6", "#ffd400", "#f5a623,#0db4f2", "#0db4f2", "#c8102e", "#111111", "#ffffff", "#f7e0e6,#334455", "#1c4fd6,#f5a623"):
            t = T.load(name, Path(), b)
            c, bg, first = t.colors, t.colors["--bg"], b.split(",")[0]
            for fg, need, on in (("--ink", 4.5, "--bg"), ("--sub", 4.5, "--bg"), ("--sub", 4.5, "--surface"), ("--key-text", 4.5, "--bg"), ("--accent-text", 4.5, "--bg"),
                                 ("--on-key", 4.5, "--key"), ("--on-accent", 4.5, "--accent"), ("--key-edge", 3, "--bg"), ("--rule-color", 3, "--bg")):
                check(P.ratio(c[fg], c[on]) >= need, f"{name} {b}: {fg} と {on} が {P.ratio(c[fg], c[on]):.2f}:1（{c[fg]}・{c[on]}）")
            if P.lum(bg) > 0.5:
                check(c["--key"] == first, f"{name} {b}: 面の色を書き換えた（{c['--key']}）")
            if "," not in b and P.to_lch(first)[1] > 0.05:
                for v in ("--key-text", "--key-strong", "--series-3", *(("--accent",) if name != "paper" else ())):
                    d = abs((hue(c[v]) - hue(first) + 180) % 360 - 180)
                    check(P.to_lch(c[v])[1] < 0.02 or d < 25 or name == "paper", f"{name} {b}: {v} が別の色相（{c[v]}）")
            if P.ratio(first, bg) < 4.5 and P.lum(bg) > 0.5:
                check(any("--key-text" in n for n in t.notes), f"{name} {b}: 濃くしたことを知らせていない")
    quiet = T.load("quiet", Path(), None)
    check(quiet.colors["--key"] == "#1c4fd6" and quiet.notes == [], str(quiet.notes))


def t_brand():
    """ブランドの渡し方: 1〜2 色・YAML（ほかのエンジンのテーマ）・辞書。使わないキーは知らせ、誤りは名指しする。字体は太さがそろうときだけ採る"""
    root = tmp()
    (root / "slides.yaml").write_text('background: "#ffffff"\nink: "#101418"\nprimary: "#0a6b4f"\nmuted: "#56606b"\nfont: "Noto Sans JP"\n', encoding="utf-8")
    (root / "video.yaml").write_text('name: x\nbase: "#1a1547"\naccent: "#ffb21a"\npen: "#ff5577"\nsky: true\nodd: 1\n', encoding="utf-8")
    t = T.load("paper", root, "slides.yaml")
    check(t.colors["--key"] == "#0a6b4f" and t.colors["--bg"] == "#efebe0" and "background・ink・muted" in str(t.notes), str((t.colors, t.notes)))
    t = T.load("pitch", root, "video.yaml")
    check((t.colors["--bg"], t.colors["--key"]) == ("#1a1547", "#ffb21a") and "pen・sky" in str(t.notes) and "知らないキーがある: odd" in str(t.notes), str((t.colors, t.notes)))
    t = T.load("pitch", root, {"primary": "#1a1547", "accent": "#ffb21a", "primary_ground": False})
    check(t.colors["--bg"] != "#1a1547" and "全面を覆わない" in str(t.notes), str((t.colors, t.notes)))
    check(T.load("quiet", root, str(CORE / "brands" / "example.yaml")).brand.accent == "#f5a623", "見本のブランドを読めない")
    for w in ("Regular", "Bold"):
        (root / f"{w}.ttf").write_bytes(b"x")
    t = T.load("quiet", root, {"primary": "#0a6b4f", "font": "Test Face", "font_files": {"regular": "Regular.ttf"}})
    check("Test Face" not in t.css and "太さ 700" in str(t.notes), str(t.notes))
    t = T.load("quiet", root, {"primary": "#0a6b4f", "font": "Test Face", "font_files": {"regular": "Regular.ttf", "bold": "Bold.ttf"}})
    check(T.var_of(t.css, "--font-head").startswith('"Test Face",') and "Test Face" not in T.var_of(t.css, "--font-num"), t.css[-300:])
    t = T.load("quiet", root, {"primary": "#0a6b4f", "font": "Noto Sans JP", "font_files": {"regular": "Regular.ttf", "bold": "Bold.ttf"}})
    check([Path(f.get("path", "")).name for f in t.fonts] == ["Regular.ttf", "Bold.ttf"], str(t.fonts))
    made = tmp() / "new-deck"
    made.mkdir()
    (made / "brand.yaml").write_text('primary: "#0a6b4f"\n', encoding="utf-8")
    cli("new", made, "--brand", made / "brand.yaml", ok=0)
    check(json.loads((made / "deck.json").read_text(encoding="utf-8"))["brand"] == "brand.yaml", "資料の中のブランドは相対パスで書く")
    for wrong in ("none.yaml", "green.yaml", "#12", "#1c4fd6,#12", {"primary": "green"}, {"accent": "#000000"}, {"primary": "#000000", "background": "#ffffff"}, {"primary": "#000000", "primary_ground": "no"}, ["#000000"]):
        try:
            T.load("quiet", root, wrong)
        except T.DeckError:
            continue
        check(False, f"{wrong} が通った")


def nine(taste):
    root, said = EXAMPLE, {}
    before = {p.name: p.read_bytes() for p in (root / "pages").glob("*.html")}
    for brand, ground in (("#1c4fd6", None), ("#0b7a4b,#e0662f", None), ("#ffd400", None)):
        out = tmp()
        cli("build", root, "--out", out, "--taste", taste, "--brand", brand, "--format", "png", ok=0)
        rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
        info = json.loads((out / "deck-info.json").read_text(encoding="utf-8"))
        check(rep["errors"] == rep["warnings"] == 0 and len(list((out / "slides").glob("*.png"))) == 5, str(rep["doc"]))
        check(brand.split(",")[0] == info["brand"]["primary"], str(info["brand"]))
        said[brand] = [f["detail"] for f in rep["doc"] if f["rule"] == "brand"]
    check(before == {p.name: p.read_bytes() for p in (root / "pages").glob("*.html")}, "ページの HTML を書き換えた")
    return said


def t_nine_quiet():
    """3 ブランド × 3 テイスト: ページの HTML を変えずに、誤りも警告も無く出る（quiet。明るい黄では字を濃くして知らせる）"""
    check(any("--key-text" in n and "濃くした" in n for n in nine("quiet")["#ffd400"]), "黄の守りが働いていない")


def t_nine_pitch():
    """3 ブランド × 3 テイスト: pitch"""
    nine("pitch")


def t_nine_paper():
    """3 ブランド × 3 テイスト: paper（明るい黄）"""
    check(any("--key-edge" in n for n in nine("paper")["#ffd400"]), "黄の守りが働いていない")


def t_brand_ground_and_logo():
    """主役の色で全面を覆わない決まりのブランドは、覆ったページを警告する。濃い地で見えないロゴは板を敷いて知らせ、白いロゴがあれば使う"""
    from PIL import Image, ImageDraw
    root = deck({"a": '<section style="background:var(--key)"><h2 style="color:var(--on-key)">主役の色で全面を覆う</h2></section>', "b": "<section><h2>地は白のままにする</h2></section>"})
    for name, c in (("dark", (20, 20, 60, 255)), ("white", (255, 255, 255, 255))):
        im = Image.new("RGBA", (300, 60), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((10, 5, 290, 55), fill=c)
        im.save(root / "assets" / f"{name}.png")

    def run(**brand):
        (root / "b.yaml").write_text(json.dumps({"primary": "#1a1547", **brand}), encoding="utf-8")
        out = tmp()
        cli("check", root, "--out", out, "--brand", root / "b.yaml", ok=0)
        return json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    rep = run(primary_ground=False, logo="assets/dark.png")
    check(rules(rep, "a", "warn") == ["brand"] and rules(rep, "b", "warn") == [], str(rep["pages"]))
    check(any(f["rule"] == "logo" and "白いロゴ" in f["fix"] and f["target"] == "1枚目" for f in rep["doc"]), str(rep["doc"]))
    rep = run(logo="assets/dark.png", logo_white="assets/white.png")
    check(rules(rep, "a", "warn") == [] and not any(f["rule"] == "logo" for f in rep["doc"]), str(rep["doc"]))


def t_talk_steps():
    """語り: 文字か、段ごとの配列。配列は最初の画面＋data-step の段の数と合わせる。段ごとのまま deck-info.json に出る"""
    page = '<section><h2>順に見せて話す</h2><p data-step="1">一つ目</p><p data-step="3">二つ目</p></section>'
    root = deck({"ok": (page, {"talk": ["始め", "", "終わり"]}), "short": (page, {"talk": ["始め", "終わり"]}), "one": (page, {"talk": "まとめて話す"}), "only": (page, {"talk": ["始めだけ"]}), "none": (page, {"talk": []})})
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=0)
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    check({k: "talk-steps" in rules(rep, k, "warn") for k in ("ok", "short", "one", "only", "none")} == {"ok": False, "short": True, "one": False, "only": True, "none": True}, str(rep["pages"]))
    s = json.loads((out / "deck-info.json").read_text(encoding="utf-8"))["scenes"]
    check([x["steps"] for x in s] == [[1, 3]] * 5 and s[0]["talk"] == ["始め", "", "終わり"] and s[2]["talk"] == ["まとめて話す"], str(s))


def t_outside_recipes():
    """設定で指した外の見本（HTML の先頭のコメント・辞書の JSON）も一覧に出る。読めない所は警告にして続ける"""
    d = tmp()
    (d / "mine.html").write_text("<!--\ntitle: 自作の見せ方\nchoose: 試すとき\n-->\n<section><h2>画像がある</h2><img src=\"img/a.png\" alt=\"\"></section>", encoding="utf-8")
    png(d / "img" / "a.png")
    (d / "note.html").write_text("<p>見本ではない</p>", encoding="utf-8")
    (d / "dict.json").write_text(json.dumps({"items": [{"id": "007", "title": "外の演出", "avoid": "急ぐとき", "motion_orders": ["線", "字"]}, {"id": "x"}]}, ensure_ascii=False), encoding="utf-8")
    (d / "broken.json").write_text("{", encoding="utf-8")
    cfg = tmp() / "config.yaml"
    cfg.write_text(json.dumps({"dictionary": [str(d), str(d / "none")]}), encoding="utf-8")
    _, o, e = cli("catalog", "--text", env={"SLIDE_CONFIG": str(cfg)}, ok=0)
    check("mine（自作の見せ方）" in o and "007（外の演出）" in o and "動き: 線・字" in o and "見本ではない" not in o, o[-600:])
    check("broken.json" in e and "none" in e, e)
    made = Path(tempfile.mkdtemp())
    with_img = gallery.recipe_deck("quiet", made, [r for r in gallery.outside({"dictionary": [str(d)]})[0] if r["file"].endswith(".html")])
    check([p.id for p in with_img.pages] == ["outside-1"] and (made / "pages" / "outside-1" / "img" / "a.png").is_file(), str(with_img.pages))


def t_lists():
    """catalog と tastes は、文字の一覧と並べた画像を出す"""
    from PIL import Image
    out = tmp()
    shutil.copytree(CORE / "tastes" / "quiet", out / "my-taste")
    cli("catalog", "--out", out, "--taste", out / "my-taste", ok=0)
    check((out / "catalog-my-taste.png").is_file(), "持ち込みのテイストで一覧を作れない")
    _, o, _ = cli("catalog", "--out", out, "--taste", "pitch", ok=0)
    check((out / "catalog-pitch.png").is_file() and "合わない:" in o and "area-grid" in o, o)
    _, o, _ = cli("tastes", "--out", out, ok=0)
    with Image.open(out / "tastes.png") as im:
        check(im.width > 1500, str(im.size))
    check(all(f"{n}: " in o for n in T.bundled()), o)
    before = sorted(p.name for p in out.iterdir())
    cli("catalog", "--text", "--out", out, ok=0)
    check(sorted(p.name for p in out.iterdir()) == before, "--text なのに画像を作った")

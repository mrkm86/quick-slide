"""テイスト（同梱・持ち込み・ブランドの上書き）・組み見本・警告の規則。"""
import json
import shutil
import tempfile
from pathlib import Path

from common import EXAMPLE, SKILL, check, cli, deck, inspect, rules, tmp

import checks
import gallery
import tastes as T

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
    for t, want in (("売上は 2 割伸びた", True), ("市場の概要", False), ("スケジュール", False), ("11.5時間を会議に使う", True), ("会議を半分に", True), ("体制", False)):
        check(checks.claims(t) == want, f"claims({t}) が {not want}")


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


def t_own_taste():
    """持ち込みのテイスト（フォルダ）を使える。変数の欠け・知らない上限は rc=2 で名指しする"""
    root = tmp() / "deck"
    shutil.copytree(EXAMPLE, root)
    shutil.copytree(SKILL / "tastes" / "quiet", root / "my-taste")
    css = root / "my-taste" / "taste.css"
    css.write_text(css.read_text(encoding="utf-8") + "\n:root{--key:#7a1f5c}\n", encoding="utf-8")
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    (root / "deck.json").write_text(json.dumps({**raw, "taste": "./my-taste"}), encoding="utf-8")
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=0)
    check("#7a1f5c" in (out / "deck.html").read_text(encoding="utf-8"), "持ち込みの色が効いていない")
    css.write_text(css.read_text(encoding="utf-8").replace("--hair-color:", "--hairs:"), encoding="utf-8")
    rc, _, e = cli("check", root, "--out", tmp())
    check(rc == 2 and "--hair-color" in e, e)
    shutil.copy(SKILL / "tastes" / "quiet" / "taste.css", css)
    (root / "my-taste" / "taste.json").write_text('{"limits":{"min_texts":10}}', encoding="utf-8")
    rc, _, e = cli("check", root, "--out", tmp())
    check(rc == 2 and "min_texts" in e, e)


def t_brand():
    """ブランドの上書き: 主役の色を替えると、その上の字も読める色に替わる。theme の YAML のキーを変数に写す"""
    root = tmp()
    t = T.load("quiet", root, {"primary": "#ffd84d"})
    check(t.brand["--key"] == "#ffd84d" and T._ratio(t.brand["--on-key"], "#ffd84d") >= 4.5, str(t.brand))
    (root / "brand.yaml").write_text('name: x\nbackground: "#ffffff"\nink: "#101418"\nprimary: "#0a6b4f"\nmuted: "#56606b"\nsurface: "#eef3f1"\nfont: "Noto Sans JP"\n', encoding="utf-8")
    t = T.load("paper", root, {"theme": "brand.yaml", "ink": "#000000"})
    check([t.brand[k] for k in ("--bg", "--ink", "--key", "--accent", "--sub", "--surface")] == ["#ffffff", "#000000", "#0a6b4f", "#0a6b4f", "#56606b", "#eef3f1"], str(t.brand))
    check(t.brand["--font-head"].startswith('"Noto Sans JP",') and any(f["family"] == "Noto Sans JP" for f in t.fonts), str(t.fonts))
    out = tmp()
    d = tmp() / "deck"
    shutil.copytree(EXAMPLE, d)
    raw = json.loads((d / "deck.json").read_text(encoding="utf-8"))
    (d / "deck.json").write_text(json.dumps({**raw, "brand": {"primary": "#0a6b4f"}}), encoding="utf-8")
    cli("build", d, "--out", out, "--format", "png", ok=0)
    for wrong in ({"theme": "none.yaml"}, {"primary": "green"}, {"color": "#000000"}):
        try:
            T.load("quiet", root, wrong)
        except T.DeckError:
            continue
        check(False, f"{wrong} が通った")


def t_lists():
    """catalog と tastes は、文字の一覧と並べた画像を出す"""
    from PIL import Image
    out = tmp()
    shutil.copytree(SKILL / "tastes" / "quiet", out / "my-taste")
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

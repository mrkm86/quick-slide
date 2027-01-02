"""検査: 壊れたページを名指しで誤りにし、まともなページを誤りにしない（対で持つ）。"""
import json

from common import check, cli, deck, inspect, png, rules, tmp

# ページの名前 → (期待する規則, HTML)
BROKEN = {
    "stage": ("stage-overflow", '<section><p style="position:absolute;left:1700px;top:300px;white-space:nowrap">舞台の右へはみ出していく長い文</p></section>'),
    "safe": ("safe-margin", '<section><p style="position:absolute;left:8px;top:300px">端に寄りすぎた文</p></section>'),
    "clip": ("text-clipped", '<section><div style="width:300px;height:60px;overflow:hidden">二行目からは切れて読めなくなってしまう長い文をここに入れる</div></section>'),
    "box": ("box-overflow", '<section><div style="width:300px;height:60px;background:var(--surface)">箱より長い文を入れたので下へあふれてしまう例としてここに置く</div></section>'),
    "text-text": ("text-overlap", '<section><p style="position:absolute;left:200px;top:300px">先に置いた文がここにある</p><p style="position:absolute;left:260px;top:312px">後から置いた文が重なる</p></section>'),
    "svg-text": ("text-overlap", '<section><svg width="800" height="300"><text x="40" y="100">図の中のラベル</text><text x="90" y="108">重なるラベル</text></svg></section>'),
    "footer": ("text-overlap", '<section><p style="position:absolute;left:130px;top:1015px">フッタの上に乗った文</p></section>'),
    "line": ("figure-overlap", '<section><svg width="900" height="400"><line x1="0" y1="100" x2="900" y2="100" stroke="var(--key)" stroke-width="3"/><text x="100" y="110">線が字の上を通る</text></svg></section>'),
    "bar-edge": ("figure-overlap", '<section><svg width="900" height="400"><rect x="0" y="0" width="200" height="80" fill="var(--sub)"/></svg><p style="position:absolute;left:260px;top:100px;color:var(--key)">棒の端をまたぐ文字</p></section>'),
    "rule-edge": ("figure-overlap", '<section><div style="position:absolute;left:120px;top:320px;width:600px;border-top:4px solid var(--ink)"></div><p style="position:absolute;left:140px;top:297px">罫の上に乗った文</p></section>'),
    "small": ("small-text", '<section><p style="font-size:14px">小さすぎて投影では読めない字</p></section>'),
    "small-scale": ("small-text", '<section><p style="transform:scale(.5);transform-origin:0 0">縮めたので実際は小さい字</p></section>'),
    "small-svg": ("small-text", '<section><svg viewBox="0 0 1600 400" width="800" height="200"><text x="10" y="100">縮んだ図のラベル</text></svg></section>'),
    "small-note": ("small-text", '<section><p><small style="font-size:12px">注記でも小さすぎる字</small></p></section>'),
    "low": ("low-contrast", '<section><p style="color:#b9bec9">薄すぎて読めない灰色の文</p></section>'),
    "low-photo": ("low-contrast", '<section><img src="assets/photo.png" alt="" style="position:absolute;left:100px;top:200px;width:800px"><p style="position:absolute;left:200px;top:400px;color:#d0574a">絵の色に近い文字</p></section>'),
    "low-opacity": ("low-contrast", '<section><p style="opacity:.3">透けて薄くなった文</p></section>'),
    "covered": ("hidden-text", '<section><p style="position:absolute;left:200px;top:300px">下に隠れた文</p><div style="position:absolute;left:180px;top:280px;width:500px;height:100px;background:var(--key)"></div></section>'),
    "broken-img": ("missing-asset", '<section><img src="assets/none.png" alt=""><p>絵が無いページ</p></section>'),
    "bad-img": ("missing-asset", '<section><img src="assets/bad.png" alt="" width="300" height="200"><p>絵が壊れているページ</p></section>'),
    "ext-img": ("external-ref", '<section><img src="https://example.com/a.png" alt=""><p>外の絵を読むページ</p></section>'),
    "ext-css": ("external-ref", '<section><style>@import "https://example.com/a.css"; p{background:url(//example.com/b.png)}</style><p>外の CSS を読むページ</p></section>'),
    "ext-css-escape": ("external-ref", '<section><style>p{background:u\\72l("https://example.com/b.png")}</style><p>書き方をずらした外の参照</p></section>'),
    "ext-use": ("external-ref", '<section><svg width="100" height="100"><use href="https://example.com/a.svg#x"/></svg><p>外の図形を読むページ</p></section>'),
    "ext-file": ("external-ref", '<section><img src="file:///etc/hosts" alt=""><p>手元のファイルを読むページ</p></section>'),
    "ext-up": ("external-ref", '<section><img src="../../outside.png" alt=""><p>資料の外を読むページ</p></section>'),
    "ext-up-encoded": ("external-ref", '<section><img src="..%2F..%2Foutside.png" alt=""><p>資料の外を読むページ</p></section>'),
    "js": ("script", '<section><p>スクリプト入りのページ</p><script>document.title="x"</script></section>'),
    "js-on": ("script", '<section><p onclick="alert(1)">動作の属性があるページ</p></section>'),
    "js-url": ("script", '<section><a href=" java\nscript:alert(1)">スクリプトのリンク</a></section>'),
    "js-svg": ("script", '<section><svg width="100" height="100" onload="alert(1)"><foreignObject width="100" height="100"><iframe src="https://example.com"></iframe></foreignObject></svg><p>図の中に仕込んだページ</p></section>'),
    "js-meta": ("script", '<section><meta http-equiv="refresh" content="0;url=https://example.com"><p>別の所へ飛ばすページ</p></section>'),
    "two-roots": ("page-root", '<section><p>一つめのまとまり</p></section><section><p>二つめのまとまり</p></section>'),
}

# まともなページ。どれも誤りにならない
FINE = {
    "bar-label": '<section><svg width="900" height="400"><rect x="0" y="0" width="600" height="100" fill="var(--key)"/><text x="40" y="62" fill="var(--on-key)">棒の中に収まるラベル</text></svg></section>',
    "label-plate": '<section><svg width="900" height="400"><line x1="0" y1="100" x2="900" y2="100" stroke="var(--key)" stroke-width="3"/><rect x="180" y="60" width="420" height="80" fill="var(--bg)"/><text x="200" y="110">線の上でも板があるラベル</text></svg></section>',
    "near-line": '<section><svg width="900" height="400"><polyline points="0,200 300,120 900,160" fill="none" stroke="var(--key)" stroke-width="4"/><text x="300" y="90" text-anchor="middle">線のすぐ上のラベル</text></svg></section>',
    # 12.0: Windows の代わりの字体（Georgia）は 3〜5・7・9 が下へ伸び、本当に下の文と重なる
    "giant": '<section><div style="font-size:var(--t-giant);line-height:.9;font-family:var(--font-num)">12.0</div><p>特大の数字のすぐ下に、詰めて置いた説明の文</p></section>',
    "photo-head": '<section data-chrome="none"><img src="assets/photo.png" alt="" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover"><h2 style="position:relative;color:var(--bg)">全面の絵の上に置いた見出し</h2></section>',
    "clip-path": '<section><div style="position:absolute;right:0;top:0;width:900px;height:1080px;background:var(--surface);clip-path:polygon(40% 0,100% 0,100% 100%,0 100%)"></div><h2 style="position:relative;width:800px">斜めに切った面を敷いた見出し</h2></section>',
    "blend": '<section><div style="position:absolute;left:300px;top:300px;width:400px;height:400px;border-radius:50%;background:var(--key);mix-blend-mode:multiply"></div><div style="position:absolute;left:560px;top:300px;width:400px;height:400px;border-radius:50%;background:var(--accent);mix-blend-mode:multiply"></div><h2>重なった所の色が混ざる図</h2></section>',
    "rotate": '<section><p style="position:absolute;left:300px;top:400px;transform:rotate(-8deg)">少し傾けて置いた文</p><p style="position:absolute;left:300px;top:520px;transform:rotate(-8deg)">その下に並べた文</p></section>',
    "vertical": '<section><p style="writing-mode:vertical-rl;height:500px;font-size:var(--t-lead)">縦に組んだ見出しの例を置く</p></section>',
    "gradient-text": '<section><h2 style="background:linear-gradient(90deg,var(--key),var(--ink));background-clip:text;-webkit-text-fill-color:transparent">文字の中に色が流れる見出し</h2></section>',
    "overlap-ok": '<section><p data-overlap-ok style="position:absolute;left:200px;top:300px;color:var(--ink)">わざと重ねた字</p><p style="position:absolute;left:260px;top:312px">その上の字</p></section>',
    "bleed": '<section><div style="position:absolute;left:-200px;top:300px;width:900px;height:900px;border-radius:50%;background:var(--surface)"></div><h2 style="position:relative">端で切れる飾りの円</h2></section>',
    "inline-mark": '<section><p>文の中の<span style="background:var(--key);color:var(--on-key)">この語だけ</span>地を付けて、<b>太い字</b>も混ぜる。<ruby>漢字<rt style="font-size:22px">かんじ</rt></ruby>もある</p></section>',
    "local-gradient": '<section><svg width="600" height="300"><defs><linearGradient id="g"><stop offset="0" stop-color="var(--key)"/><stop offset="1" stop-color="var(--accent)"/></linearGradient><clipPath id="c"><circle cx="150" cy="150" r="150"/></clipPath></defs><rect width="300" height="300" fill="url(#g)" clip-path="url(#c)"/></svg><p>切り抜いた面と説明の文</p></section>',
    "table": '<section><table style="width:1200px"><tr style="border-bottom:var(--hair) solid var(--hair-color)"><th style="text-align:left;padding:16px 0">項目</th><th>前</th><th>後</th></tr><tr><td style="padding:16px 0">時間</td><td>60分</td><td>25分</td></tr></table></section>',
    "anim": '<section><style>@keyframes in{from{opacity:0;transform:translateX(900px)}to{opacity:1}} .m{animation:in 3s both}</style><p class="m">動き終わった形で測る文</p><p data-step="1">あとから出る文</p></section>',
}


def _assets(root):
    png(root / "assets" / "photo.png", (190, 60, 50))
    (root / "assets" / "bad.png").write_bytes(b"this is not a png")


def t_broken_pages():
    """壊れたページ 34 通りを、それぞれの規則の名で誤りにする（全ページを 1 回で・rc=2）"""
    root = deck({k: v[1] for k, v in BROKEN.items()})
    _assets(root)
    png(root.parent / "outside.png")
    rep = inspect(root, rc=2)
    miss = [f"{k}: {v[0]} が出ない（出たのは {rules(rep, k)}）" for k, v in BROKEN.items() if v[0] not in rules(rep, k)]
    check(not miss, "\n".join(miss))
    for p in rep["pages"]:
        for f in p["findings"]:
            if f["level"] == "error":
                check(f["detail"] and f["fix"] and f["rule"], f"直し方の無い誤り: {f}")
    f = next(f for f in rep["pages"][list(BROKEN).index("stage")]["findings"] if f["rule"] == "stage-overflow")
    check(f["px"]["over"] > 100 and "舞台の右へ" in f["target"], f"px と対象が無い: {f}")


def _fine(taste):
    root = deck(FINE)
    _assets(root)
    rep = inspect(root, "--taste", taste)
    miss = [f"{p['id']}: {[(f['rule'], f['detail']) for f in p['findings'] if f['level'] == 'error']}" for p in rep["pages"] if rules(rep, p["id"])]
    check(not miss, "\n".join(miss))


def t_fine_pages_quiet():
    """まともなページ 16 通りを誤りにしない（棒の中の字・板のあるラベル・全面の絵・clip-path・blend・回転・縦書き・動き）: quiet"""
    _fine("quiet")


def t_fine_pages_pitch():
    """まともなページ 16 通りを誤りにしない: pitch"""
    _fine("pitch")


def t_fine_pages_paper():
    """まともなページ 16 通りを誤りにしない: paper"""
    _fine("paper")


def t_inspect_words():
    """検品用の写し（inspect.md）に、画面の文字・話す台本・段の数が、ページごとに入る"""
    root, out = deck({"one": '<section><h2>配る<b>前</b>に読む写しがある</h2><p>一つめの話</p><p>行を<br>分ける</p><p>Hello <b>world</b> <i>again</i></p><p data-step="1">後から出る話</p></section>'}), tmp()
    cfg = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    cfg["pages"][0]["talk"] = ["はじめの語り", "次の語り"]
    (root / "deck.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    cli("check", root, "--out", out, ok=0)
    md = (out / "inspect.md").read_text(encoding="utf-8")
    check(all(x in md for x in ("- 配る前に読む写しがある", "- 一つめの話", "- Hello world again", "- 行を 分ける", "- 後から出る話", "画面の段 2", "0. はじめの語り", "1. 次の語り")), md)


def t_slow_change():
    """ゆっくり変わる指定（transition）のある字を、薄い字と取り違えない"""
    root = deck({"a": "<section><style>p,p::after{transition:all .5s}</style><h2>普通の見出しがここにある</h2><p>普通の色の本文です。</p><p>二つ目の段落です。</p></section>"})
    check(not rules(inspect(root), "a"), "ゆっくり変わる指定を誤りにした")


def t_touching_labels():
    """図の中で、同じ大きさの別々の字が横にくっついていれば警告（続けて読める）。離れていれば黙る。大きさの違う数と単位は見ない"""
    svg = '<section><h2>題が決まる</h2><svg width="1600" height="300" viewBox="0 0 1600 300">{}</svg></section>'
    # 字の詰め（既定の palt）は切る: 字体ごとに詰め幅が違い、間が閾値をまたぐ。
    # near の位置は、Noto Sans JP・Hiragino Sans・Yu Gothic・sans-serif のどれで描いても、間が閾値の内側になる値
    text = '<text x="{}" y="150" style="font-size:var(--t-head);font-feature-settings:normal">{}</text>'
    rep = inspect(deck({"near": svg.format(text.format(0, "五月") + text.format(107, "六月")), "far": svg.format(text.format(0, "五月") + text.format(400, "六月")),
                        "unit": svg.format('<text x="0" y="150" style="font-size:var(--t-figure)">42</text><text x="112" y="150" style="font-size:var(--t-body)">分</text>')}))
    check([("text-overlap" in rules(rep, k, "warn")) for k in ("near", "far", "unit")] == [True, False, False], str([p["findings"] for p in rep["pages"]]))
    check("text-overlap" not in rules(rep, "near"), f"くっついた字を重なりの誤りにした: {rep['pages'][0]['findings']}")

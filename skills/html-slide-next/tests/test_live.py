"""画面の上の検査（checks/check.js・ADR 0010）: 手元の道具が無い場でも、deck.html だけで同じ結果が出る。"""
import json
import subprocess
from pathlib import Path

from common import EXAMPLE, check, cli, deck, png, tmp

BAD = {
    "over": '<section><h2>外へ出る文がある</h2><p style="position:absolute;left:1700px;top:500px;white-space:nowrap">右の端から外へ出ていく長い文</p></section>',
    "small": '<section><h2>読みにくい字がある</h2><p style="font-size:14px">小さすぎる字</p><p style="color:color-mix(in srgb,var(--ink) 25%,var(--bg))">薄すぎる字</p><p data-step="1" style="position:absolute;left:200px;top:800px">後から出る文</p></section>',
    "cross": '<section><h2>線が字にかかる</h2><svg width="900" height="300" viewBox="0 0 900 300"><line x1="0" y1="100" x2="900" y2="100" stroke="var(--ink)" stroke-width="6"/><text x="40" y="112" font-size="40">線の上の字</text></svg></section>',
    "under": '<section><h2>重なりがある</h2><p style="position:absolute;left:300px;top:400px">重なる一つめの文</p><p style="position:absolute;left:320px;top:410px">重なる二つめの文</p>'
             '<p style="position:absolute;left:300px;top:700px">隠れた文</p><div style="position:absolute;left:280px;top:680px;width:400px;height:90px;background:var(--surface)"></div></section>',
    "part": '<section><h2>部品が字にかかる</h2><img src="assets/p.png" data-gen-role="object" alt="" style="left:1200px;top:600px;width:500px;height:400px"><p style="position:absolute;left:1300px;top:760px">部品の上の字</p>'
            '</section>',
    "cards": "<section><h2>同じ箱が並ぶ</h2><div style='display:flex;gap:24px'>" + "<div style='background:var(--surface);padding:24px;width:360px;height:200px'>同じ箱の話</div>" * 3 + "</div></section>",
}


ONLY_HERE = {"off-taste-color", "off-taste-font", "off-taste-size"}         # CSS の元の文を読む規則。組み終えた 1 枚からは見ない


def probe(html: Path, shot: Path) -> dict:
    r = subprocess.run(["node", str(Path(__file__).with_name("live_probe.mjs")), str(html), str(shot)], capture_output=True, text=True, encoding="utf-8")
    check(r.returncode == 0, r.stderr)
    return json.loads(r.stdout)


def found(rep: dict) -> dict:
    return {p["id"]: sorted((f["rule"], f["level"], f["target"]) for f in p["findings"] if f["level"] != "info" and f["rule"] not in ONLY_HERE) for p in rep["pages"]}


def t_live_same():
    """開いた画面の上の検査は、手元の検査と同じ誤り・警告を出す（小さい窓・サンドボックスの枠・通信なし）。?check で重ね、Shift+C で閉じる。既定では出ない"""
    root, out = deck(BAD), tmp()
    png(root / "assets" / "p.png", (40, 60, 90))
    cli("build", root, "--out", out, "--format", "png", ok=2)
    want = found(json.loads((out / "inspect.json").read_text(encoding="utf-8")))
    got = probe(out / "deck.html", out / "live.png")
    check({r[0] for p in want.values() for r in p} >= {"stage-overflow", "small-text", "low-contrast", "figure-overlap", "text-overlap", "hidden-text", "part-overlap", "same-boxes"}, str(want))
    got["paper"] = got["print"]["rep"]
    for name in ("rep", "boxed", "paper"):
        have = found(got[name])
        check(have == want and got[name]["notes"] == [], "\n".join(f"{k}: 手元 {want[k]} ／ {name} {have[k]}" for k in want if want[k] != have[k]) + str(got[name]["notes"]))
    check(got["asked"] == [] and got["quiet"] and got["back"] == "small1", str({k: got[k] for k in ("asked", "quiet", "back")}))
    check(got["rows"] == sum(map(len, want.values())) + sum(f["level"] == "info" for p in got["rep"]["pages"] for f in p["findings"]) and got["marks"] > 0 and got["moved"] == "cards" and got["closed"], str({k: got[k] for k in ("rows", "marks", "moved", "closed")}))


def t_live_restore():
    """動きのあるページも手元と同じ最終の形で測り、終わったら動きを元に戻す。検査中のページ送りは受け付けない。#check でも開く"""
    root, out = deck({"first": "<section><h2>はじめのページがある</h2></section>", "move": """<section><h2>動く図がある</h2>
<style>@keyframes go{to{opacity:.6}} .p{width:80px;height:80px;background:var(--key);animation:go 1s infinite alternate}</style><div class="p"></div>
<svg width="1200" height="400" viewBox="0 0 1200 400"><text x="40" y="112" font-size="40">線が来る字</text><text x="40" y="312" font-size="40">線が去る字</text>
<line x1="0" x2="900" y1="20" y2="20" stroke="var(--ink)" stroke-width="6"><animate attributeName="y1" to="100" dur="2s" fill="freeze"/><animate attributeName="y2" to="100" dur="2s" fill="freeze"/></line>
<line x1="0" x2="900" y1="300" y2="300" stroke="var(--ink)" stroke-width="6"><animateTransform attributeName="transform" type="translate" to="0 80" dur="2s" fill="freeze"/></line></svg></section>"""}), tmp()
    cli("build", root, "--out", out, "--format", "png", ok=2)
    want = found(json.loads((out / "inspect.json").read_text(encoding="utf-8")))
    got = probe(out / "deck.html", out / "live.png")
    check([r[0] for r in want["move"]] == ["figure-overlap"], str(want))
    check(found(got["rep"]) == want == found(got["print"]["rep"]), str(found(got["rep"])) + str(want))
    check(got["held"] == {"a": "first", "b": "move", "last": True, "css": [["paused", 10300]], "svg": [True]} and got["hash"] == "#check" and got["print"]["back"] and got["printed"] == [0, 1], str({k: got[k] for k in ("held", "hash", "printed")}) + str(got["print"]["back"]))


def t_live_clean():
    """誤りの無い資料では、開いた画面の上でも 0 件（題材の 5 ページ・濃い地のテイスト）"""
    out = tmp()
    cli("build", EXAMPLE, "--out", out, "--taste", "pitch", "--format", "png", ok=0)
    got = probe(out / "deck.html", out / "live.png")
    check(got["rep"]["errors"] == got["rep"]["warnings"] == got["boxed"]["errors"] == 0, str(found(got["rep"])))

"""ページの描き方（mode）を 1 冊の中で混ぜる。1 枚絵のページ（image）。本物の Codex は呼ばない。"""
import json
import shutil
import os
import subprocess
import sys
from pathlib import Path

from common import ROOT, check, cli, deck, inspect, png, rules, tmp
from test_pictures import Studio

FIG = '<section><h2>図のページは、字がそのまま選べる</h2><p style="font-size:var(--t-lead)">図の中の文</p></section>'
ORDER = {"words": ["受付を、ひとつに", "窓口の案内"], "scene": "朝の広い受付に、案内の人が 1 人立っている"}


def mixed(**top) -> Path:
    root = deck({"b": FIG}, **top)
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    raw["pages"].insert(0, {"id": "a", "title": "受付をひとつにする", "mode": "image", "draw": ORDER})
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return root


def edit(root: Path, no: int, **kw) -> None:
    f = root / "deck.json"
    raw = json.loads(f.read_text(encoding="utf-8"))
    raw["pages"][no].update(kw)
    f.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")


def t_image_page():
    """1 枚絵のページを図解のページと混ぜて、1 回の build で出す: 指示に文字・場面・ブランドの色・テイストの画風が入る・絵は 16:9 で全面・ほかのページの字は選べる"""
    from PIL import Image
    st, root, out = Studio(), mixed(brand="#0b7a5b", taste="paper"), tmp()
    st("build", root, "--out", out, "--format", "pdf,png,pptx,thumbs")
    check(len(st.calls) == 1, f"{len(st.calls)} 枚")
    text = st.calls[0]["text"]
    for w in (*ORDER["words"], ORDER["scene"], "#0b7a5b", "図のページ"):
        check(w in text or w == "図のページ", f"指示に {w} が無い")
    from slidecore import tastes as T
    check(T.load("paper", root, "#0b7a5b").image_style in text, "テイストの画風の文が入っていない")
    s = st.slots(root)["a/page"]
    with Image.open(s["path"]) as im:
        check(im.size == (1920, 1080), str(im.size))
    for f in ("deck.html", "deck.pdf", "deck.pptx", "thumbs.png", "slides/slide-01.png", "slides/slide-02.png"):
        check((out / f).is_file(), f)
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    check(rep["errors"] == 0 and [p["mode"] for p in rep["pages"]] == ["image", "html"], str(rep))
    check("drawn-text" in rules(rep, "a", "info") and ORDER["words"][0] in (out / "inspect.md").read_text(encoding="utf-8"), "絵の中の文字を検品に出していない")
    with Image.open(out / "slides" / "slide-01.png") as im:
        check(im.convert("RGB").getpixel((5, 5)) == im.convert("RGB").getpixel((1900, 500)), "全面に敷けていない")
    html = (out / "deck.html").read_text(encoding="utf-8")
    check(ORDER["scene"] not in html and "受付を、ひとつに ／ 窓口の案内" in html, "描く指示が残っているか、代替テキストが無い")


def t_image_page_layers():
    """1 枚絵のページの直し: ほかのページ・テイスト・並びを替えても描き直さない。文字を替えたら描き直す。言葉で直せる。html に戻しても注文は残る"""
    st, root = Studio(), mixed()
    st("fill", root)
    edit(root, 1, title="ほかのページの題を直した")
    st("fill", root, "--taste", "pitch")
    check(not st.calls, "ほかのページ・テイストの変更で描き直した")
    st("revise", root, "--page", "1", "--note", "人を右に寄せる")
    check(len(st.calls) == 1 and "人を右に寄せる" in st.calls[0]["text"] and st.calls[0]["refs"] == 1, str(st.calls))
    edit(root, 0, draw={**ORDER, "words": ["受付は、ひとつ"]})
    st("fill", root)
    check(len(st.calls) == 1 and "受付は、ひとつ" in st.calls[0]["text"], "文字を替えたのに描き直さない")
    (root / "pages" / "a.html").write_text(FIG, encoding="utf-8")
    edit(root, 0, mode="html", file="pages/a.html")
    check(inspect(root, rc=0)["pages"][0]["mode"] == "html", "html に戻らない")
    st("fill", root, "--restyle")
    check(not st.calls, "html のページの注文を描いた")


def t_image_page_typed():
    """draw に台本の 1 枚（型とキー）を書ける。画像の枠・キャラ・レイアウトは参照画像に並ぶ。全ページの既定を image にもできる"""
    root = tmp()
    png(root / "assets" / "ref.png"), png(root / "assets" / "guide.png")
    (root / "lay.yaml").write_text("name: poster\ncomposition: 左に大きな題、右に絵\nparts:\n  corner: 右上の札\n", encoding="utf-8")
    raw = {"title": "試験", "mode": "image", "draw": {"style": "standard"}, "pages": [
        {"id": "a", "title": "件数は半分になった", "_characters": [{"name": "案内役", "image": "assets/guide.png", "pose": "指差し"}],
         "draw": {"type": "big-number", "headline": "件数は半分になった", "value": "48", "unit": "件", "side": [{"value": "96", "label": "前の月"}]}},
        {"id": "b", "title": "絵で見る", "draw": {"type": "figure", "headline": "絵で見る", "image": {"path": "assets/ref.png"}}},
        {"id": "c", "title": "題だけのページ", "draw": {"words": ["題だけのページ"], "layout": {"file": "lay.yaml", "parts": {"corner": "予告"}}}}]}
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    st = Studio()
    st("fill", root)
    by = {next(p["id"] for p in raw["pages"] if f"「{p['title']}」" in c["text"] or f"{p['title']}  ← このページ" in c["text"]): c for c in st.calls}
    check(set(by) == {"a", "b", "c"}, str(len(st.calls)))
    check(by["a"]["refs"] == 1 and "案内役" in by["a"]["text"] and '"48"' in by["a"]["text"], by["a"]["text"])
    check(by["b"]["refs"] == 1 and "添付の参照画像1" in by["b"]["text"], by["b"]["text"])
    check("左に大きな題" in by["c"]["text"] and "予告" in by["c"]["text"], by["c"]["text"])
    check(all("スタイル「standard」" in c["text"] for c in st.calls), "deck.json の draw.style が効かない")


def t_modes_errors():
    """描き方と注文の書き間違いは、そのページだけを誤りにして名指しする。省けば必ず html"""
    root = mixed()
    for draw, word in (({"word": ["x"]}, "知らないキー"), ({"words": []}, "words"), ({"type": "nope"}, "無い"), ({"type": ["statement"]}, "無い"), ({"type": "table", "headline": "x"}, "columns が無い"), ("x", "words")):
        edit(root, 0, draw=draw)
        rep = inspect(root, rc=2)
        f = [f for f in rep["pages"][0]["findings"] if f["rule"] == "draw"]
        check(f and word in f[0]["detail"] and not rules(rep, "b"), f"{draw}: {f}")
    edit(root, 0, draw=ORDER, mode="movie")
    check("deck" in rules(inspect(root, rc=2), "a"), "知らない mode を通した")
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    raw["mode"] = "movie"
    (root / "deck.json").write_text(json.dumps(raw), encoding="utf-8")
    check("mode は" in cli("check", root, "--out", tmp(), ok=2)[2], "資料の mode の誤りを名指ししていない")


IMAGE_CLI = [sys.executable, str(ROOT / "skills" / "image-slide" / "scripts" / "image_slide.py")]


def image_cli(*args, ok=None, env=None):
    r = subprocess.run([*IMAGE_CLI, *map(str, args)], capture_output=True, env={**os.environ, **(env or {})}, timeout=300)
    out, err = r.stdout.decode("utf-8"), r.stderr.decode("utf-8")
    check(ok is None or r.returncode == ok, f"rc={r.returncode}\n{out}\n{err}")
    return r.returncode, out, err


def t_image_entry():
    """image-slide の入口: `new` は mode を書き込んだ雛形を作る。同じ資料は、どの入口から呼んでも同じ検査になる。前の台本の口も動く"""
    root = tmp() / "deck"
    image_cli("new", root, "--title", "朝の受付", ok=0)
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    check(raw["mode"] == "image" and raw["pages"][0]["draw"]["words"] == ["朝の受付"] and not list((root / "pages").iterdir()), str(raw))
    cli("new", tmp() / "h", ok=0)
    a, b = tmp(), tmp()
    image_cli("check", root, "--out", a, ok=0), cli("check", root, "--out", b, ok=0)
    check((a / "inspect.json").read_bytes() == (b / "inspect.json").read_bytes(), "入口で結果が違う")
    old = ROOT / "skills" / "image-slide" / "examples" / "sample-pitch.json"
    check("5" in image_cli("check", "--script", old, ok=0)[1], "前の台本の口が動かない")


def t_convert():
    """前の台本を資料に読み替える: 画像・キャラを assets/ に写し、配色を持ち込み、そのまま検査が通る。1 ページだけ html に替えられる"""
    src, root = tmp(), tmp() / "deck"
    png(src / "images" / "s02-image.png"), png(src / "guide.png")
    (src / "s.json").write_text(json.dumps({"title": "前の台本", "theme": "forest", "footer": "窓口の案内", "slides": [
        {"type": "cover", "title": "朝の受付", "talk": ["はじめに"], "_visual": "広い受付", "_characters": [{"name": "案内役", "image": "guide.png"}]},
        {"type": "figure", "id": "map", "headline": "配置を変えた", "image": {"prompt": "配置の図"}, "transition": "fade", "_layout": {"name": "poster", "parts": {"corner": "予告"}}}]}, ensure_ascii=False), encoding="utf-8")
    png(src / "lay.png")
    (src / "lay.yaml").write_text("name: poster\ncomposition: 左に題\nreference: lay.png\nparts:\n  corner: 右上の札\n", encoding="utf-8")
    (root / "assets").mkdir(parents=True)
    (root / "assets" / "s02-image.png").write_bytes(b"mine")
    check("上書きしない" in image_cli("convert", root, "--script", src / "s.json", "--layout", src / "lay.yaml", ok=2)[2] and (root / "assets" / "s02-image.png").read_bytes() == b"mine", "先にあった素材を消した")
    root = tmp() / "deck"
    image_cli("convert", root, "--script", src / "s.json", "--layout", src / "lay.yaml", ok=0)
    check(str(src) not in (root / "deck.json").read_text(encoding="utf-8") and str(src) not in (root / "assets" / "layout1.yaml").read_text(encoding="utf-8"), "この機械での場所が残った")
    shutil.rmtree(src / "images")
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    a, b = raw["pages"]
    check(raw["brand"] == "brand.yaml" and raw["mode"] == "image" and a["talk"] == ["はじめに"] and "talk" not in a["draw"] and "transition" not in b["draw"], str(raw))
    check(b["id"] == "map" and b["draw"]["image"]["path"] == "assets/s02-image.png" and (root / a["_characters"][0]["image"]).is_file(), str(raw))
    st = Studio()
    st("fill", root)
    check(any(c["refs"] == 2 and "右上の札" in c["text"] and "予告" in c["text"] for c in st.calls), "レイアウトを写せていない")
    check("予告" in next(p for p in inspect(root, rc=0)["pages"] if p["id"] == "map")["said"], "部品の文字を検品に出していない")
    check(len(st.calls) == 2 and any("案内役" in c["text"] and "広い受付" in c["text"] for c in st.calls), str(len(st.calls)))
    (root / "pages").mkdir(exist_ok=True)
    (root / "pages" / "map.html").write_text(FIG, encoding="utf-8")
    edit(root, 1, mode="html", file="pages/map.html")
    check([p["mode"] for p in inspect(root, rc=0)["pages"]] == ["image", "html"], "混ぜられない")
    check("上書きしない" in image_cli("convert", root, "--script", src / "s.json", ok=2)[2], "あるものを上書きした")


LOGO = (10, 20, 120)


def t_image_logo():
    """1 枚絵のページのロゴ: 絵の画素を見て前の口と同じ位置に載せる。表紙は空いた角にだけ・本文は塞がっていても載せる。絵が無いうちは何も言わない。一部の描き直しでも残る。図解のページは変わらない"""
    from PIL import Image, ImageDraw
    root, out = tmp(), tmp()
    png(root / "logo.png", LOGO, (300, 44))
    words = {"words": ["朝の受付"], "scene": "受付"}
    pages = [{"id": i, "title": "朝の受付", "draw": d} for i, d in (("a", words), ("b", words), ("c", words), ("d", words))]
    (root / "deck.json").write_text(json.dumps({"title": "試験", "mode": "image", "footer": "窓口の案内", "logo": "logo.png", "page_numbers": False, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    said = cli("build", root, "--out", out, "--format", "png", "--no-fill", ok=1)
    check("ロゴを置く空き" not in said[1] + said[2], "絵が無いのに、空きが無いと言った")

    def busy(im):
        d = ImageDraw.Draw(im)
        for x in range(0, 1920, 8):
            d.rectangle((x, 940, x + 3, 1079), fill=(20, 20, 20))
    for pid, paint in (("a", None), ("b", busy), ("c", None), ("d", busy)):
        im = Image.new("RGB", (1920, 1080), (255, 255, 255))
        if pid == "a":                                       # 表紙の右下だけ塞ぐ → 左下へ
            ImageDraw.Draw(im).rectangle((1500, 1000, 1700, 1060), fill=(20, 20, 20))
        if paint:
            paint(im)
        (root / "assets" / "gen").mkdir(parents=True, exist_ok=True)
        im.save(root / "assets" / "gen" / f"{pid}-page.png")

    def at(no, x, y):
        with Image.open(out / "slides" / f"slide-{no:02d}.png") as im:
            return im.convert("RGB").getpixel((x, y))
    cli("build", root, "--out", out, "--format", "png", "--no-fill", ok=0)
    check(at(1, 130, 1042) == LOGO and at(1, 1790, 1042) != LOGO, "表紙のロゴが、空いた角に無い")
    check(at(2, 1790, 1026) == LOGO and at(3, 1790, 1026) == LOGO, "本文のロゴが右下に無い")
    cli("build", root, "--out", out, "--format", "png", "--no-fill", "--page", "c", ok=0)
    check(at(1, 130, 1042) == LOGO and at(3, 1790, 1026) == LOGO, "一部の描き直しで、ロゴが消えた")
    (root / "assets" / "gen" / "a-page.png").unlink()
    im = Image.new("RGB", (1920, 1080), (255, 255, 255))
    busy(im)
    im.save(root / "assets" / "gen" / "a-page.png")
    said = cli("build", root, "--out", out, "--format", "png", "--no-fill", ok=0)
    check("1枚目: ロゴを置く空き" in said[2] and at(1, 130, 1042) != LOGO, "塞がった表紙に載せた")


def t_image_footer():
    """1 枚絵のページのフッタは前の口の位置（上端が 1015px 前後）と濃さ。図解のページのフッタは変えない。字体は配る 1 枚に埋め込まない"""
    from PIL import Image, ImageChops
    root, out = tmp(), tmp()
    words = {"words": ["朝の受付"], "scene": "受付"}
    pages = [{"id": "a", "title": "表紙", "draw": words}, {"id": "b", "title": "絵", "draw": words},
             {"id": "c", "title": "図解", "mode": "html", "file": "pages/c.html"}]
    (root / "pages").mkdir()
    (root / "pages" / "c.html").write_text("<section><h2>図解</h2></section>", encoding="utf-8")
    (root / "deck.json").write_text(json.dumps({"title": "試験", "mode": "image", "footer": "MMMM HHHH", "page_numbers": False, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    (root / "assets" / "gen").mkdir(parents=True)
    for pid in "ab":
        Image.new("RGB", (1920, 1080), (255, 255, 255)).save(root / "assets" / "gen" / f"{pid}-page.png")
    cli("build", root, "--out", out, "--format", "png", "--no-fill", ok=0)

    def foot(no):
        with Image.open(out / "slides" / f"slide-{no:02d}.png") as im:
            part = im.convert("RGB").crop((100, 980, 700, 1079))
        box = ImageChops.difference(part, Image.new("RGB", part.size, part.getpixel((0, 0)))).convert("L").point(lambda v: 255 if v > 60 else 0).getbbox()
        return 980 + box[1], min(part.getdata(), key=sum)
    pic, diagram = foot(2), foot(3)
    check(1012 <= pic[0] <= 1020, f"絵のページのフッタの位置: {pic}")
    check(diagram[0] >= 1024 and sum(pic[1]) < sum(diagram[1]), f"図解のページのフッタが変わった: {diagram} / {pic}")
    html = (out / "deck.html").read_text(encoding="utf-8")
    check(html.count('class="qs-foot qs-foot-pic') == 1 and 'src:local("qs-foot-pic")' in html, "フッタのクラスか、字体の扱いが違う")
    check("qs-foot-pic が無い" not in (out / "inspect.md").read_text(encoding="utf-8"), "内部の字体の名前を知らせた")


def t_convert_same_order():
    """前の口に渡していた画風・絵の画風・ロゴ・テーマを convert に渡すと、描く指示が前の口と 1 字も違わない"""
    src, root = tmp(), tmp() / "deck"
    png(src / "logo.png", LOGO, (300, 44))
    (src / "t.yaml").write_text('background: "#fffdf8"\nink: "#111111"\nprimary: "#f5a623"\naccent: "#399dd1"\nmuted: "#555555"\nsurface: "#fff1d6"\n', encoding="utf-8")
    (src / "st.yaml").write_text("name: 研究\ntext: 落ち着いた資料の調子\n", encoding="utf-8")
    (src / "s.json").write_text(json.dumps({"title": "前の台本", "footer": "窓口の案内", "slides": [
        {"type": "cover", "title": "朝の受付"}, {"type": "statement", "headline": "受付を分ける"}]}, ensure_ascii=False), encoding="utf-8")
    same = ("--theme", src / "t.yaml", "--style", src / "st.yaml", "--image-look", "illustration", "--logo", src / "logo.png")
    image_cli("check", "--script", src / "s.json", "--prompts", src / "old", *same, ok=0)
    image_cli("convert", root, "--script", src / "s.json", *same, ok=0)
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    check(str(src) not in json.dumps(raw, ensure_ascii=False) and (root / raw["logo"]).is_file(), str(raw))
    new = Studio().slots(root)
    for no, pid in ((1, "p01"), (2, "p02")):
        check(new[f"{pid}/page"]["text"] + "\n" == (src / "old" / f"slide-{no:02d}.txt").read_text(encoding="utf-8"), f"{no} 枚目の指示が違う")
    check("資料全体を 1 枚" in image_cli("convert", tmp() / "x", "--script", src / "s.json", "--style", "infographic", ok=2)[2], "1 枚に凝縮する画風を通した")


def t_image_band():
    """1 枚絵の下端の帯に絵がはみ出したら、理由を添えて描き直す。回数が尽きたら受け取って知らせる。表紙は見ない"""
    body = {"type": "statement", "headline": "受付を分ける"}

    def studio(mode, *more, draw=body):
        root = tmp()
        (root / "deck.json").write_text(json.dumps({"title": "試験", "mode": "image", "draw": {"style": "standard"}, "pages": [
            {"id": "a", "title": "朝", "draw": {"type": "cover", "title": "朝"}}, {"id": "b", "title": "昼", "draw": draw}]}, ensure_ascii=False), encoding="utf-8")
        st = Studio()
        said = st("fill", root, "--page", "b" if draw else "a", *more, mode=mode)
        return st.calls, said
    calls, said = studio("band_first")
    check(len(calls) == 2 and sum("やり直しの理由" in c["text"] for c in calls) == 1 and "空いていないまま" not in said, f"{len(calls)}\n{said}")
    calls, said = studio("band")
    check(len(calls) == 2 and "空いていないまま" in said, f"{len(calls)}\n{said}")
    calls, _ = studio("band", "--retries", "0")
    check(len(calls) == 1, str(len(calls)))
    calls, _ = studio("band", draw=None)
    check(len(calls) == 1, "表紙を描き直した")


def t_bundled_samples():
    """同梱の見本 4 冊が、絵を描かずに、誤りも警告も無く書き出せる。入口（quick-slide の slide.py）は 3 つのスキルと同じ口"""
    import subprocess
    import sys
    from concurrent.futures import ThreadPoolExecutor
    decks = sorted((ROOT / "samples" / "decks").glob("*/deck.json"))
    check([d.parent.name for d in decks] == ["meeting", "mixed", "picture", "steps"], str(decks))

    def one(d):
        out = tmp()
        r = subprocess.run([sys.executable, str(ROOT / "skills" / "quick-slide" / "scripts" / "slide.py"), "build", str(d.parent), "--out", str(out), "--format", "png,pdf"], capture_output=True, timeout=300)
        return d.parent.name, r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace"), json.loads((out / "inspect.json").read_text(encoding="utf-8")) if (out / "inspect.json").is_file() else {}
    with ThreadPoolExecutor(2) as ex:
        for name, rc, said, rep in ex.map(one, decks):
            check(rc == 0 and rep.get("errors") == 0 and rep.get("warnings") == 0, f"{name}: rc={rc}\n{said}")

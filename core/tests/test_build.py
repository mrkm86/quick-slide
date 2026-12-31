"""組み立てと出力。"""
import json
import re
import shutil
import subprocess
from pathlib import Path

from common import CLI, EXAMPLE, ROOT, WEB, check, cli, deck, inspect, png, rules, run_probe, tmp
import isolated


def t_no_copies():
    """同じ中身のプログラムのファイルが、リポの 2 か所に無い（芯の 1 本を読む）"""
    seen = {}
    for top in ("core", "skills", "src", "web"):
        for f in (ROOT / top).rglob("*"):
            if f.suffix in (".py", ".mjs", ".js", ".css") and f.is_file() and f.stat().st_size > 200 and "node_modules" not in f.parts:
                seen.setdefault(f.read_bytes(), []).append(f.relative_to(ROOT).as_posix())
    twice = [v for v in seen.values() if len(v) > 1]
    check(not twice, str(twice))


def t_core_missing():
    """芯の無い所に入口だけを写したら、何が足りないかを言って rc=4"""
    import shutil
    import sys
    here = tmp()
    lone = here / "a" / "b" / "scripts" / "html_slide.py"
    lone.parent.mkdir(parents=True)
    shutil.copy(CLI, lone)
    r = subprocess.run([sys.executable, str(lone), "where"], capture_output=True)
    check(r.returncode == 4 and "共通の芯が無い" in r.stderr.decode("utf-8"), str(r))


def t_core_linked():
    """スキルのフォルダだけがリンクで置かれていても動く"""
    import sys
    here = tmp()
    try:
        (here / "link").symlink_to(CLI.parents[1], target_is_directory=True)
    except OSError:
        isolated.skip("リンクを作る権限が無い")   # Windows
    r = subprocess.run([sys.executable, str(here / "link" / "scripts" / "html_slide.py"), "where"], capture_output=True)
    check(r.returncode == 0 and "authoring.md" in r.stdout.decode("utf-8"), str(r))


def t_core_config():
    """道具の在りかと Codex: 共通の設定（slide）が先で、書いていないものは前からある html-slide の設定から補う。環境変数は SLIDE_CODEX が先"""
    import os
    import sys
    from slidecore import browser as B
    from slidecore import codex_run as X
    home = tmp()
    keys = {k: os.environ.pop(k, None) for k in ("HTML_SLIDE_CHROME", "HTML_SLIDE_NODE_MODULES", "SLIDE_CODEX", "HTML_SLIDE_CODEX", "QUICK_SLIDE_HOME")}
    try:
        os.environ["QUICK_SLIDE_HOME"] = str(home)
        for skill, text in (("html-slide", "chrome: /old/chrome\nnode_modules: /old/node\n"), ("slide", "chrome: /new/chrome\n")):
            (home / "engines" / skill).mkdir(parents=True)
            (home / "engines" / skill / "config.yaml").write_text(text, encoding="utf-8")
        cfg = B.core_cfg()
        check((cfg["chrome"], cfg["node_modules"]) == ("/new/chrome", "/old/node"), str(cfg))
        check(B._cfg(None)["chrome"] == "/old/chrome", "前の版の設定まで変わった")
        os.environ["HTML_SLIDE_CODEX"] = sys.executable
        os.environ["SLIDE_CODEX"] = "no-such-codex"
        check(X.find_cli({}) == sys.executable, "HTML_SLIDE_CODEX だけの呼び手に SLIDE_CODEX が効いた")
        try:
            X.find_cli({}, ("SLIDE_CODEX", "HTML_SLIDE_CODEX"))
        except X.CodexError:
            return
        raise AssertionError("SLIDE_CODEX が先に効いていない")
    finally:
        for k, v in keys.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def t_doc_links():
    """文書の相対のリンクが、すべて在るファイルを指す。`where` が出す場所も在る"""
    import re
    bad = []
    for f in [p for top in ("core", "skills", "docs", "samples") for p in (ROOT / top).rglob("*.md")] + list(ROOT.glob("*.md")):
        for m in re.finditer(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", f.read_text(encoding="utf-8")):
            if not re.match(r"[a-z]+:", m[1]) and "<" not in m[1] and not (f.parent / m[1]).exists():
                bad.append(f"{f.relative_to(ROOT).as_posix()}: {m[1]}")
    check(not bad, "\n".join(bad))
    _, o, _ = cli("where", ok=0)
    rows = [line.split(": ", 1)[1] for line in o.splitlines()]
    check(len(rows) > 8 and all(Path(p).exists() for p in rows), o)


def t_modes_share_the_frame():
    """描き方のスキルは、着手前に芯の指摘を、検品で芯の共通の章を読む。描き方の章は、芯の章に足すだけで番号が重ならない"""
    import re
    skills = ROOT / "skills"
    for name in ("html-slide", "image-slide", "motion-slide"):
        said = (skills / name / "SKILL.md").read_text(encoding="utf-8")
        check("core/FEEDBACK.md" in said and "core/INSPECTION.md" in said, f"{name} が、芯の指摘か検品の基準につながっていない")
    core = (ROOT / "core" / "INSPECTION.md").read_text(encoding="utf-8")
    seen = set(re.findall(r"^\| ([A-Z]-\d+) \|", core, re.M))
    check({"C-1", "E-1"} <= seen, str(seen))
    for name in ("image-slide", "motion-slide"):
        text = (skills / name / "INSPECTION.md").read_text(encoding="utf-8")
        own = set(re.findall(r"^\| ([A-Z]-\d+) \|", text, re.M))
        check(own and not own & seen and "core/INSPECTION.md" in text and f"skills/{name}/INSPECTION.md" in core, f"{name}: {own}")
        seen |= own


def t_example_three_tastes():
    """見本の 5 ページが、3 つのテイストで rc=0・PDF は 5 ページ・文字が選べる・PPTX のノートに台本"""
    from pptx import Presentation
    for taste in ("quiet", "pitch", "paper"):
        out = tmp()
        cli("build", EXAMPLE, "--taste", taste, "--out", out, ok=0)
        raw = (out / "deck.pdf").read_bytes()
        n = len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))
        check(n == 5, f"{taste}: PDF が {n} ページ")
        boxes = set(re.findall(rb"/MediaBox\s*\[([^\]]+)\]", raw))
        check(all(abs(float(b.split()[2]) - 960) < 1 and abs(float(b.split()[3]) - 540) < 1 for b in boxes), f"用紙の大きさ: {boxes}")
        check(b"/ToUnicode" in raw, "PDF の文字が選べない")
        from PIL import Image
        for i in range(1, 6):
            with Image.open(out / "slides" / f"slide-{i:02d}.png") as im:
                check(im.size == (1920, 1080), str(im.size))
        prs = Presentation(str(out / "deck.pptx"))
        check(len(prs.slides) == 5 and "11.5時間" in prs.slides[1].notes_slide.notes_text_frame.text, "ノート")
        check((out / "thumbs.png").is_file() and (out / "inspect.md").is_file(), "一覧")


def t_self_contained():
    """deck.html は 1 枚で完結する（外の参照・file:・スクリプトの混入が無い・CSP つき）。絵は data URI"""
    root = deck({"a": '<section><img src="assets/p.png" alt="" width="400"><p onclick="x()">本文の文</p><script>steal()</script><img src="https://example.com/x.png" alt=""></section>'})
    png(root / "assets" / "p.png")
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=2)
    t = (out / "deck.html").read_text(encoding="utf-8")
    check("data:image/png;base64," in t, "絵が埋め込まれていない")
    for bad in ("example.com", "steal()", "onclick", "file:", str(root), "qs.invalid", "https://"):
        check(bad not in t, f"{bad} が残っている")
    check("default-src 'none'" in t and t.count("<script") == 3, "CSP か、スクリプトの数")
    check((out / "slides" / "slide-01.png").is_file(), "誤りがあっても絵は出す")
    check(not (out / "deck.pdf").exists() and not (out / "deck.pptx").exists(), "頼んでいない出力がある")


def t_pages_do_not_mix():
    """同じ id・クラス・動きの名前を使う 2 ページが混ざらない。閉じ忘れの CSS も外へ漏れない"""
    page = '<section><style>.x{{color:{c}}} @keyframes k{{to{{opacity:1}}}} .x{{animation:k 1s}} {tail}</style><svg width="300" height="200"><defs><linearGradient id="g"><stop stop-color="{c}"/></linearGradient></defs><rect width="300" height="200" fill="url(#g)"/></svg><p class="x">このページの色の文</p></section>'
    root = deck({"one": page.format(c="#b00020", tail="} } p{font-size:200px"), "two": page.format(c="#0050b0", tail="")})
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=None)
    from PIL import Image
    px = []
    for i in (1, 2):
        with Image.open(out / "slides" / f"slide-{i:02d}.png") as im:
            px.append(im.convert("RGB").getpixel((200, 150)))
    check(px == [(0xb0, 0, 0x20), (0, 0x50, 0xb0)], f"グラデーションが混ざった: {px}")
    t = (out / "deck.html").read_text(encoding="utf-8")
    check('id="one--g"' in t and 'id="two--g"' in t and "@keyframes two--k" in t, "id か動きの名前が分かれていない")


def t_open_brackets():
    """括弧・引用符の閉じ忘れは、その指定の中で閉じる。後ろの規則にも、後ろのページにも漏れない"""
    red = "<section><style>section{background:rgb(1,2,3)} p{color:var(--bg)}</style><p>後ろのページの文</p></section>"
    bad = [".b{width:calc(100% - 20px;}", '.b::after{content:"x', ".b{background:url(a b;}", ".b:is(.c{top:0}", ".b{top:0)]}", ".b{content:'x\\", '.b{background:url(a ")";}']
    root = deck({k: v for i, css in enumerate(bad) for k, v in ((f"a{i}", f"<section><style>{css}</style><p class='b'>前のページの文</p></section>"), (f"b{i}", red))})
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=None)
    from PIL import Image
    for i, css in enumerate(bad):
        with Image.open(out / "slides" / f"slide-{i * 2 + 2:02d}.png") as im:
            check(im.convert("RGB").getpixel((900, 700)) == (1, 2, 3), f"{css} が後ろのページの指定を消した")
    r = subprocess.run(["node", "--input-type=module", "-e",
                        f'import {{scopeCss}} from {json.dumps((WEB / "cssfix.mjs").as_uri())};'
                        """console.log(scopeCss('.b{width:calc(100% - 20px;} .c{color:red}',"X",{ids:new Map(),prefix:"a--"}).css, scopeCss('.d{content:"x\\n} .e{color:red}',"X",{ids:new Map(),prefix:"a--"}).css)"""],
                       capture_output=True, text=True, encoding="utf-8")
    check("20px;);}" in r.stdout.replace(" ", "") and ".c{color:red;}" in r.stdout and 'content:"x"' in r.stdout and ".e{color:red;}" in r.stdout, r.stdout + r.stderr)


def t_page_parts():
    """<section> の外の <style> は書いた順。選択の部品の印はページごと。SVG の動きは PDF でも最後の形。影の DOM は取り除いて誤り"""
    pick = "<section><style>input[name='s']:checked{outline:1px solid} a[name=t]{top:0} [name^=choi]{top:1px}</style><input name='choice'><h2>選ぶ</h2><input type='radio' name='s' checked><input type='radio' name='s'></section>"
    root = deck({"order": "<style>section{background:rgb(9,9,9)}</style><style>section{background:rgb(1,2,3)}</style><section><p>順番の文</p></section>",
                 "r1": pick, "r2": pick,
                 "smil": '<section><svg width="1600" height="700"><rect width="1600" height="700" fill="rgb(200,0,0)" opacity="0"><animate attributeName="opacity" from="0" to="1" dur="20s" fill="freeze"/></rect></svg></section>',
                 "shadow": '<section><h2>影</h2><div><template shadowrootmode="open"><p>隠れた字</p></template></div></section>'})
    out = tmp()
    cli("build", root, "--out", out, "--format", "png,pdf", ok=None)
    t = (out / "deck.html").read_text(encoding="utf-8")
    check(t.index("rgb(9,9,9)") < t.index("rgb(1,2,3)"), "後ろの style が前に来た")
    check('name="r1--s"' in t and 'name="r2--s"' in t and '[name="r2--s"]:checked' in t and "a[name=t]" in t and '[name^="r2--choi"]' in t, "選択の名前がページで分かれていない")
    check("隠れた字" not in t and "script" in rules(inspect(root, rc=2), "shadow"), "影の DOM を通した")
    raw = (out / "deck.pdf").read_bytes()
    import zlib
    page = b"".join(zlib.decompress(s) for s in _streams(raw))
    check(re.search(rb"\.78\d* 0 0 rg", page) is not None, "SVG の動きで現れる図が PDF に無い")


def _streams(raw):
    import zlib
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        try:
            zlib.decompress(m[1])
        except zlib.error:
            continue
        yield m[1]


def t_names_are_per_page():
    """字体・変数・動きの名前はページごとに分ける（style 属性からも引ける）。一番外の section の id も引ける"""
    root = deck({"one": '<section id="me"><style>@font-face{font-family:"My Face";src:url(../assets/f.ttf)} @property --deg{syntax:"<angle>";inherits:false;initial-value:0deg} @keyframes k{to{--deg:9deg}}'
                        ' #me{background:rgb(1,2,3)} p{font-family:"My Face",serif;transform:rotate(var(--deg))}</style><p style="animation:k 1s;color:var(--bg)">この文の字体</p></section>'})
    (root / "assets" / "f.ttf").write_bytes(b"x")
    out = tmp()
    cli("build", root, "--out", out, "--format", "png")
    t = (out / "deck.html").read_text(encoding="utf-8")
    for want in ('font-family:"one--My Face"', '"one--My Face",serif', "@property --one--deg", "var(--one--deg)", "--one--deg:9deg", "animation:one--k 1s"):
        check(want in t, f"{want} が無い")
    r = subprocess.run(["node", "--input-type=module", "-e",
                        f'import {{scopeCss,collectNames}} from {json.dumps((WEB / "cssfix.mjs").as_uri())};'
                        'const c="@font-face{font-family: My  Face;src:url(a)} p{font-family:My Face , serif} b{font:700 20px/1.2 My Face} i{font-family:Not My Face}";'
                        'console.log(scopeCss(c,"X",{ids:new Map(),prefix:"a--",names:collectNames(c)}).css)'],
                       capture_output=True, text=True, encoding="utf-8")
    check(r.stdout.count('"a--My Face"') == 3 and "20px/1.2 " in r.stdout and '"a--My Face",serif' in r.stdout.replace(" ,", ",").replace(", ", ",") and "Not My Face" in r.stdout, r.stdout + r.stderr)
    from PIL import Image
    with Image.open(out / "slides" / "slide-01.png") as im:
        check(im.convert("RGB").getpixel((900, 700)) == (1, 2, 3), "section 自身の id の指定が効かない")


def t_rules_reach_the_section():
    """section・class・:scope・body・& と書いた規則は一番外の section 自身に効き、枠（ページ番号）には効かない"""
    wants = {"section{%s}": 1, ".me{%s}": 1, ":scope{%s}": 1, "body{%s}": 1, "&{%s}": 1, "@media all{&.me{%s}}": 1, "*{%s}": 1,
             "div{%s}": 0, "@scope (p){:scope{%s}}": 0}
    root = deck({f"r{i}": f'<section class="me"><style>{css % "outline:1px solid var(--key);background:rgb(1,2,3)"}</style><p style="color:var(--bg)">文</p></section>'
                 for i, css in enumerate(wants)})
    out = tmp()
    cli("build", root, "--out", out, "--format", "png")
    from PIL import Image
    for i, (css, hit) in enumerate(wants.items()):
        with Image.open(out / "slides" / f"slide-{i + 1:02d}.png") as im:
            check((im.convert("RGB").getpixel((900, 700)) == (1, 2, 3)) == bool(hit), f"{css} が section に{'効かない' if hit else '効いてしまう'}")
    r = subprocess.run(["node", "--input-type=module", "-e",
                        f'import {{scopeCss}} from {json.dumps((WEB / "cssfix.mjs").as_uri())};'
                        'console.log(scopeCss("html body .x{color:red}.a{&:hover{color:red}}","X",{ids:new Map(),prefix:"a--"}).css)'],
                       capture_output=True, text=True, encoding="utf-8")
    check("to (:scope>.qs-chrome)" in r.stdout and "[data-qs-section] .x{" in r.stdout and "&:hover{" in r.stdout, r.stdout + r.stderr)


def t_viewport_units():
    """vw・vh は舞台の px に直す（画面の大きさで組みが変わらない）"""
    r = subprocess.run(["node", "--input-type=module", "-e",
                        f'import {{scopeCss,fixInline}} from {json.dumps((WEB / "cssfix.mjs").as_uri())};'
                        'const c={ids:new Map(),prefix:"a--",onUrl:(u)=>null};'
                        'console.log(JSON.stringify([scopeCss(".a{width:50vw;height:10dvh;--m:{x:1}}.b{content:\\"}\\"}","#p-a",c).css,fixInline("width:10vw;}body{color:red",c)]))'],
                       capture_output=True, text=True, encoding="utf-8")
    check(r.returncode == 0, r.stderr)
    css, inline = json.loads(r.stdout)
    check("width:960px" in css and "height:108px" in css and '"}"' in css, css)
    check(inline.startswith("width:192px") and "body" not in inline, inline)


def t_deck_errors():
    """deck.json の誤り: 全体の誤りは rc=2、1 ページの誤りはそのページだけ札にして残りを描く"""
    root = deck({"a": "<section><p>一枚目の文</p></section>", "b": "<section><p>二枚目の文</p></section>"})
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    raw["pages"][1]["file"] = "pages/none.html"
    raw["pages"].append({"id": "a", "file": "../x.html", "title": "三枚目"})
    (root / "deck.json").write_text(json.dumps(raw), encoding="utf-8")
    rep = inspect(root, rc=2)
    check([bool([f for f in p["findings"] if f["level"] == "error"]) for p in rep["pages"]] == [False, True, True], str(rep["pages"]))
    check("page-file" in rules(rep, "b"), "ファイルが無い")
    for wrong in ({"title": ""}, {"taste": "no-such"}, {"pagess": []}, {"pages": []}, {"brand": {"primary": "blue"}}, {"logo": "none.png"}, {"logo_position": "middle"}):
        r2 = deck({"a": "<section><p>文</p></section>"}, **wrong)
        rc, _, e = cli("check", r2, "--out", tmp())
        check(rc == 2 and e.startswith("NG: "), f"{wrong}: rc={rc} {e}")
    cli("check", root / "none", ok=2)
    cli("build", root, "--out", root, ok=2)
    cli("build", root, "--format", "docx", ok=2)


def t_outputs_keep_others():
    """書き出しは、ほかの人のファイル・ページの正本・同じ名前の別の資料の出力を消さない。ページを減らせば、3 けたの番号の絵も残さない"""
    from slidecore import outputs as OUT
    page = "<section><h2>会議は {} 時間減る</h2><p>理由</p></section>"
    root = deck({"a": page.format(1)})
    out = tmp() / "o"
    (out / "slides").mkdir(parents=True)
    (out / "slides" / "mine.png").write_bytes(b"x")
    rc, o, e = cli("build", root, "--out", out, "--format", "pptx")
    check(rc == 0 and [p.name for p in (out / "slides").iterdir()] == ["mine.png"], f"{rc} {e}")
    (root / "draft").mkdir()
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    (root / raw["pages"][0]["file"]).rename(root / "draft" / "deck.html")
    raw["pages"][0]["file"] = "draft/deck.html"
    (root / "deck.json").write_text(json.dumps(raw), encoding="utf-8")
    rc, _, e = cli("build", root, "--out", root / "draft")
    check(rc == 2 and "draft/deck.html" in e and "会議は" in (root / "draft" / "deck.html").read_text(encoding="utf-8"), e)
    two, made = [], tmp()
    for n in (1, 2):
        at = tmp() / "report"
        shutil.copytree(deck({"a": page.format(n)}), at)
        rc, o, e = cli("build", at, env={"QUICK_SLIDE_HOME": str(made)})
        check(rc == 0, e)
        two.append(at)
    htmls = sorted(made.rglob("deck.html"))
    check(len(htmls) == 2 and {t for t in ("会議は 1 ", "会議は 2 ") for h in htmls if t in h.read_text(encoding="utf-8")} == {"会議は 1 ", "会議は 2 "}, str(htmls))
    cli("build", two[1], env={"QUICK_SLIDE_HOME": str(made)})
    check(len(list(made.rglob("deck.html"))) == 2, "書き出すたびに増える")
    for n in (7, 99, 100, 120):
        (out / "slides" / f"slide-{n:02d}.png").write_bytes(b"x")
    OUT.prune_pages(out / "slides", 99)
    check(sorted(p.name for p in (out / "slides").iterdir()) == ["mine.png", "slide-07.png", "slide-99.png"], "古い絵")


def t_review_keeps_pages():
    """review も、ページの正本がある所には書き出さない"""
    root = deck({"a": "<section><h2>正本の見出しがある</h2></section>"})
    (root / "out").mkdir()
    (root / "pages" / "a.html").rename(root / "out" / "deck.html")
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    raw["pages"][0]["file"] = "out/deck.html"
    (root / "deck.json").write_text(json.dumps(raw), encoding="utf-8")
    was = (root / "out" / "deck.html").read_bytes()
    cli("review", root, "--here", ok=2)
    check((root / "out" / "deck.html").read_bytes() == was, "正本を消した")


def t_review_keeps_others():
    """--out を省いた review も、同じ名前の別の資料の出力を消さない"""
    base = tmp()
    roots = []
    for side in ("x", "y"):
        root = deck({"a": f"<section><h2>{side} の見出しが決まる</h2></section>"})
        (base / side).mkdir()
        roots.append(root.rename(base / side / "report"))
    said = [cli("review", r, ok=0)[1] for r in roots]
    f = [Path(next(t for t in s.splitlines() if Path(t).is_absolute())) for s in said]
    check(f[0] != f[1] and all(side in (d / "deck.html").read_text(encoding="utf-8") for side, d in zip(("x の見出し", "y の見出し"), f)), str(f))


def t_rc4_without_browser():
    """Chrome が無ければ rc=4・前の出力に触らない"""
    out = tmp()
    (out / "deck.html").write_text("前の回", encoding="utf-8")
    rc, _, e = cli("build", EXAMPLE, "--out", out, env={"HTML_SLIDE_CHROME": str(out / "none")})
    check(rc == 4 and "Chrome" in e, f"rc={rc} {e}")
    check((out / "deck.html").read_text(encoding="utf-8") == "前の回", "前の出力を消した")


def t_chrome_parts():
    """枠: フッタとページ番号は濃いページで明るい色に・data-chrome=none で消える・ロゴは空いた角へ・読めなければ白いロゴ・透かし"""
    root = deck({"light": "<section><p>白い地のページ</p></section>",
                 "dark": '<section style="background:var(--ink)"><p style="color:var(--bg)">濃い地のページ</p></section>',
                 "busy": '<section><p style="position:absolute;right:130px;top:1005px">右下に文がある</p></section>',
                 "none": '<section data-chrome="none"><p>枠の無いページ</p></section>'},
                logo="assets/logo.png", logo_white="assets/white.png", watermark="社外秘")
    from PIL import Image, ImageDraw
    for n, c in (("logo", (20, 20, 60, 255)), ("white", (255, 255, 255, 255))):
        im = Image.new("RGBA", (300, 60), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse([0, 0, 299, 59], fill=c)
        im.save(root / "assets" / f"{n}.png")
    out = tmp()
    cli("build", root, "--out", out, "--format", "png")
    t = (out / "deck.html").read_text(encoding="utf-8")
    pages = t.split('<div class="qs-page"')[1:]
    check([p.count("qs-logo") for p in pages] == [1, 1, 1, 0], "ロゴの数")
    check([p.count('class="qs-foot') for p in pages] == [1, 1, 1, 0] and all("社外秘" in p for p in pages), "フッタか透かし")
    src = [re.search(r'qs-logo"[^>]*src="([^"]+)"', p) for p in pages[:3]]
    check(src[0].group(1) != src[1].group(1), "濃い地で白いロゴになっていない")
    left = [int(re.search(r'qs-logo"[^>]*style="left:(\d+)', p).group(1)) for p in pages[:3]]
    check(left[0] > 1500 and left[2] < 200, f"ロゴの場所: {left}")
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    check(not rules(rep, "light") and not rules(rep, "dark") and not rules(rep, "none"), str(rep["pages"]))


def t_new():
    """new は雛形を作り、そのまま check が通る。もうある資料は上書きしない"""
    d = tmp() / "deck"
    cli("new", d, "--title", "新しい題", "--taste", "paper", ok=0)
    inspect(d, rc=0)
    cli("new", d, ok=2)


def player_probe(html: Path, timeout: float = 300) -> subprocess.CompletedProcess:
    js = Path(__file__).with_name("player_probe.mjs")
    return run_probe(["node", str(js), str(html)], text=True, encoding="utf-8", timeout=timeout)


def t_player():
    """deck.html の再生: → でページ送り・data-step は 1 つずつ・← で戻る・?print で全ページ"""
    root = deck({"a": '<section><p>最初から出ている文</p><p data-step="1">一つめ</p><p data-step="2">二つめ</p></section>', "b": "<section><p>次のページの文</p></section>"})
    out = tmp()
    cli("build", root, "--out", out, "--format", "png", ok=0)
    r = player_probe(out / "deck.html")
    check(r.returncode == 0, r.stderr)
    got = json.loads(r.stdout)
    check(got["seq"] == ["a0", "a1", "a2", "b0", "a2", "a1"], str(got))
    check(got["print"] == 2 and got["scale"] == 0.5, str(got))


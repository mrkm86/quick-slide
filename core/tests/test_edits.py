"""言葉で受けた直し: 1 か所だけ直す・戻す・変わったページだけ描く・言い方の辞書（docs/adr/0041）。"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

from common import CLI, CORE, ROOT, check, cli, deck, png, tmp
import isolated
from test_pictures import Studio, runnable
from slidecore import cli as C
from slidecore import deckio as D
from slidecore import edit as E
from slidecore import layers as L
from slidecore import oscompat as OS

THREE = {"cover": '<section data-role="cover"><h1>窓口を、<br>ひとつにする</h1><p>来年度の案</p></section>',
         "fig": '<section><style>.b{color:var(--key-text)}</style><h2>待ち時間は 3 分の 1 になる</h2><p class="b">いまは <em>30</em> 分</p><svg width="400" height="80" viewBox="0 0 400 80"><text x="0" y="50" style="font-size:var(--t-body)">10 分</text></svg></section>',
         "end": "<section><h2>四月に始める</h2><ul><li>場所を決める</li><li>人を決める</li></ul></section>"}


def digest(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file() and ".slide" not in p.parts}


def t_edit_one_place():
    """文字の言い換え・テイスト・描き方・並びの直しは、当たるファイルと当たる鍵だけを変える。undo で 1 つずつ、元のバイトに戻る"""
    root = deck(THREE)
    start = [digest(root)]

    def did(op, files):
        E.apply(root, op)
        now = digest(root)
        check({k for k in set(now) | set(start[-1]) if now.get(k) != start[-1].get(k)} == set(files), f"{op}: {files} だけのはず")
        start.append(now)
    did({"do": "words", "page": 2, "item": 1, "to": "待ち時間は 1/3 <速い>"}, ["pages/fig.html"])
    check("待ち時間は 1/3 &lt;速い&gt;</h2>" in (root / "pages" / "fig.html").read_text(encoding="utf-8"), "書いた文字を HTML として扱った")
    did({"do": "words", "page": "fig", "layer": "figure", "item": 1, "to": "9 分"}, ["pages/fig.html"])
    before = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    did({"do": "set", "key": "taste", "value": "pitch"}, ["deck.json"])
    after = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    check({k for k in after if after[k] != before.get(k)} == {"taste"}, "テイストのほかも変わった")
    did({"do": "mode", "page": "cover", "value": "image", "draw": {"scene": "朝の受付"}}, ["deck.json"])
    d = D.load(root)
    check([p.mode for p in d.pages] == ["image", "html", "html"] and d.pages[0].drawn == ["窓口を、ひとつにする"], str(d.pages[0].drawn))
    did({"do": "mode", "page": 1, "value": "html"}, ["deck.json"])
    did({"do": "move", "page": "end", "to": 1}, ["deck.json"])
    did({"do": "add", "id": "extra", "title": "足したページ", "html": "<section><h2>足した</h2></section>", "after": 1}, ["deck.json", "pages/extra.html"])
    did({"do": "remove", "page": "fig"}, ["deck.json"])
    for want in reversed(start[:-1]):
        E.undo(root)
        check(digest(root) == want, "元のバイトに戻らない")
    try:
        E.undo(root)
        check(False, "戻すものが無いのに戻した")
    except D.DeckError:
        pass


def t_edit_together():
    """まとめて当てた直しは、undo 1 回で全部戻る。途中で断られたら、どれも当てない"""
    root = deck(THREE)
    was = digest(root)
    got = E.apply_all(root, [{"do": "words", "page": 1, "item": 1, "to": "短い題"}, {"do": "words", "page": 1, "item": 2, "to": "短い文"}, {"do": "words", "page": 3, "item": 1, "to": "始める"}, {"do": "set", "key": "taste", "value": "pitch"}])
    check(len(got) == 4 and E.count(root) == 1 and digest(root) != was, str(got))
    check("短い題" in E.undo(root) and digest(root) == was and not E.last(root), "1 回で戻らない")
    try:
        E.apply_all(root, [{"do": "words", "page": 1, "item": 1, "to": "短い題"}, {"do": "move", "page": 1, "to": 9}])
        check(False, "通した")
    except D.DeckError:
        check(digest(root) == was and not E.last(root), "断ったのに、途中まで当てた")


def refused(what, *args, **kw) -> str:
    try:
        what(*args, **kw)
    except D.DeckError as e:
        return str(e)
    raise AssertionError(f"通した: {args} {kw}")


def t_edit_many():
    """控えの上限より多い直しをまとめて当てても、断られたら全部戻り、当たれば undo 1 回で戻る。古い控えは、当て終えてから消す"""
    root = deck(THREE)
    was = digest(root)
    many = [{"do": "words", "page": 2, "item": 1, "to": f"案{'あ' * (i % 7)}{i}"} for i in range(E.KEEP + 5)]
    refused(E.apply_all, root, [*many, {"do": "move", "page": 1, "to": 9}])
    check(digest(root) == was and not E.count(root), "断ったのに、途中の形が残った")
    E.apply_all(root, many)
    E.undo(root)
    check(digest(root) == was, "1 回で戻らない")
    for i in range(E.KEEP):
        E.apply(root, {"do": "words", "page": 2, "item": 1, "to": f"案 {i}"})
    old = [d.name for d in E._entries(root)]
    refused(E.apply_all, root, [many[0], many[1], {"do": "move", "page": 1, "to": 9}])
    check([d.name for d in E._entries(root)] == old and len(old) == E.KEEP, "断った直しが、古い控えを消した")
    E.apply(root, many[0])
    check(len(E._entries(root)) == E.KEEP, "控えが増え続ける")


def t_undo_keeps_later_work():
    """直したあとに手で書き足した分は、undo で黙って消さない。--force なら戻す。まとめた直しでも同じ"""
    root = deck(THREE)
    was, f = digest(root), root / "pages" / "fig.html"
    E.apply_all(root, [{"do": "words", "page": 2, "item": 1, "to": "一つ目"}, {"do": "words", "page": 2, "item": 1, "to": "二つ目"}])
    f.write_text(f.read_text(encoding="utf-8").replace("</section>", "<p>書き足した</p></section>"), encoding="utf-8")
    check("pages/fig.html" in cli("undo", root, ok=2)[2] and "書き足した" in f.read_text(encoding="utf-8"), "書き足した分を消した")
    cli("undo", root, "--force", ok=0)
    check(digest(root) == was, "--force で戻らない")
    E.apply(root, {"do": "add", "id": "extra", "title": "足した", "html": "<section><h2>足した</h2></section>"})
    (root / "pages" / "extra.html").write_text("<section><h2>手で書いた</h2></section>", encoding="utf-8")
    refused(E.undo, root)
    check((root / "pages" / "extra.html").is_file(), "手で書いたページを消した")


def t_undo_stays_inside():
    """受け取った資料の控えが外のファイルを指していても、消さない・書き換えない"""
    root = deck(THREE)
    out = root.parent / f"{root.name}-outside.txt"
    gen = root.parent / "gen-0123abcd.png"                     # 描いた絵と同じ名前の、別の場所のファイル
    for f in (out, gen):
        f.write_text("大事", encoding="utf-8")
    h = root / ".slide" / "history" / "0001"
    h.mkdir(parents=True)
    (h / "0.txt").write_text("差し替え", encoding="utf-8")
    for name, kept in ((f"../{out.name}", None), (str(out), "0.txt"), (str(out), None), (str(gen), "0.txt"), ("pages/fig.html", "../../../deck.json")):
        (h / "note.json").write_text(json.dumps({"say": "x", "files": [{"file": name, "kept": kept}]}), encoding="utf-8")
        refused(E.undo, root)
        check(out.read_text(encoding="utf-8") == gen.read_text(encoding="utf-8") == "大事" and h.is_dir(), f"{name} に触った")
    (h / "note.json").write_text(json.dumps({"say": "x", "files": [{"file": str(out), "kept": None}, {"file": "pages/fig.html", "kept": "0.txt"}]}), encoding="utf-8")
    E.undo(root, force=True)
    check(out.is_file() and (root / "pages" / "fig.html").read_text(encoding="utf-8") == "差し替え", "--force で、外に触ったか、中を戻さなかった")
    out.unlink()
    gen.unlink()


def t_edit_at_once():
    """別のプロセスが同時に直しても、どちらの直しも残り、1 つずつ戻せる"""
    root = deck(THREE)
    was = digest(root)
    code = f"import sys; sys.path.insert(0, {str(CORE)!r}); from slidecore import edit as E\nfor i in range(8): E.apply({str(root)!r}, {{'do': 'set', 'key': sys.argv[1], 'value': f'{{sys.argv[1]}} {{i}}'}})"
    ps = [subprocess.Popen([sys.executable, "-c", code, k], stderr=subprocess.PIPE) for k in ("title", "footer")]
    said = [p.communicate(timeout=120)[1].decode("utf-8", "replace") for p in ps]
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    check(not any(p.returncode for p in ps) and raw["title"] == "title 7" and raw["footer"] == "footer 7" and len(E._entries(root)) == 16, f"{said} {raw}")
    for _ in range(16):
        E.undo(root)
    check(digest(root) == was, "元に戻らない")


def t_edit_stale():
    """描けなくなる値は書かない。見ていた文字・考えていたページが変わっていれば当てない"""
    root = deck(THREE)
    was = digest(root)
    for op in ({"do": "set", "key": "brand", "value": "青"}, {"do": "set", "key": "taste", "value": "neon"}, {"do": "words", "page": 3, "item": 2, "to": "札", "was": "人を決める"}):
        refused(E.apply, root, op)
    check(digest(root) == was and not E.count(root), "断ったのに書いた")
    seen = {p.id: E.mark(p.html) for p in D.load(root).pages}
    E.apply(root, {"do": "words", "page": "end", "item": 2, "to": "広い場所を決める"})
    check("書き換わった" in refused(E.apply_all, root, [{"do": "words", "page": "end", "item": 1, "to": "始める"}], seen=seen), "古い形への直しを当てた")
    E.apply_all(root, [{"do": "words", "page": "fig", "item": 1, "to": "短い"}], seen=seen)
    first = E.last_id(root)
    E.apply_all(root, [{"do": "words", "page": "fig", "item": 1, "to": "もっと短い"}], onto=first)
    check(E.count(root) == 2 and E.last_id(root) == first, "まとまらない")
    E.apply_all(root, [{"do": "words", "page": "fig", "item": 1, "to": "別の直し"}], onto="ちがう")
    check(E.count(root) == 3, "ほかの人の直しにまとめた")


def t_changed_says_what_it_drops():
    """変わったページだけを描く回は、古くなった PDF を消して、そう言う"""
    root = deck(THREE)
    cli("build", root, "--here", "--format", "png,pdf", ok=0)
    E.apply(root, {"do": "words", "page": 3, "item": 1, "to": "五月に始める"})
    said = cli("build", root, "--here", "--changed", ok=0)[2]
    check("deck.pdf" in said and "出し直す" in said and not (root / "out" / "deck.pdf").exists(), said)


def t_rebuild_keeps_current_files():
    """中身が同じなら、描き直しは、別の回が作った PDF を消さない（画面が、渡すために出した物を失わせない）"""
    root = deck(THREE)
    pdf = root / "out" / "deck.pdf"
    cli("build", root, "--here", "--format", "pdf", ok=0)          # 画像を出さない回のあとは、次の回が全部を描く
    was = pdf.read_bytes()
    for _ in range(2):                                             # 全部を描く回と、変わったページだけを描く回
        said = cli("build", root, "--here", "--changed", ok=0)[2]
        check(pdf.is_file() and pdf.read_bytes() == was and "消した" not in said, said)
    cli("build", root, "--here", "--format", "png,pptx", ok=0)     # 別の形を頼んだ回でも残る
    check(pdf.is_file() and (root / "out" / "deck.pptx").is_file(), "頼んでいない PDF が消えた")
    E.apply(root, {"do": "words", "page": 3, "item": 1, "to": "五月に始める"})
    cli("build", root, "--here", "--changed", ok=0)
    check(not pdf.exists() and not (root / "out" / "deck.pptx").exists(), "古くなった物が残った")


def t_rebuild_keeps_files_made_by_another_copy():
    """画面の常駐と会話の側が別の写しの芯を使っていても、同じ中身の PDF は「古い」にしない"""
    root = deck(THREE)
    pdf = root / "out" / "deck.pdf"
    other = tmp() / "web"                                        # 中身は同じで、日時だけ違う芯の web/
    shutil.copytree(CORE / "web", other, copy_function=shutil.copyfile)
    code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from slidecore import cli, partial; "
            "partial.WEB = Path(sys.argv[2]); sys.exit(cli.run('html-slide', sys.argv[3:]))")
    subprocess.run([sys.executable, "-c", code, str(CORE), str(other), "build", str(root), "--here", "--format", "png,pdf"], check=True, capture_output=True, timeout=300)
    was = pdf.read_bytes()
    said = cli("build", root, "--here", "--changed", ok=0)[2]
    check(pdf.is_file() and pdf.read_bytes() == was, f"別の写しが作った PDF が消えた: {said}")


def t_rebuild_keeps_files_it_cannot_judge():
    """控えの無い物（motion_slide.py video の mp4 など）と、控えた後で作り直された物は、資料より古いと分かるまで残す"""
    root = deck(THREE)
    out = root / "out"
    cli("build", root, "--here", "--format", "png,pdf", ok=0)
    (out / "deck.mp4").write_bytes(b"made elsewhere")            # 控えの無い動画
    (out / "deck.pdf").write_bytes(b"made again elsewhere")      # 控えた後で作り直した PDF
    for _ in range(2):
        cli("build", root, "--here", "--changed", ok=0)
        check((out / "deck.mp4").is_file() and (out / "deck.pdf").is_file(), "分からない物が消えた")
    time.sleep(0.05)
    E.apply(root, {"do": "words", "page": 3, "item": 1, "to": "五月に始める"})
    cli("build", root, "--here", "--changed", ok=0)
    check(not (out / "deck.mp4").exists() and not (out / "deck.pdf").exists(), "資料より古い物が残った")


def t_waiting_build_reads_the_newest():
    """順番を待っていた描き直しは、順番が来た時の資料を描く（古い中身で上書きして、新しい PDF を消さない）"""
    root = deck(THREE)
    out = root / "out"
    cli("build", root, "--here", "--format", "png", ok=0)
    with C.alone(out):
        waiting = subprocess.Popen([sys.executable, str(CLI), "build", str(root), "--here", "--changed", "--progress"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        for line in waiting.stderr:
            if "待っている" in line:
                break
        E.apply(root, {"do": "words", "page": 3, "item": 1, "to": "五月に始める"})
    rest = waiting.communicate(timeout=300)
    check(waiting.returncode == 0 and "五月に始める" in (out / "deck.html").read_text(encoding="utf-8"), f"待つ前に読んだ中身で描いた: {rest}")


def t_video_waits_for_the_build():
    """motion_slide.py video は、同じ出力の描き直しと順番を取り合う"""
    if not shutil.which("ffmpeg"):
        isolated.skip("ffmpeg が無い")
    root = deck(THREE)
    cli("build", root, "--here", "--format", "png", ok=0)
    with C.alone(root / "out"):
        video = subprocess.Popen([sys.executable, str(ROOT / "skills" / "motion-slide" / "scripts" / "motion_slide.py"), "video", str(root / "out" / "deck.html")], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            video.wait(4)
            check(False, f"順番を待たずに終わった: {video.communicate()}")
        except subprocess.TimeoutExpired:
            pass
        finally:
            video.kill()
            video.communicate()


def t_edit_title_follows():
    """見出しと同じ題を付けたページは、見出しを替えると題も替わる。別の題なら、そのまま"""
    root = deck({"a": ("<section><h2>長い見出しを書いた</h2></section>", {"title": "長い見出しを書いた"}), "b": "<section><h2>別の見出し</h2></section>"})
    for page in (1, 2):
        E.apply(root, {"do": "words", "page": page, "item": 1, "to": "短くした"})
    check([p.title for p in D.load(root).pages] == ["短くした", "b の題が決まる"], str([p.title for p in D.load(root).pages]))


def t_edit_guard():
    """1 つの層の差し替えで、ほかの層まで変わっていれば書き込まない。知らない直し・無いページ・読めなくなる直しも、元のまま"""
    root = deck(THREE)
    src, was = THREE["fig"], digest(root)
    bad = [("motion", src.replace("30", "25")), ("figure", src.replace("いまは", "")), ("figure", src.replace("</p>", "</p><p>増えた文</p>")), ("ground", src.replace('width="400"', 'width="500"')),
           ("picture", src.replace("10 分", "8 分")), ("text", src.replace('class="b"', 'class="c"')), ("text", src.replace("--key-text", "--accent-text")), ("motion", "ただの文")]
    ops = [{"do": "page", "page": 2, "layer": k, "html": v} for k, v in bad] + [{"do": "page", "page": 2, "layer": "text", "look": True, "html": src.replace("30", "40")},
           {"do": "erase"}, {"do": "words", "page": 9, "item": 1, "to": "x"}, {"do": "words", "page": 1, "item": 9, "to": "x"}, {"do": "words", "page": 1, "item": 1, "to": " "}, {"do": "set", "key": "pages", "value": []},
           {"do": "set", "key": "footer", "value": 3}, {"do": "mode", "page": 1, "value": "image"}, {"do": "move", "page": 1, "to": 9}, {"do": "add", "id": "fig", "title": "x", "html": "<section></section>"}]
    for op in ops:
        try:
            E.apply(root, op)
        except D.DeckError:
            check(digest(root) == was and not E.last(root), f"断ったのに書いた: {op}")
        else:
            check(False, f"通した: {op}")
    twice = deck({"a": '<section><h2>題が決まる</h2><p>同じ文</p><p>同じ文</p><svg viewBox="0 0 9 9"><rect width="5" height="5"/></svg></section>'})
    html = (twice / "pages" / "a.html").read_text(encoding="utf-8")
    try:
        E.apply(twice, {"do": "page", "page": 1, "layer": "figure", "html": html.replace("<p>同じ文</p>", "", 1).replace('width="5"', 'width="7"')})
        check(False, "同じ文の片方が消えたのに通した")
    except D.DeckError:
        pass
    good = [("motion", src.replace("<p class", '<p data-step="1" class')), ("text", src.replace("いまは", "今は").replace("<em>30</em>", "30")), ("figure", src.replace('<text x="0"', '<rect width="9" height="9"/><text x="20"')),
            ("figure", src.replace(src[src.index("<svg"):src.index("</svg>") + 6], '<div class="bar">10 分</div>')), ("ground", src.replace("<section>", '<section style="background:var(--surface)">'))]
    for layer, html in good:
        E.apply(root, {"do": "page", "page": 2, "layer": layer, "html": html})
        E.undo(root)
    check(digest(root) == was, "戻らない")


def t_layers_on_examples():
    """同梱の見本の全部のページで、番号の付いた文字をどれでも 1 つだけ替えられる"""
    n = 0
    for f in ROOT.glob("samples/decks/*/pages/*.html"):
        s = f.read_text(encoding="utf-8")
        items = L.read(s).items
        for i in items:
            m = L.words(s, i.layer, i.no, "新しい語")
            got = [x.text for x in L.read(m).items]
            check(not L.broken(s, m, i.layer) and len(got) == len(items) and sum(a != b.text for a, b in zip(got, items)) == 1, f"{f.name}: {i}")
            n += 1
    check(n > 100, str(n))


def t_changed_only():
    """`build --page`・`--changed` は、頼んだページと変わったページだけを描き、ほかは前の回の画像・検査を使う。テイストを替えたら全部描く。進みは 1 行の文"""
    root, out = deck(THREE), tmp()
    _, _, err = cli("build", root, "--out", out, "--progress", ok=0)
    check("進み: 3 ページ中 2 ページ目を確かめている" in err and "進み: PDF を書き出している" in err and "進み: できた。" in err and "進み: できた。誤り" not in err, err)
    pic = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in (out / "slides").glob("*.png")}
    cli("edit", root, "--page", 2, "--to", "待ち時間が減る", ok=0)
    said, err = cli("build", root, "--out", out, "--changed", "--progress", ok=0)[1:]
    check("描いたページ: 2" in said and "進み: 2 ページ目を確かめている" in err, said + err)
    now = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in (out / "slides").glob("*.png")}
    check([k for k in sorted(pic) if pic[k][0] != now[k][0]] == ["slide-02.png"] and pic["slide-02.png"][1] != now["slide-02.png"][1], "ほかのページまで描いた")
    check(not (out / "deck.pdf").exists() and "待ち時間が減る" in (out / "deck.html").read_text(encoding="utf-8"), "古い PDF が残ったか、HTML が古い")
    (root / "pages" / "end.html").write_text('<section><h2>四月に始める</h2><p style="font-size:9px">小さい</p></section>', encoding="utf-8")
    said = cli("build", root, "--out", out, "--page", "cover", ok=2)[1]
    rep = json.loads((out / "inspect.json").read_text(encoding="utf-8"))
    check("描いたページ: 1・3" in said and [len([f for f in p["findings"] if f["level"] == "error"]) for p in rep["pages"]] == [0, 0, 1], said)
    rep2 = json.loads((out / "inspect.json").read_text(encoding="utf-8")) if cli("build", root, "--out", out, "--changed", ok=2) else None
    check(rep2["errors"] == 1 and rep2["pages"][2]["findings"] == rep["pages"][2]["findings"], "描かなかったページの誤りが消えた")
    cli("edit", root, "--taste", "pitch", ok=0)
    check("描いたページ" not in cli("build", root, "--out", out, "--changed", ok=2)[1], "テイストを替えたのに、前の画像を使った")
    cli("build", root, "--out", out, "--page", 7, ok=2)


def t_changed_materials():
    """資料の中のどこに置いた画像でも、差し替えたら描き直す。`--page` でも、一緒に描き直すページの絵を描く"""
    pic = lambda w: subprocess.run([sys.executable, "-c", f"from PIL import Image; Image.new('RGB', (900, 500), {w!r}).save({str(root / '.media' / 'photo.png')!r})"], check=True)
    root, out = deck({"a": '<section><h2>朝が静かになる</h2><img src=".media/photo.png" alt="受付" style="width:900px"></section>', "b": "<section><h2>次の題</h2></section>"}, ), tmp()
    (root / ".media").mkdir()
    pic("#123456")
    st = Studio()
    st("build", root, "--out", out, "--format", "png")
    pic("#abcdef")
    check("描いたページ" not in st("build", root, "--out", out, "--changed"), "差し替えた画像を見ていない")
    check("描いたページ: なし" in st("build", root, "--out", out, "--changed"), "変わっていないのに描いた")
    (root / "pages" / "b.html").write_text('<section><h2>次の題</h2><img data-gen="朝の受付" data-slot="m" alt="受付" style="width:900px"></section>', encoding="utf-8")
    said = st("build", root, "--out", out, "--page", 1)
    check("描いたページ: 1・2" in said and "まだ描いていない" not in said, said)
    for i in "ab":                                   # 同じ注文の絵を 2 ページで使う
        (root / "pages" / f"{i}.html").write_text('<section><h2>次の題</h2><img data-gen="夕方の受付" data-slot="m" alt="受付" style="width:900px"></section>', encoding="utf-8")
    st("build", root, "--out", out, "--changed", "--no-fill", ok=1)
    said = st("build", root, "--out", out, "--page", 1)
    check("描いたページ: 1・2" in said and "まだ描いていない" not in said and len(st.calls) == 1, said)


def t_fill_one_page():
    """`fill --page` は、そのページの絵だけを描く"""
    pic = '<section><h2>次の題</h2><img data-gen="%s" data-slot="m" alt="受付" style="width:900px"></section>'
    root, st = deck({"a": pic % "朝の受付", "b": pic % "夕方の受付"}), Studio()
    check("fill: 1 枚描いた" in st("fill", root, "--page", 2) and len(st.calls) == 1 and "夕方の受付" in json.dumps(st.calls, ensure_ascii=False), str(st.calls)[:300])


def t_check_json():
    """`check --json` の stdout は、結果の JSON だけ"""
    root = deck({"a": '<section><h2>題が決まる</h2><p style="font-size:9px">小さい</p></section>'})
    rep = json.loads(cli("check", root, "--here", "--json", "--progress", ok=2)[1])
    check(rep["errors"] == 1 and rep["pages"][0]["findings"][0]["rule"] == "small-text", str(rep))


def t_here():
    """`--here` は、資料のフォルダの中だけに書く（データの置き場もキャッシュも書けない所で、絵のあるページまで通る）"""
    root = deck({**THREE, "pic": '<section><h2>朝の受付が静かになる</h2><img data-gen="朝の受付" data-slot="main" alt="受付" style="width:900px"></section>'})
    lock = tmp()
    (lock / "home").mkdir()
    os.chmod(lock, stat.S_IRUSR | stat.S_IXUSR)
    os.chmod(lock / "home", stat.S_IRUSR | stat.S_IXUSR)
    env = {"QUICK_SLIDE_HOME": str(lock / "home" / "qs"), "SLIDE_CACHE": str(lock / "cache")}
    st = Studio()
    try:
        st("build", root, "--here", "--format", "png,thumbs", env=env)
        check(len(list((root / "out" / "slides").glob("slide-0*.png"))) == 4 and len(list((root / ".slide" / "pictures").glob("gen-*.png"))) == 1, "出力か絵が、資料の中に無い")
        moved = root.with_name(root.name + "-moved")
        root.rename(moved)
        said = st("images", moved, "--here", env=env)
        check("・あり）" in said, f"資料を動かしたら、描いた絵を見失った: {said}")
        st("build", moved, "--here", "--changed", env=env)
        check(not st.calls, "もう描いた絵を、また描いた")
    finally:
        os.chmod(lock, 0o700)
        os.chmod(lock / "home", 0o700)


def t_undo_picture():
    """絵の直し（revise）も undo で戻る。直せなかったときは、戻すものを残さない"""
    root = deck({"pic": '<section><h2>朝の受付が静かになる</h2><img data-gen="朝の受付" data-slot="main" alt="受付" style="width:900px"></section>'})
    st = Studio()
    st("fill", root, "--here")
    f = next((root / ".slide" / "pictures").glob("gen-*.png"))
    was = f.read_bytes()
    st("revise", root, "--here", "--page", 1, "--note", "夜にする")
    now = f.read_bytes()
    f.write_bytes(b"later")
    cli("undo", root, ok=2)
    check(f.read_bytes() == b"later", "あとから差し替えた絵を消した")
    f.write_bytes(now)
    cli("undo", root, ok=0)
    check(f.read_bytes() == was, "絵が戻らない")
    with (root / ".slide" / f"{f.stem}.lock").open("a+b") as turn:
        check(OS.lock_nowait(turn.fileno()), "錠が残っている")
        check("直している途中" in cli("revise", root, "--here", "--page", 1, "--note", "朝にする", ok=2)[2], "同じ絵を同時に直させた")
    cli("revise", root, "--here", "--page", 1, "--note", "夜にする", ok=4)
    cli("undo", root, ok=2)


def t_painter():
    """描き手を差し替えられる: hand は注文だけを書いて、置いた絵が入る。Codex の中では、言わなくても hand。コマンドには注文を渡して描かせる"""
    from slidecore import painter as PT
    pic = '<section><h2>次の題</h2><img data-gen="朝の受付" data-slot="m" alt="受付" style="width:900px"></section>'
    root, st = deck({"a": pic}), Studio()
    for env in ({"SLIDE_PAINTER": "hand"}, {"CODEX_THREAD_ID": "x"}):
        said = st("fill", root, "--here", ok=1, env=env)
        check(not st.calls and "描く注文" in said, said)
    order = (root / ".slide" / "orders" / "a-m.md").read_text(encoding="utf-8")
    check("朝の受付" in order and "`assets/gen/a-m.png`" in order, order)
    st("fill", root, "--here", env={"CODEX_THREAD_ID": "x", "SLIDE_PAINTER": "codex"})
    check(len(st.calls) == 1, "codex と名指ししたのに、描いていない")
    root = deck({"a": pic})
    exe = tmp() / "paint.py"
    exe.write_text("#!/usr/bin/env python3\nimport json, sys\nfrom PIL import Image\na = json.load(sys.stdin)\nassert '朝の受付' in a['text'] and a['shape']\nImage.effect_noise((1200, 800), 90).convert('RGB').save(a['out'], 'PNG')\n", encoding="utf-8")
    exe.chmod(0o755)
    said = st("fill", root, "--here", env={"SLIDE_PAINTER": runnable(exe)})
    check(not st.calls and "fill: 1 枚描いた" in said and len(list((root / ".slide" / "pictures").glob("gen-*.png"))) == 1, said)
    check(PT.chosen({"painter": "hand"}) == "hand", "設定の painter を読まない")


def t_spill():
    """図形・画像・背景の直しに紛れて、テキストを消す指定・見出しの見た目を変える指定が入っていれば断る。図形の箱の寸法を変えるのは通す"""
    src = '<section><style>.bar{width:300px}.t{font-size:var(--t-body)}</style><h2 class="t">題</h2><div class="bar">10 分</div><p class="t">注記</p></section>'
    ok = [src.replace("300px", "500px"), src.replace(".bar{", ".bar{margin-left:40px;"), src.replace("</style>", ".bar:hover{opacity:.9}</style>"), src.replace("</style>", ".bar h2{color:red}.bar > p{display:none}</style>"), src.replace("</style>", ".bar{transform:scale(0.8);line-height:0.9}</style>")]
    for new in ok:
        check(L.broken(src, new, "figure") == [], new)
    for css in ("h2{display:none}", "section h2.t{visibility:hidden}", ".t{opacity:0}", "*{font-size:0}", "@media screen{p{display: none}}", "section{opacity:0}", "p{transform: scale(0)}", ".t{height:0;overflow:hidden}"):
        for layer in ("figure", "look", "ground"):
            check("テキストが見えるかどうか" in L.broken(src, src.replace("</style>", css + "</style>"), layer), f"{layer}: {css}")
    check(L.broken(src, src.replace('<p class="t">', '<p class="t" hidden>'), "look") == ["テキストが見えるかどうか"], "hidden")
    big = src.replace("</style>", "h2{font-size:90px}</style>")
    check(L.broken(src, big, "figure") == ["見出しの見た目"] and L.broken(src, big, "look") == [], str(L.broken(src, big, "figure")))
    check(L.broken(src, src.replace("題</h2>", "題</h2>").replace('<h2 class="t">', '<h2 class="t" style="color:red">'), "figure") == ["見出しの見た目"], "見出しの style")


def t_layer_names():
    """層の呼び名は、背景・画像・図形・テキスト・動き。口の値（英字の id）は変えない"""
    check(L.LAYERS == {"text": "テキスト", "figure": "図形", "picture": "画像", "ground": "背景", "motion": "動き"}, str(L.LAYERS))
    src = "<section><h2>題</h2><svg><text>図の字</text></svg></section>"
    check(L.broken(src, src.replace("題", "別の題").replace("<svg>", '<svg fill="red">'), "figure") == ["テキスト"], "層の呼び名")


def t_hand_each_slot():
    """手で置くときは、同じ指示の絵でも、枠の数だけ注文を書く"""
    pic = '<section><h2>{}の題</h2><img data-gen="朝の受付" data-slot="m" alt="受付" style="width:900px"></section>'
    root, st = deck({"a": pic.format("一"), "b": pic.format("二")}), Studio()
    st("fill", root, "--here", ok=1, env={"SLIDE_PAINTER": "hand"})
    check(sorted(p.name for p in (root / ".slide" / "orders").glob("*.md")) == ["a-m.md", "b-m.md"], "注文が足りない")


def t_stop_painting():
    """描いている途中で止められたら、描く子も止まって、待たずに終わる"""
    import signal, threading, time
    if os.name == "nt":
        isolated.skip("Windows は組（Job）ごと止まる。合図は届かない")
    root = deck({"a": '<section><h2>次の題</h2><img data-gen="朝の受付" data-slot="m" alt="受付" style="width:900px"></section>'})
    exe, mark = tmp() / "slow.py", tmp() / "pid"
    exe.write_text(f"#!/usr/bin/env python3\nimport os, time\nopen({str(mark)!r}, 'w', encoding='utf-8').write(str(os.getpid()))\ntime.sleep(120)\n", encoding="utf-8")
    exe.chmod(0o755)
    p = subprocess.Popen([sys.executable, str(ROOT / "skills" / "quick-slide" / "scripts" / "slide.py"), "fill", str(root), "--here"], env={**os.environ, "SLIDE_PAINTER": str(exe)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(300):
        if mark.is_file() and mark.read_text(encoding="utf-8"):
            break
        time.sleep(0.1)
    p.send_signal(signal.SIGTERM)
    check(p.wait(20) == 143, str(p.returncode))
    try:
        os.kill(int(mark.read_text(encoding="utf-8")), 0)
        check(False, "描く子が残っている")
    except ProcessLookupError:
        pass


def t_build_turns():
    """同じ資料を 2 つが同時に書き出しても、順番に書いて、どちらも通る"""
    from concurrent.futures import ThreadPoolExecutor
    root = deck(THREE)
    with ThreadPoolExecutor(2) as ex:
        got = [f.result() for f in [ex.submit(cli, "build", root, "--here", "--format", "png,thumbs", "--no-fill", "--progress") for _ in range(2)]]
    check([g[0] for g in got] == [0, 0] and len(list((root / "out" / "slides").glob("*.png"))) == 3, str([g[2][-300:] for g in got]))


def t_words_in_picture():
    """1 枚の絵のページも、絵の中の文字を番号で直せる。番号は draw.words の並び。置いた絵は外れて描き直しになり、undo で戻る。型で書いた注文と図は断る"""
    pic = lambda **d: ("", {"mode": "image", "draw": {"scene": "朝の受付", **d}})
    root = deck({"a": pic(words=["受付を、ひとつに", "窓口の案内", "4 月から"]), "b": ("", {"mode": "image", "title": "題だけの絵", "draw": {"scene": "夜の受付"}}),
                 "c": ("", {"mode": "image", "draw": {"type": "big-number", "headline": "待ち時間", "value": "12"}}), "d": pic(words="一つだけ")})
    raw = json.loads((root / "deck.json").read_text(encoding="utf-8"))
    raw["pages"][0]["title"] = "受付を、ひとつに"
    for s in raw["pages"]:
        s.pop("file", None)
    (root / "deck.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    put = root / "assets" / "gen" / "a-page.png"
    png(put, size=(1600, 900))
    rows = {r["id"]: r for r in json.loads(cli("layers", root, "--json", ok=0)[1])}
    check([(i["layer"], i["no"], i["text"]) for i in rows["a"]["items"]] == [("picture", 1, "受付を、ひとつに"), ("picture", 2, "窓口の案内"), ("picture", 3, "4 月から")], str(rows["a"]))
    check([i["text"] for i in rows["b"]["items"]] == ["題だけの絵"] and rows["c"]["items"] == [] and rows["c"]["words"] and [i["text"] for i in rows["d"]["items"]] == ["一つだけ"], str(rows))
    page = lambda n: json.loads((root / "deck.json").read_text(encoding="utf-8"))["pages"][n]
    _, o, e = cli("edit", root, "--page", 1, "--item", 3, "--to", "5 月から", ok=0)
    check(page(0)["draw"] == {"scene": "朝の受付", "words": ["受付を、ひとつに", "窓口の案内", "5 月から"]} and page(0)["title"] == "受付を、ひとつに" and "fill --page 1" in e, o + e)
    check(not put.exists(), "合わなくなった絵が残った")
    cli("undo", root, ok=0)
    check(put.is_file() and page(0)["draw"]["words"][2] == "4 月から", "戻らない")
    cli("edit", root, "--page", 1, "--to", "受付は、1 か所", ok=0)
    check(page(0)["title"] == "受付は、1 か所" and page(0)["draw"]["words"][0] == "受付は、1 か所", str(page(0)))
    cli("edit", root, "--page", 2, "--item", 1, "--to", "新しい題", ok=0)
    check(page(1)["draw"]["words"] == ["新しい題"] and page(1)["title"] == "新しい題" and page(1)["draw"]["scene"] == "夜の受付", str(page(1)))
    keep = (root / "deck.json").read_bytes()
    for args, word in ((("--page", 1, "--item", 4, "--to", "x"), "1〜3 番"), (("--page", 3, "--item", 1, "--to", "x"), "型"), (("--page", 1, "--item", 1, "--to", "x", "--layer", "figure"), "revise"),
                       (("--page", 1, "--item", 2, "--to", " "), "空"), (("--page", 1, "--item", 2, "--to", "窓口の案内"), "変わっていない"),
                       (("--op", json.dumps({"do": "words", "page": 1, "item": 2, "to": "x", "was": "別の文"})), "当てなかった")):
        check(word in cli("edit", root, *args, ok=2)[2], f"{args} を通した")
    check((root / "deck.json").read_bytes() == keep, "断ったのに書き換わった")


def t_hidden_pages():
    """隠したページは出力とページ番号から外れ、間に隠したページがあっても、直しは正しいページに当たる。undo で戻る。最後の 1 枚は隠せない"""
    root = deck(THREE)
    start = digest(root)
    order = lambda: [s["id"] for s in json.loads((root / "deck.json").read_text(encoding="utf-8"))["pages"]]
    shown = lambda: [(p.no, p.id) for p in D.load(root).pages]
    E.apply(root, {"do": "page-set", "page": "fig", "key": "hidden", "value": True})
    d = D.load(root)
    check(shown() == [(1, "cover"), (2, "end")] and [p.id for p in d.hidden] == ["fig"], str(shown()))
    check("隠してある" in refused(E.apply, root, {"do": "words", "page": "fig", "item": 1, "to": "x"}), "隠したページを直した")
    E.apply(root, {"do": "words", "page": 2, "item": 1, "to": "五月に始める"})
    check("五月に始める" in (root / "pages" / "end.html").read_text(encoding="utf-8"), "2 ページ目が、隠したページになった")
    E.apply(root, {"do": "mode", "page": 2, "value": "motion"})
    check(json.loads((root / "deck.json").read_text(encoding="utf-8"))["pages"][2]["mode"] == "motion", "描き方が別のページに当たった")
    E.apply(root, {"do": "move", "page": 2, "to": 1})
    check(shown() == [(1, "end"), (2, "cover")], str(order()))
    E.apply(root, {"do": "move", "page": "fig", "after": "end"})
    check(order() == ["end", "fig", "cover"], str(order()))
    E.apply(root, {"do": "move", "page": "cover", "after": 0})
    check(order() == ["cover", "end", "fig"], str(order()))
    E.apply(root, {"do": "add", "id": "extra", "title": "足した", "html": "<section><h2>足した</h2></section>", "after": "cover"})
    check(order() == ["cover", "extra", "end", "fig"], str(order()))
    check("使えない" in refused(E.apply, root, {"do": "add", "id": "fig", "title": "t", "html": "<section></section>"}), "隠した id を使い回した")
    E.apply(root, {"do": "remove", "page": "end"})
    check(order() == ["cover", "extra", "fig"], str(order()))
    E.apply(root, {"do": "remove", "page": "extra"})
    check("非表示にできない" in refused(E.apply, root, {"do": "page-set", "page": 1, "key": "hidden", "value": True}), "全部隠した")
    check("外せない" in refused(E.apply, root, {"do": "remove", "page": 1}), "出すページが無くなる")
    E.apply(root, {"do": "page-set", "page": "fig", "key": "hidden", "value": False})
    check(shown() == [(1, "cover"), (2, "fig")] and "hidden" not in (root / "deck.json").read_text(encoding="utf-8"), str(shown()))
    while E.last(root):
        E.undo(root)
    check(digest(root) == start, "元に戻らない")


def t_hidden_left_out_of_outputs():
    """隠したページは deck.html・画像・PDF・PPTX・ページ番号に出ない。前の回の絵は、出力のフォルダの外に控える"""
    root = deck(THREE)
    cli("build", root, "--here", ok=0)
    cli("edit", root, "--page", "fig", "--hide", ok=0)
    _, out, err = cli("build", root, "--here", ok=0)
    info = json.loads((root / "out" / "deck-info.json").read_text(encoding="utf-8"))
    html = (root / "out" / "deck.html").read_text(encoding="utf-8")
    check(info["pages"] == 2 and [s["id"] for s in info["scenes"]] == ["cover", "end"], out + err)
    check("待ち時間" not in html and len(list((root / "out" / "slides").glob("slide-*.png"))) == 2, "隠した中身が出力にある")
    check((root / ".slide" / "hidden" / "fig.png").is_file(), "一覧の絵の控えが無い")
    (root / ".slide" / "hidden" / "fig.png").unlink()                 # 一度も描いていない隠したページ（資料を写してきた直後など）
    cli("build", root, "--here", ok=0)
    check((root / ".slide" / "hidden" / "fig.png").is_file(), "控えの無い隠したページを描いていない")
    check(len(list((root / "out" / "slides").glob("slide-*.png"))) == 2 and "待ち時間" not in (root / "out" / "deck.html").read_text(encoding="utf-8"), "控えを描いて、出力に混ざった")
    check("隠したページ fig" in cli("layers", root, ok=0)[1], "会話の側から id が分からない")
    cli("edit", root, "--page", "fig", "--show", ok=0)
    check(len(D.load(root).pages) == 3, "出せない")

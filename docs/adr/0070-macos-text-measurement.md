# 0070 macOS の job だけで落ちる試験 2 件は、手元で字体を替えると同じ文言で再現する（CI の機体の字体は未確認）

- 状態: 調査の記録（2027-01-02）。製品と試験は直していない
- 関係: [ADR 0023](0023-ci-windows-first.md)（自動のテストは、まず Windows だけで回す）

## 結論

- 件 1（`t_chrome_check`）: **手元では、選ばれる字体で試験の結果が変わる**。製品の出力への害は、コードを読んだ範囲では見つからない。
- 件 2（`t_touching_labels`）: **両方**。手元では字体で試験の結果が変わり、製品の検査にも `Hiragino Sans` で見逃しがある（見逃しの定義と限界は件 2。`text-overlap` などの error への影響は未確認）。

対象は `b7ca760`、失敗したのは GitHub Actions の run `53204242244` の macOS の job。この job が取り出したのは `b7ca760` に PR の枝を merge した `e49ba4c` で、`b7ca760` との差は workflow と文書だけ。

**CI の機体で実際に使われた字体は、ログに出ておらず未確認。** 下の「確かめた事」は、ログを読んだ事と、手元で条件を作って再現した結果である。手元の再現は、CI で同じ事が起きたことの確定ではない。CI の実因を確定するには、CI の機体で字体を出す診断が要る。今回診断をしなかったのは、件ごとの判定と直す場所は、手元の再現とコードから言えるため。

## 件 1: `t_chrome_check`（`220 < 230.0`）

### 確かめた事

- ログ: `image-tests.log`（artifact `macos-image-tests-log`）の 71〜83 行。`test_logic.py` の 500 行で `見積もりが実際の幅より狭い: WWWWWWWWWW 220 < 230.0`。
- 字体の候補の順は `core/slidecore/oscompat.py` の `japanese_fonts("bold")`。22px での幅（`W`×10 / `MMMM 2026` / `資料のフッタ ABC`）は次のとおり（「流し直し方」の B）。幅は Pillow が raqm（複雑な組版の部品）を使えるかで少し変わる。CI の文言の `230.0` は、raqm を使わない組版の値と一致する。

| 順 | 字体 | 置き場 | raqm なし | raqm あり |
|---|---|---|---|---|
| 1 | Yu Gothic Bold | PowerPoint for Mac の同梱 | 200 / 142 / 185 | 201.1 / 140.5 / 184.8 |
| 2 | Hiragino Sans W6 | macOS の字体 | **230** / 159 / 191 | 232.8 / 156.8 / 191.2 |
| 3 | Hiragino Sans GB W3 | macOS の字体 | 220 / 147 / 189 | 221.3 / 148.3 / 188.1 |

- 製品と試験のファイルを変えず、候補を先頭から外して試験の関数を呼んだ結果（B）:

| 外した数 | 選ばれる字体 | raqm なし | raqm あり |
|---|---|---|---|
| 0 | Yu Gothic | 通る | 通る |
| 1 | Hiragino Sans W6 | **`220 < 230.0` で落ちる**（CI と同じ文言） | `220 < 232.8125` で落ちる |
| 2 | Hiragino Sans GB | 通る | `220 < 221.25` で落ちる |
| 3 | なし | 通る（比較が走らない） | 通る |

- 220 は実測ではなく、字体が無いときの見積もり（22px × 10 字。`compose.text_width(t, None)`）。
- 製品が見積もりを使うのは `compose.font_path()` が `None` のとき、つまりテーマの字体ファイルも候補も全部無いときだけ。呼び出し元（`image_slide.py`・`open_slide.py`・`image_page.py`・`core/slidecore/render.py`、その結果を受ける `pptx_out.py`）は、どれも `font_path` の結果を使う（コードから読んだこと）。
- 游ゴシックが無ければ W6 が選ばれ、フッタの枠は W6 の実測になる（raqm なしで、`W`×10 が 230px）。
- `compose.py` の `text_width` のコメント「半角の幅広い字（W・M）でも高さを超えない」は、W6 の `W` では成り立たない（1 字 約 23px > 22px）。
- コードから読んだこと（動かしていない）: `japanese_fonts` は Windows 以外では macOS の場所しか返さないので、Linux ではテーマの字体ファイルが無ければ見積もりになる。

### 候補（確かめていない事）

- CI の機体には PowerPoint が無く、W6 が選ばれ、Pillow は raqm を使っていなかった。手元の字体の版では、3 つの候補のうち `230.0` になるのは W6 の raqm なしだけ。

### 確かめられなかった事

- CI の機体で `font_path()` が選んだファイルと、raqm の有無。
- W6 で測った枠と、その PPTX を別の機械の PowerPoint が描いた結果との差。PPTX に入るのはテーマの字体の名前で、描く字体は開く機械しだい。

### 利用者の Mac で起き得るか

- 試験の失敗: PowerPoint を入れていない Mac で起き得る見立て（手元で候補を外して再現した。PowerPoint の無い実機では流していない）。
- 出力への害: コードを読んだ範囲では見つからない。W6 は macOS の字体なので、普通の Mac では見積もりに落ちない見立て。書き出した PPTX や PDF を開いて比べてはいない。

### 直すなら

小。`skills/image-slide/tests/test_logic.py` の `t_chrome_check` の末尾（見積もりが使われる条件に合わせて比べる）か、`skills/image-slide/scripts/compose.py` の `text_width`（見積もりを広げ、コメントを直す）。

## 件 2: `t_touching_labels`（`[[], [], []]`）

試験の `near` のページは、SVG に 58px の「五月の終わり」（x=0）と「六月」（x=328）を置き、横にくっついているという警告を期待する。

### 確かめた事

**中心の根拠。** `Hiragino Sans` では、「五月の終わり」の送り幅（`getComputedTextLength`。E）が **328** で、「六月」の開始位置 `x=328` と一致する。送りの上では間が 0 なのに、`core/web/check.js` は矩形の間を **12.6px** と測り、閾値 `0.2 × 58 = 11.6px` を超えたとして黙る（C）。

**「見逃し」の定義と限界。** ここでいう見逃しは、送りの上の間が 0 で、続けて読める配置なのに、警告が出ないことを指す。画素の矩形が検査の正解だとは示していない。`palt`（字の送りを詰める指定）が原因かは未検証。

**矩形の作り方を替えると、警告の有無が変わる。**

- 確かめた事: 写しの `check.js` で、字の横の矩形だけを `Range` の矩形（`r.left`・`r.width`）に替えると、`Hiragino Sans` のままで `near` の間は **0px** になって警告が出る。`far` と `unit` は黙ったまま（D）。
- コードから読んだ事: `check.js` は canvas で測った字の形を `r.width / t.w` の比で伸び縮みさせる。canvas の測定には `palt` が入らないので、送りが詰まった字は矩形が狭くなる見立て。`palt` を切った対照は流していない。
- D の限界: 送りの矩形に替えたので、間が 0 になるのは 328 = 328 の言い換えでもある。この替え方は切り分けのためのもので、そのまま直しにはならない。

**字体への依存。** SVG の `font-family` だけを替えた結果（C。`far`・`unit` はどれも黙ったまま）:

| 指定 | 1 つ目の矩形の幅 | 間 | `near` の警告 |
|---|---|---|---|
| 既定 / `Noto Sans JP` | 323.3 | 4.0 | 出る |
| `Hiragino Sans` | 314.7 | 12.6 | 出ない |
| `Hiragino Kaku Gothic ProN` / `sans-serif` | 312.6 | 14.8 | 出ない |
| `'Yu Gothic'`（この 1 名だけ） | 304.5 | 23.1 | 出ない |

- テイスト `quiet` の字体の列は `"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif`。手元では、追加で入れた `Noto Sans JP` が使われる（CDP の `CSS.getPlatformFontsForNode`）。この条件では試験が通る。
- `check.js` と試験を変えず、写しのテイストから `"Noto Sans JP"` を外すと、**`AssertionError: [[], [], []]`**（CI と同じ文言。A）。

**補強（画面の画素）。** 同じ字と位置を置いた単独の HTML を撮り、字の端の間を測った（E）。`Hiragino Sans` では、`check.js` の矩形の間 12.6px は画素の間 9px より約 3.6px 広い。ただし `check.js` の閾値は矩形の間に対する値なので、画素の間はそのままは比べられない。

| 指定 | 使われた字体 | 画素の間 | 見た目 |
|---|---|---|---|
| 既定 | Noto Sans JP | -1px | 「り」と「六」が接している |
| `Hiragino Sans` | Hiragino Sans W4 | 9px | 「五月の終わり六月」と続けて読める |

**ログ。** `core-tests.log`（artifact `macos-core-tests-log`）の 68〜81 行。`[[], [], []]` は `near`・`far`・`unit` の指摘の全件で、`near` には error の `text-overlap` も無い。同じ job で `check.js` の指摘を期待する試験は通っている（62 行 `t_broken_pages`、274 行 `t_part_overlap`、349 行 `t_brand_ground_and_logo`）ので、検査の経路全体が止まったわけではない。

### 候補（確かめていない事）

- CI の機体には `Noto Sans JP` が無く、`Hiragino Sans` で描かれた。
- Windows の job で通る（`windows` の job のログ 506 行）のは、`Noto Sans JP` か、幅の近い字体があるため。

### 確かめられなかった事

- CI の機体で使われた字体と、そのときの間。
- 同じ矩形を使う error の検査（`text-overlap`・`safe-margin`・`stage-overflow`・`box-overflow`）に、狭い矩形がどう響くか。
- `Noto Sans JP` が macOS に標準で入らないことは、手元の 1 台で見ただけ。

### 利用者の Mac で起き得るか

起き得る見立て（手元で字体を指定して確かめた。`Noto Sans JP` の無い実機では流していない）。`Noto Sans JP` は導入の手順で入らない任意の字体（`README.md` の「あると良いもの」）。機体にも、データの置き場の `fonts/` にも無い Mac では、`quiet`・`pitch` が `Hiragino Sans` で描かれる見立て。

この `near` の配置で出なくなるのは警告 1 件。検査の警告の有無で、資料の出力の絵は変わらない。

### 直すなら

- 製品: 中。`core/web/check.js` の字の矩形を作る所。`palt` で詰まった字が狭くなる見立てなので、先に `palt` を切った対照で確かめる。ほかの矩形の検査にも効くので、そちらも対照を置いて確かめる。
- 試験: 小。`core/tests/test_checks.py` の `t_touching_labels`（字体を固定するか、どの代わりの字体でも閾値の内側になる配置にする）。

## 流し直し方

bash で、使い捨ての端末の中で流す（`HOME` などを差し替える）。`REPO` にこのリポジトリの場所を入れる。Node・Chrome・Pillow は CI に版を合わせた。Python は 3.14 系の手元のもの（CI は 3.14.11）。macOS の版も CI と同じではない。

### 準備

```bash
: "${REPO:?このリポジトリの場所を入れる}"
T=$(mktemp -d)
mkdir -p "$T/src" "$T/root/home" "$T/root/tmp" "$T/root/data" "$T/root/cache"
: > "$T/root/.quick-slide-test-root"
git -C "$REPO" archive b7ca760 | tar -x -C "$T/src"
export T HOME="$T/root/home" TMPDIR="$T/root/tmp" QUICK_SLIDE_HOME="$T/root/data"
export SLIDE_CACHE="$T/root/cache/slide" IMAGE_SLIDE_CACHE="$T/root/cache/image" npm_config_cache="$T/root/cache/npm"
export QUICK_SLIDE_TEST_ROOT="$T/root" PYTHONDONTWRITEBYTECODE=1
export SLIDE_CONFIG= HTML_SLIDE_CONFIG= IMAGE_SLIDE_CONFIG= CODEX_HOME="$T/root/no-codex"
export HTML_SLIDE_CODEX="$T/src/core/tests/refuse_codex.py"; chmod +x "$HTML_SLIDE_CODEX"

python3 -m venv "$T/venv"
"$T/venv/bin/pip" install -q python-pptx==1.0.2 lxml==6.2.1 Pillow==13.0.0 PyYAML
npm install --silent --prefix "$T/node" --no-audit --no-fund puppeteer-core@26.3.0 node@22.24.0
export PATH="$T/venv/bin:$T/node/node_modules/.bin:$PATH" HTML_SLIDE_NODE_MODULES="$T/node/node_modules"
browsers install chrome-headless-shell@159.0.8154.112 --path "$T/chrome"
export HTML_SLIDE_CHROME="$(find "$T/chrome" -type f -name chrome-headless-shell -print -quit)"

cat > "$T/touching.py" <<'EOF'
import sys
sys.path.insert(0, "core/tests")
import isolated
sys.exit(isolated.run_case(lambda: __import__("test_checks").t_touching_labels))
EOF
```

### A. 試験を流す（そのまま・`Noto Sans JP` を外す）

1 つ目の命令は、`Noto Sans JP` が入っている機体では通る（入っていなければ、ここで落ちる見立て）。2 つ目は `[[], [], []]` で落ちる。

```bash
(cd "$T/src" && python "$T/touching.py"; echo "そのまま rc=$?")
cp -R "$T/src" "$T/nonoto"
sed -i.bak 's/--font-head:"Noto Sans JP",/--font-head:/; s/--font-body:"Noto Sans JP",/--font-body:/' "$T/nonoto/core/tastes/quiet/taste.css"
(cd "$T/nonoto" && python "$T/touching.py"; echo "外す rc=$?")
```

### B. 件 1: 候補の幅と、候補を外した結果

前半の 4 回は Pillow の既定の組版、後半の 4 回は raqm を使わない組版。raqm の無い環境では、前半と後半が同じ値になる。

```bash
cat > "$T/drop.py" <<'EOF'
import os, sys
sys.path[:0] = ["skills/image-slide/tests", "core/tests"]
import test_logic as L, isolated
from PIL import ImageFont
n = int(sys.argv[1])
if len(sys.argv) > 2:   # raqm を使わない組版にそろえる
    truetype = ImageFont.truetype
    ImageFont.truetype = lambda *a, **k: truetype(*a, **{**k, "layout_engine": ImageFont.Layout.BASIC})
if n == 0:
    for p in L.C.BOLD_FONTS:
        if os.path.isfile(p):
            f = ImageFont.truetype(p, 22)
            print(f.getname(), [f.getlength(t) for t in ("WWWWWWWWWW", "MMMM 2026", "資料のフッタ ABC")])
        else:
            print("なし", os.path.basename(p))
L.C.BOLD_FONTS = L.C.BOLD_FONTS[n:]
print("外した数", n, "->", os.path.basename(L.C.font_path({"font": "x", "font_files": {}}, {}) or "なし"), flush=True)
sys.exit(isolated.run_case(lambda: L.t_chrome_check))
EOF
for mode in "" basic; do for n in 0 1 2 3; do (cd "$T/src" && python "$T/drop.py" $n $mode; echo "rc=$?"); done; done
```

### C. 件 2: 字体ごとの矩形と間

```bash
cp -R "$T/src" "$T/probe"
cat > "$T/patch.py" <<'EOF'
import json, sys
p = "core/web/check.js"
s = open(p, encoding="utf-8").read()
def put(old, new):
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)
if sys.argv[1] == "dump":
    anchor = "    if (!a.svg || !b.svg || a.block === b.block || a.fs / b.fs"
    put(anchor, '    if (a.svg && b.svg && a.block !== b.block) add("info", "text-overlap", [a.el, b.el], "DBG " + JSON.stringify({ width: a.box[2], gap, limit: a.fs * 0.2 }), "-", a.box);\n' + anchor)
else:
    put("box = [r.left - t.l * kx, r.top + (t.fa - t.a) * k, Math.max(1, (t.l + t.r) * kx), Math.max(1, (t.a + t.d) * k)];",
        "box = [r.left, r.top + (t.fa - t.a) * k, r.width, Math.max(1, (t.a + t.d) * k)];")
open(p, "w", encoding="utf-8").write(s)
EOF
cat > "$T/near.py" <<'EOF'
import sys
sys.path[:0] = ["core/tests"]
import test_checks as C
fam = sys.argv[1]
style = (f"font-family:{fam};" if fam else "") + "font-size:var(--t-head)"
svg = '<section><h2>題が決まる</h2><svg width="1600" height="300" viewBox="0 0 1600 300">{}</svg></section>'
text = '<text x="{}" y="150" style="' + style + '">{}</text>'
unit = '<text x="0" y="150" style="font-size:var(--t-figure)">42</text><text x="112" y="150" style="font-size:var(--t-body)">分</text>'
rep = C.inspect(C.deck({"near": svg.format(text.format(0, "五月の終わり") + text.format(328, "六月")),
                        "far": svg.format(text.format(0, "五月") + text.format(400, "六月")),
                        "unit": svg.format(unit)}))
print(fam or "(既定)", "near/far/unit の警告:", ["text-overlap" in C.rules(rep, k, "warn") for k in ("near", "far", "unit")])
for f in rep["pages"][0]["findings"]:
    if f["detail"].startswith("DBG"):
        print("  ", f["detail"])
EOF
(cd "$T/probe" && python "$T/patch.py" dump && for f in "" "'Noto Sans JP'" "'Hiragino Sans'" "'Hiragino Kaku Gothic ProN'" "sans-serif" "'Yu Gothic'"; do python "$T/near.py" "$f"; done)
```

### D. 件 2: 矩形の幅の測り方だけを替える

`near/far/unit` が `[True, False, False]`、間が 0 になる。

```bash
cp -R "$T/probe" "$T/range"
(cd "$T/range" && python "$T/patch.py" range && python "$T/near.py" "'Hiragino Sans'")
```

### E. 件 2: 送り幅と画素の間

```bash
cat > "$T/px.mjs" <<'EOF'
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
const at = createRequire(process.env.HTML_SLIDE_NODE_MODULES + "/x.js").resolve("puppeteer-core");
const puppeteer = (await import(pathToFileURL(at))).default;
const browser = await puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: "shell", pipe: true });
try {
  for (const [key, family] of [["default", "'Noto Sans JP','Hiragino Sans','Yu Gothic',sans-serif"], ["hiragino", "'Hiragino Sans','Yu Gothic',sans-serif"]]) {
    const page = await browser.newPage();
    await page.setViewport({ width: 900, height: 300 });
    await page.setContent(`<!doctype html><meta charset="utf-8"><body lang="ja" style="margin:0;background:#fff;font-family:${family};font-feature-settings:'palt';line-break:strict;word-break:auto-phrase"><svg width="900" height="300" style="display:block"><text id="a" x="20" y="150" style="font-size:58px">五月の終わり</text><text id="b" x="348" y="150" style="font-size:58px">六月</text></svg>`);
    await page.evaluate(() => document.fonts.ready);
    const cdp = await page.createCDPSession();
    await cdp.send("DOM.enable");
    await cdp.send("CSS.enable");
    const { root } = await cdp.send("DOM.getDocument");
    const used = [];
    for (const id of ["a", "b"]) {
      const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector: "#" + id });
      used.push((await cdp.send("CSS.getPlatformFontsForNode", { nodeId })).fonts.map((f) => f.postScriptName));
    }
    const advance = await page.evaluate(() => document.getElementById("a").getComputedTextLength());
    console.log(key, JSON.stringify({ used, advance }));
    for (const id of ["a", "b"]) {
      await page.evaluate((only) => { for (const e of document.querySelectorAll("text")) e.style.visibility = e.id === only ? "visible" : "hidden"; }, id);
      await page.screenshot({ path: `${process.env.T}/${key}-${id}.png` });
    }
    await page.close();
  }
} finally {
  await browser.close();
}
EOF
node "$T/px.mjs"
python - <<'EOF'
import os
from PIL import Image, ImageOps
for key in ("default", "hiragino"):
    box = {i: ImageOps.invert(Image.open(f"{os.environ['T']}/{key}-{i}.png").convert("L")).point(lambda v: 255 if v > 64 else 0).getbbox() for i in "ab"}
    print(key, "画素の間", box["b"][0] - box["a"][2])
EOF
```

## 診断もできる

CI の機体の字体を確定させたくなった場合は、macOS の job で次を出せば足りる。

- `compose.BOLD_FONTS` の各候補の有無・`getname()`・上の 3 つの文字列の幅、`font_path()` の結果、`PIL.features.check("raqm")`
- `near` の 2 つの字の `CSS.getPlatformFontsForNode`、`check.js` の矩形・間・閾値
- 機体と利用者の字体フォルダの `Noto Sans JP` の有無

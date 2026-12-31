---
name: quick-slide
description: スライド・資料を頼まれたら、まずここ。会話の続きから 1 冊作り、言葉で直す。図解（html-slide）・1 枚の絵（image-slide）・順に出る動き（motion-slide）を中身に合わせて選び、1 冊の中で混ぜる。「スライドにして」「資料にまとめて」「プレゼンを作って」「提案書にして」「ピッチ資料にして」「〇〇について 5 ページで」「表紙は絵で、中は図解で」と言われたら、ツール名が出なくても使う。作った資料への「3 ページ目の見出しを短く」「全体をピッチ向けに」「この 1 枚だけ絵にして」「元に戻して」も受ける。画面も開ける（open-slide に出したデッキ）。口頭の短い指示だけで進められる。PDF・画像・1 枚で完結する HTML・画像を貼った PPTX・動画で渡す。Quick Slide の導入と更新もここ。
---

# quick-slide — 話しながら 1 冊作る

中身を聞いて、見せ方を選び、作って見せて、言葉で直す。描くのは 3 つの描き方で、資料のフォルダの形も入口も同じ。**1 冊の中で、ページごとに混ぜてよい。**

> **着手前に読む**: [`html-slide/references/authoring.md`](../html-slide/references/authoring.md)（ページの書き方。最初の 1 ページを書く前に必ず）・[`checks.md` の「検査の後」](../../core/references/checks.md#検査の後)（自分で直す決まりと、人に言う事・言わない事）
> **要るときに読む**: 絵のページ → [`image-slide`](../image-slide/SKILL.md)／順に出すページ → [`motion-slide の書き方`](../motion-slide/references/authoring.md)／動きで分からせるページ → [`motion.md`](../motion-slide/references/motion.md)／これから作る図解を open-slide の画面に出す（画面用の作り直しをはっきり頼まれたときも） → [`html-slide の open-slide の書き方`](../html-slide/references/open-slide.md)／言葉での直し → [`edits.md`](../../core/references/edits.md)／検査の直し方 → [`checks.md`](../../core/references/checks.md)／道具が無い場 → [`without-tools.md`](../../core/references/without-tools.md)
> **別の用事**: 導入と更新・Windows と Codex での注意・無くなった前の画面のこと → [`references/setup.md`](references/setup.md)
> **出荷検品**: [`INSPECTION.md`](../../core/INSPECTION.md)（共通の章と、描き方ごとの章への案内）

入口は `python3 <このスキルのフォルダ>/scripts/slide.py <入口> …`（Windows では `py -3`。`--help` で全部。動画の細かい指定をする `video` と、画面を開く `open-slide` もこの入口）。リンクが切れて読めないときは、`where` が在りかを絶対パスで出す。

## 1. 聞くのは最大 2 つ

1. **誰に、何を伝える資料か**
2. **素材はどこか**（ファイル・この会話・調べてほしい）

会話から分かることは聞かない。枚数・見た目・色・形式は、下の既定で進めて、**できたものを見せてから**直しを受ける。

| 決めること | 既定 |
|---|---|
| 枚数 | 言われなければ 5〜8 ページ |
| 描き方 | 図解（`html`） |
| テイスト | `quiet`。承認や出資を取りに行く・大きな画面で見せる → `pitch`。配って読ませる → `paper` |
| 色 | 言われた色・ロゴのファイルがあれば `brand` に。無ければ `#1c4fd6` |
| 渡す形 | PDF とページの画像と、1 枚で開ける HTML |

## 2. 描き方を選ぶ

| 描き方 | 選ぶとき | 言われ方の例 |
|---|---|---|
| **図解** `html`（既定） | 正確に説明する・数字がある・何度も直す・PDF で渡す | 「図解で」「報告に」 |
| **1 枚の絵** `image` | 表紙・章の扉・締め・場面を見せるピッチ | 「絵で」「ワクワクする感じで」 |
| **動き** `motion` | 話す順に見せたい・変わっていく途中を見せたい・画面で発表する | 「順に出して」「動きで分かるように」 |

- **利用者が言えば従う。** 迷ったら図解にし、混ぜたほうが良さそうなら案として添える
- 表紙が要らなければ、`new` が作った `pages/01-cover.html` と、`deck.json` の表紙の行を消す。表紙を絵にするときは、`pages/01-cover.html` を消し、`deck.json` の表紙から `file` を外して `mode` と `draw` を書く
- 絵は 1 枚に 1〜2 分かかり、文字を後から選べない。数字の多いページは絵にしない
- 動きは 2 通り。**「変わっていく途中を見ないと、分からない話か？」** がはい（途中に理由がある）なら、動きで分からせる（[`motion.md`](../motion-slide/references/motion.md)。1 冊に 1〜3 ページだけ）。前と後を並べれば分かる話は、順に出す

「絵で表紙を、中は図解で、3 ページ目だけ順に出るように」なら、`deck.json` はこうなる（全文は見本 [`samples/decks/mixed`](../../samples/decks/mixed/deck.json)）:

```json
{
  "title": "受付をひとつにする", "taste": "quiet", "brand": "#0b7a5b",
  "pages": [
    {"id": "cover", "mode": "image", "title": "受付を、ひとつに",
     "draw": {"words": ["受付を、ひとつに", "窓口の見直しの提案"], "scene": "朝の明るい受付の広間。案内の人が 1 人、来た人に手で方向を示している。左側は空いた壁"}},
    {"id": "now", "file": "pages/02-now.html", "title": "いまは3つの窓口で、合わせて42分かかっている"},
    {"id": "flow", "mode": "motion", "file": "pages/03-flow.html", "title": "1回の受付で、3つの用事が順に片づく",
     "talk": ["受付は 1 回です。", "まず、申請を受け取ります。", "確かめる間に、相談します。", "用意のできた物を渡します。"]}
  ]
}
```

`mode` を省いたページは図解。`talk` は話す台本で、順に出すページでは段ごとの配列（最初の画面 → 1 段目 → …）にする。

## 3. 作る

1. **`new <フォルダ> --title "…" [--taste …] [--brand …]`**。フォルダは、いまの作業フォルダの中に作る
2. **筋を決める。** ページごとに「主張の 1 文」と「何で見せるか」を決めて `deck.json` に並べる。**数字・固有の名前・主張は、素材と会話にあるものだけ。** 足りなければ、数字の無い見せ方にする
   - 人に配る大事な資料なら、この並びを短く見せて一度確かめる。急ぎや自分用なら、そのまま進む
3. **ページを書く。** [`authoring.md`](../html-slide/references/authoring.md) に沿って `pages/*.html` を 1 枚ずつ。同じ組み方を続けない
4. **`build <フォルダ> --here --progress --format png,thumbs --no-fill`** → 誤り（`NG:`）と警告を自分で直す → もう一度。直したあとは `--changed` を付けると速い
5. **画像を自分の目で見る**（`out/thumbs.png` と `out/slides/`）。主役が弱い・片側が空いている・図の長さが数字と合わない、は検査に出ない
6. 絵のページがあれば `fill <フォルダ> --here`（枠を使う。Codex のログインが要る）。描けたら **`build <フォルダ> --here --changed --no-fill`** で資料に入れ直し、絵の中の文字が一字一句合っているかを見る
7. **見せる。** `build <フォルダ> --here --no-fill --format pdf,png,thumbs` で渡す形までそろえ（`rc=0` か、絵が仮の面なら 1）、`out/deck.html` と `out/deck.pdf` の場所を伝え、「何を・何ページで・どんな調子で作ったか」を 2 文で言う。検査の話はしない。決めてほしい事があれば、問いを 1 つ添える（どちらも「検査の後」のとおり）

- `--here` は、書き込みを資料のフォルダの中だけにする（`out/` と `.slide/`）。付け忘れると、出力も描いた絵も別の場所に行くので、**この資料では最後まで付ける**
- **Codex の中では、`fill` は絵を描かずに注文を書く**（`.slide/orders/`）。あなたの絵を描く道具で描き、注文にある場所へ置いて `build` し直す（[`images.md`](../../core/references/images.md) の「描く手を選ぶ」）
- 時間のかかる処理の間は、進みの文（`進み: 5 ページ中 3 ページ目を確かめている`）を短く伝える

## 4. 言葉で直す

「何ページ目の・どの層を・どうする」に読み替えて、そこだけを直す。詳しくは [`edits.md`](../../core/references/edits.md)。

1. 言われたことから、ページ・層・直し方を自分で読み取る
2. 当てる

   | 言われたこと | 当て方 |
   |---|---|
   | 見出しを短く・言い換えて | `layers <フォルダ> --page 3` で番号を見て、`edit <フォルダ> --page 3 --item 1 --to "…"` |
   | 図形・見た目・余白・順番 | ページの HTML を写して直し、`edit <フォルダ> --page 3 --layer figure --html <直したファイル>`（層のほかが変わっていれば断られる） |
   | 全体をピッチ向けに | `edit <フォルダ> --taste pitch` |
   | 表紙だけ絵に | `edit <フォルダ> --page 1 --mode image --scene "描く場面"` のあと、`fill <フォルダ> --here --page 1` で描く |
   | この絵を夜に | `revise <フォルダ> --here --page 1 --note "夜にする"` |
   | 元に戻して | `undo <フォルダ>`（直したあとに手で書き換えた所があれば断られる。伝えて、よければ `--force`） |

3. `build <フォルダ> --here --changed --no-fill --progress` で描き、誤りと警告を「検査の後」のとおりに直す（`--no-fill` を付けないと、まだ描いていない絵を全部描きにいく。絵を頼まれたときだけ `fill` する）。前に出した PDF・PPTX は古くなるので消える。渡す前に `--format pdf,pptx` で出し直す
4. 「3 ページ目の見出しを短くした」のように 1 行で言う

- 1 つに決まらないときも、いちばん合う形で先に直し、代わりの案を 2 つまで添えて問う（「落ち着いた言い切りにしました。問いかけや、数字を前に出す形もあります。どれがよいですか？」）。案を出してと頼まれたら、番号つきで最大 3 つ出す
- 頼まれていないページ・層は変えない（前から残っている誤りだけは、黙って直す）

### open-slide のデッキのページを書いた・直したあと

1. `open-slide-check <デッキの id>` を流す（画面を開いてから。作業場所を指したときは `--workspace`）
2. 出た物を直して、流し直す。そのあとの振る舞いは [`checks.md` の「検査の後」](../../core/references/checks.md#検査の後)
3. 撮れた PNG を全部、目で見る。字ばかりのページ・主役の弱さ・間延び・図と数字の食い違いは、検査に出ない。端の近くの字も、接する・ほぼ接する物のほかは出ない（定型の足は動かさない）。出ない物は [`checks.md`](../../core/references/checks.md#open-slide-のデッキの検査)
4. 「測れなかった」「未完了」は合格ではない。直せる理由なら直して流し直し、直せなければ、PNG か画面を目で見て先へ進む

### 画面を開くとき

「画面を開いて」「画面で見ながら直したい」と言われたら、**聞き返さずに**、open-slide の画面を開く。open-slide に出したデッキを「見せて」と言われたときも同じ。

open-slide の画面に今までの形の資料は出ない。**今までの形（`deck.json`）の資料は画面では直せないので、言葉で直して組み直す。** 見るときは `out/deck.html` を開く。
すでに `deck.json` で作った資料は、今までどおり言葉で直して組み直す。TSX で書くのは、これから作る図解を画面に出すときと、利用者が画面用の作り直しをはっきり頼んだとき（元の資料は残す）。書き方は [`html-slide の open-slide の書き方`](../html-slide/references/open-slide.md)。

画面は `slide.py open-slide` で開く（[`setup.md`](references/setup.md) の「open-slide の画面」。止めるのは `--stop`）。初回は、始める前に「20〜30 秒ほどかかります（回線しだいでは数分）」と伝える。

開いたら、**開いたこと・URL・見えるもの**を伝える。コマンド名・引数・終了コードなど CLI の言葉は利用者に見せない。

- 見えるもの: open-slide に出したデッキの一覧（まだ無ければ「まだ資料はありません」）

検査の結果の扱いは [`checks.md` の「検査の後」](../../core/references/checks.md#検査の後)。

## 5. 渡す

`build <フォルダ> --here --no-fill --format pdf,png,thumbs`（PPTX が要るなら `pptx` も。ページの画像を貼った形で、文字は直せない）。`rc=0` を確かめてから「できた」と言う（問いを添えて渡すときの残りは「検査の後」の 4・5。`rc=1` で `NG:` が無く、残りがまだ描いていない絵だけのときは、「絵のほかはできた」と、残っている枚数を添えて言う）。

- `out/deck.html` は 1 枚で開ける（←→ で送る。`?check` で検査を重ねる）。動きのあるページは HTML で見せる。PDF は出し切った形になる
- 動画は `build <フォルダ> --here --no-fill --format mp4`（`out/deck.mp4`。順に出るページのある資料だけ・`ffmpeg` が要る）
- 人に渡すのは、`out/` の中の `deck.pdf`・`slides/`・`deck.html` など要るものだけ。資料のフォルダごと渡さない（`deck.json`・`out/deck-info.json` に話す台本、`.slide/` に直しの控えが入っている）。**台本は、PPTX のノートと、`player.notes` を入れた資料の `deck.html` にも入る。** 台本を渡さないなら、PPTX でなく PDF にし、`deck.json` の `player` から `notes` を外して作り直す

**open-slide のデッキを PDF・PPTX にする**ときは `slide.py export-open-slide --deck <id> --out <出力先>`（[`export-open-slide.md`](references/export-open-slide.md)）。
前提は Chrome（headless shell）。無くて終了コード 4 で止まったら、入れてよいかを聞いてから `quick_slide_setup.py --setup` で入れる。

**「open-slide に出す」と言われたら**、上の `build` ではなく、ページの描き方で分ける。デッキを聞く（作業場所は、利用者が自分の場所を挙げたときだけ `--workspace` で渡す。省けば既定の場所）。

- 絵のページ: image-slide の出し先（`image_slide.py open-slide`）。[`image-slide`](../image-slide/SKILL.md) の「open-slide のデッキに出す」に沿う
- 図解のページ: これから作る図解と、画面用の作り直しをはっきり頼まれた資料は、[`html-slide の open-slide の書き方`](../html-slide/references/open-slide.md) に沿って TSX で書く（元の資料は残す）。それ以外の、すでに `deck.json` で作った資料は、今までどおり言葉で直して組み直す

## 道具が足りないとき

終了コード 4 は、Node・Chrome・Codex のログインなどの不足。`python3 <このスキルのフォルダ>/scripts/quick_slide_setup.py --doctor` で確かめ、入れてよいかを聞いてから [`setup.md`](references/setup.md) の「導入を確かめる」に沿う。絵だけが描けないときは、図解で最後まで作り、絵の枠は仮の面のまま見せる。

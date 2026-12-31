---
name: motion-slide
description: 順を追って見せる発表の資料を作る。ページは html-slide と同じ自由な HTML で、要素に「何段目に出る・消える・強める・飛んでくる・線でつなぐ・丸で囲む・数え上げる」を属性で書き足す。クリックか自動再生で進み、一覧・話す台本・効果音・曲・全画面・動画（mp4）が付く。時間の指定を無視すれば出し切った 1 枚になるので、同じファイルから PDF・画像も出る。「動きのある資料」「順番に出したい」「クリックで進む発表」「モーションスライド」「スライドを動画に」で使う。※動かない資料は html-slide、1 枚丸ごと絵で描くのは image-slide、どれで作るか迷うとき・話しながら作るときは quick-slide。
---

# motion-slide — 順を追って見せる資料

**html-slide のページに、時間を書き足したもの。** 1 回のクリックで変わるのは 1 つだけ。動きは、どこを見ればよいかを教えるために使う。

> **着手前に読む**: [`references/motion.md`](references/motion.md)（動きで分からせるページの作り方と、終わりの条件）・[`references/authoring.md`](references/authoring.md)（時間の書き方と、段の割り方）・html-slide の [`authoring.md`](../html-slide/references/authoring.md)（ページの組み方。同じ決まりが全部効く）・[`FEEDBACK.md`](../../core/FEEDBACK.md)（受けた指摘）・[`checks.md` の「検査の後」](../../core/references/checks.md#検査の後)（自分で直す決まりと、人に言う事・言わない事）
> **要るときに読む**: [`references/sound-video.md`](references/sound-video.md)（効果音・曲・動画）・[`checks.md`](../../core/references/checks.md)（検査の規則と直し方）・[`tastes.md`](../../core/references/tastes.md)（色・調子・ロゴ）・[`images.md`](../../core/references/images.md)（挿絵）
> **出荷検品**: 芯の [`INSPECTION.md`](../../core/INSPECTION.md) と、[`INSPECTION.md`](INSPECTION.md)（動きのページの章）。検品役が読むのは `<出力先>/inspect.md` と、段ごとの画像 `slides/steps/`。設計の理由は [ADR 0040](../../docs/adr/0040-one-core-three-modes.md)。**テスト**: `bash core/tests/run.sh`（リポの根で）

## 書き方の選び方

| 使うとき | 書き方 |
|---|---|
| mp4・自動再生・語りの時間・効果音・曲・線や丸の自動配置が要る／`deck.json` の資料 | 今までの形（このファイルの以下の節） |
| 上が要らず、新しい画面（open-slide）のデッキのページにする | `index.tsx` に `Steps`・`Step` で書く（[`references/open-slide.md`](references/open-slide.md)。見本は [`examples/steps/`](examples/steps/index.tsx)、段の CSS は `scripts/steps_css.py` でデータから作れる） |

open-slide のページの要点（詳しくと、今までの属性の読み替えの表は [`references/open-slide.md`](references/open-slide.md)）:

1. 動きのページを 1 ページ目に置かない（前に表紙などを 1 枚）
2. 段の印の class 名（`q1`…）と、図の部品の class 名を分ける
3. `Step` の囲みは `.stage > [data-osd-step] { position:absolute; width:0; height:0; overflow:hidden }`
4. 同じ物が段ごとに場所を変えるときは、後の段の規則を後ろに書いて上書きする
5. `transition-delay` は戻るときにも効く（戻った先の段の値）
6. 発表者ノートはページに 1 つ（`export const notes` はページ番号の順）
7. 最後の段が、配る 1 枚（PDF・PPTX・検査はこの形）
8. 動きを減らす設定では `transition: none`

## 入口

すべて `python3 <このスキルのフォルダ>/scripts/motion_slide.py <入口> …`（Windows では `py -3`。引数は `--help`）。

| したいこと | 入口 |
|---|---|
| 雛形を作る（`mode: motion` と `player`、動かない表紙 1 枚が入る） | `new <フォルダ> --title "…" [--taste …] [--brand "#1c4fd6"]` |
| 検査だけ | `check <資料> --here` |
| 検査して書き出す | `build <資料> --here --no-fill [--format pdf,png,thumbs,pptx,mp4]`（資料の `out/` に出る。`mp4` は書いたときだけ。`--no-fill` を外すと、まだ無い絵を描く） |
| 動画を途中から・コマ数を変えて撮る／段の時刻表を見る | `video <書き出した deck.html> [--out <mp4>] [--from 3.1]`／`video … --times` |

ほかの入口（`where`・`review`・`images`・`fill`・`revise`）と終了コードは、html-slide と同じ。

## 資料のフォルダ

html-slide と同じ `deck.json`・`pages/*.html`・`assets/`。違いは 2 つだけ。

```json
{
  "title": "申請の流れを変える",
  "mode": "motion",
  "player": {"notes": true, "sound": true},
  "pages": [
    {"id": "flow", "file": "pages/01-flow.html", "title": "申請は3つの窓口を通っている",
     "talk": ["いまの流れです。", "まず上長が見ます。", "次に経理が見ます。"]}
  ]
}
```

- `mode` は資料の既定。ページごとにも書ける（`"mode": "html"`・`"image"`・`"motion"`）。**動くのは 1 ページだけ、でもよい**
- `talk` は段ごとの配列にする（最初の画面 → 1 段目 → …）。数が合わないと検査が知らせる
- `player` は発表の部品の設定。どれも省ける

| キー | 意味（既定） |
|---|---|
| `notes` | 話す台本を、配る 1 枚に入れて N キーで出す（`false`）。**渡した相手にも見える**ので、社外に渡す版では外す |
| `sound` | 効果音を最初から鳴らす（`false`。画面の「音」でいつでも切り替わる） |
| `guide` | 章・言葉・段の点・進みの線を、舞台の上下の端に出す（`true`） |
| `autoplay`・`dur` | 開いたら自動再生（`false`）・長さの指定が無い段の長さ（4200 ミリ秒） |
| `bgm`・`bgm_volume` | 自動再生のときに流す曲（資料のフォルダの中の mp3・m4a）と大きさ（0.55）。効果音とは別で、画面の「曲」で消せる |

## どちらで作るか

**「変わっていく途中を見ないと、分からない話か？」** をページごとに問う。

| 答え | 作り方 |
|---|---|
| はい（ぶつかる・混ざる・折り返すなど、途中に理由がある） | **動きで分からせる**（[`references/motion.md`](references/motion.md)）。1 冊に 1〜3 ページだけ |
| いいえ（前と後を並べれば分かる・手順・一覧） | **順に出す**（[`references/authoring.md`](references/authoring.md) の `data-step`） |

## 作る流れ

1. **話の順を決める。** 主張の 1 文と、聞き手に見せる順をページごとに書く。止まるのは、最初の画面を入れて 4〜6 か所（3〜5 段）。それを超えたら 2 枚に分ける
2. **ページを書く。** 動きで分からせるページは、[`references/motion.md`](references/motion.md) の 4 行を決めて、初めから段ごとの形で書く。順に出すページは、先に止めた 1 枚を組み（出し切った形が良くなければ、順に出しても良くならない）、`build … --here --no-fill` で誤りを 0 にする
3. **順に出すページに、時間を足す。** [`references/authoring.md`](references/authoring.md) の属性で、段を割る。段の付いた例は、同梱の資料 [`samples/decks/steps`](../../samples/decks/steps/deck.json)。見せたい 1 つだけを動かす
4. **もう一度 `build`。** 段のあるページは、検査が段ごとに見る。`2 番目の動きで: …` と出たら、その段の画像 `slides/steps/slide-03-2.png` を見る
5. **段ごとの画像を自分の目で見る。** `review` が、ページごとに段の画面と語りを順に並べる。声を思い浮かべて、段の順に追う。見る所は [`INSPECTION.md`](INSPECTION.md) の M-1〜M-5（段の割り方・最初の画面・最後の段・間・語り）
6. `deck.html` を開いて、自動再生（P）で最後まで流す。間が足りない段は `data-times` を直す

## 直すとき

- 「3 ページ目は順に出して」: そのページの要素に `data-step` を足し、`mode` を `motion` にする。中身の HTML は変えない
- 「動きを無くして」: そのページの時間の属性を消す（`mode` は発表の部品と現れ方を決めるだけで、`html` にしても段は残る）。ページは最後の段の形で残る。初めから動きの無いページなら、`edit <資料> --page <番号> --mode html`
- 「もっとゆっくり」: 1 ページだけなら `<section data-times="…">` の数を増やす。資料の全部なら、テイストの `motion`（[`tastes.md`](../../core/references/tastes.md)）か `player.dur`

## 出力

html-slide と同じ（`deck.html`・`deck.pdf`・`slides/slide-NN.png`・`thumbs.png`・`deck.pptx`・`inspect.md`）と、`--format mp4` の `deck.mp4`。PDF・画像・PPTX は、最後の段の形。`slides/steps/` に、段ごとの画像。
`deck.html` は、→ ← で進む・戻る／O 一覧／P 自動再生／N 話す台本／M 音／F 全画面。マウスを動かすと、同じ物が文字のボタンで出る。`#3.2` で 3 枚目の 2 段目を開く。

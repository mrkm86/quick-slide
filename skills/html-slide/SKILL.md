---
name: html-slide
description: 自由な HTML と SVG で、図解の資料を 1 ページずつ組み、PDF・ページの画像・1 枚で完結する HTML（と、画像を貼った PPTX）にする。型に流し込まず、ページごとに見せ方を描き、描いた画面を測って、はみ出し・重なり・読めない字を px と直し方で返す。色はブランドの 1 色から作り、テイスト（報告・ピッチ・読み物）を替えても HTML は変わらない。挿絵は Codex（ChatGPT のサブスク枠）で、背景と部品に分けて描ける。「資料を作って」「図解で説明する資料」「提案書」「報告の資料」「PDF で渡す資料」で使う。1 冊の中に、1 枚絵のページ（image-slide）と、順に出るページ（motion-slide）を混ぜられる。※1 枚丸ごと絵で描くのは image-slide、動きで順を追って見せるのは motion-slide、どれで作るか迷うとき・話しながら作るときは quick-slide。
---

# html-slide — 自由な HTML で組む資料

**型は持たない。縛るのは結果。そろえるのはテイスト。** ページに書いてよいものの一覧は無い。描いた画面を測って、壊れている所だけを返す。

> **着手前に読む**: [`references/authoring.md`](references/authoring.md)（書き方。最初のページを書く前に必ず）・[`checks.md` の「検査の後」](../../core/references/checks.md#検査の後)（自分で直す決まりと、人に言う事・言わない事）・[`FEEDBACK.md`](../../core/FEEDBACK.md)（受けた指摘）
> **要るときに読む**: [`checks.md`](../../core/references/checks.md)（検査の規則と直し方）・[`tastes.md`](../../core/references/tastes.md)（ブランドの色・テイスト・字体・ロゴ）・[`images.md`](../../core/references/images.md)（挿絵）・[`without-tools.md`](../../core/references/without-tools.md)（Python も Chrome も無い場で使う）
> **これから作る図解を open-slide の画面に出すとき**と、**画面用の作り直しをはっきり頼まれたとき**（元の資料は残す）: [`references/open-slide.md`](references/open-slide.md)（`deck.json` でなく TSX で書く）。すでに `deck.json` で作った資料は、今までどおり言葉で直して組み直す
> **出荷検品**: [`INSPECTION.md`](../../core/INSPECTION.md)。検品役が読むのは `<出力先>/inspect.md`。設計の理由は [`core/docs/adr/`](../../core/docs/adr/) と [ADR 0040](../../docs/adr/0040-one-core-three-modes.md)。**テスト**: `bash core/tests/run.sh`（リポの根で）
>
> 芯の文書は 3 つのスキルで同じ（`core/`）。このフォルダだけがリンクで置かれていて上のリンクが切れるときは、`where` が在りかを絶対パスで出す

## 入口

すべて `python3 <このスキルのフォルダ>/scripts/html_slide.py <入口> …`（Windows では `py -3`。引数は `--help`）。

| したいこと | 入口 |
|---|---|
| 文書とテイスト・見本の在りかを絶対パスで出す | `where` |
| 資料のフォルダの雛形を作る（表紙つき。要らなければ `pages/01-cover.html` を消し、`deck.json` の `pages` からも外す） | `new <フォルダ> --title "…" [--taste quiet\|pitch\|paper] [--brand "#1c4fd6"]` |
| 検査だけ | `check <資料> --out <フォルダ>` |
| 検査して書き出す | `build <資料> --out <フォルダ> [--format pdf,png,thumbs,pptx] [--no-fill]` |
| 全ページを並べて、メモと検査の結果を見る | `review <資料>` |
| 絵の枠の一覧／まだ無い絵を描く／1 枚だけ直す | `images`／`fill`／`revise --page <id> [--slot <枠>] --note "…"` |

終了コード: 0 成功／1 作れなかった出力・まだ描けていない絵がある／2 資料の誤り（検査の誤りを含む）／4 道具が足りない・Codex の認証切れ。誤りがあっても、見ながら直せるように全部出す。

## 資料のフォルダ

```
<資料>/
  deck.json             設定とページの並び
  pages/01-cover.html   1 ページ 1 ファイル。<section> 1 つの中に、HTML・インライン SVG・<style>
  assets/               持ち込みの画像
```

```json
{
  "title": "会議の時間を半分にする提案",
  "taste": "quiet",
  "brand": "#1c4fd6",
  "footer": "経営企画部",
  "pages": [
    {"id": "cover", "file": "pages/01-cover.html", "title": "会議の時間を半分にする", "talk": "話す台本"},
    {"id": "now", "file": "pages/02-now.html", "title": "社員は週に11.5時間を会議に使っている", "talk": ""}
  ]
}
```

- `title`（ページ）は**主張の 1 文**。目次・サムネイルに使い、ページの見出しと同じ中身にする
- `brand`・`footer`・`talk`・`page_numbers`・`watermark`・`logo`・`logo_white`・`logo_position` は省ける。`talk` は文字 1 つか、段ごとの配列（最初の画面 → `data-step` の順）
- `_memo`・`_wish`・`_ok` は人と詰めるときの覚え書き。画面には出ず、`review` にだけ出る

## 作る流れ

1. **中身を読む。** 言うべきことをページに割り、ページごとに次の 2 つを決める（deck.json の `title` と、手元の覚え書き）
   - 主張の 1 文
   - それを**何で見せるか**: 図解（関係・量・順・位置）／数字／絵（場面・人）／言葉だけ
   - 数字の扱いで失格になる条件は、[`INSPECTION.md`](../../core/INSPECTION.md) の共通の章に先に目を通す
   - もとの話に無い数字は書かない。足りなければ聞くか、数字の無い見せ方にする
2. **テイストを選ぶ。** 報告・社内の提案は `quiet`、承認や出資を取りに行く・大きな画面は `pitch`、配って読ませるのは `paper`。選んだ `core/tastes/<名前>/taste.md` を読む。色を言われていれば `brand` に入れる
3. **見せ方を決める。** 中身に合わせて、ゼロから描く。同じ見せ方を続けない
4. **ページを書く。** [`references/authoring.md`](references/authoring.md) に沿う。主役を 1 つ決め、大きさに差を付ける。箱で囲まず、罫と余白で分ける。色・字の大きさ・余白は変数（`var(--ink)`・`var(--t-lead)`・`var(--space-3)`）で書く
5. **`build <資料> --out <フォルダ> --format png,thumbs --no-fill`** を流し、`NG:` を直す。px と直し方がそのまま書いてある。字を小さくして収めない
6. **画像を自分の目で見る。** `slides/slide-01.png` から全部。検査は、主役の弱さ・間延び・意味の取り違えまでは見ない。見る所は次の 5 つ
   - 3 秒見て、主張が分かるか。いちばん大きいものが主役か
   - 画面の 6〜8 割を使っているか。大きな空きが片側に残っていないか
   - 図の長さ・面積・位置が、数字と合っているか
   - 見出しと図で分かることを、本文で言い直していないか
   - 全ページを並べて（`thumbs.png`）、同じ組みが続いていないか
7. **警告も直す。** 残すのは、頼まれた事とぶつかる物だけ（「検査の後」）
8. 挿絵があれば `fill`（1 枚 1〜2 分）。最後に `build` を通し、渡す形で出す。`rc=0` を確かめてから「できた」と言う

## 直すとき

- 言われた 1 ページだけを直す。ほかのページのファイルには触らない
- 直しは「どの層か」で受ける: テキスト・図形は HTML、画像は `revise`（人物だけ・背景だけ直せる）、色は `brand`、調子は `taste`、位置は CSS
- 「この型ではできません」は無い。できない理由が検査の誤りなら、px を見て組み直す

## 出力

`deck.html`（1 枚で完結。←→ で送る・`?print` で全ページ・`?check` で開いた画面の上の検査）・`deck.pdf`・`slides/slide-NN.png`・`thumbs.png`・`deck.pptx`（ページの画像を貼り、ノートに台本。文字は直せない）・`inspect.md`・`deck-info.json`。
`--format` を省くと全部出す。**出力先の前の出力は、始めるときに消す**（古い版の PDF が混ざらないように。頼まなかった形式も消える）。残したい版があれば、別の `--out` にする。

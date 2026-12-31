---
name: image-slide
description: 画像生成で、ページを 1 枚まるごと絵として描くスキル。表紙・扉・短いピッチのように、1 枚の絵としての迫力がほしいページに使う。文字も絵の中に描く。画像は Codex 経由（ChatGPT のサブスク枠・API の従量課金なし）で並列に描き、色はブランド、画風はテイストに合わせる。描いた 1 枚は言葉で直せる（微修正・作り直し）。1 冊の中に、図解のページ（html-slide）や順に出るページ（motion-slide）を混ぜられ、PDF・画像・1 枚の HTML・PPTX を同じ口で出す。台本の JSON（`--script`）から PPTX・PDF を作る前からの口も残る（週報・月報、infographic のポスター）。「画像のスライド」「絵で描く資料」「ピッチ資料を画像で」「表紙だけ絵にして」「image-slide」「ワクワクする資料」「この 1 枚を微修正して」「作り直して」で使う。※図解で正確に説明する・何度も文字を直す資料は html-slide、動きで順を追うのは motion-slide。
---

# image-slide — 1 枚まるごと、絵で描くページ

**構図は任せる。縛るのは、描く文字と主役。** 1 ページに言うことは 1 つ、文字は少なく、場面は 1 つ。

> **着手前に読む**: [`core/FEEDBACK.md`](../../core/FEEDBACK.md)（受けた指摘のうち「共通」と付いたもの。絵のページにも当てはまる）・[`FEEDBACK.md`](FEEDBACK.md)（絵のページだけの指摘）・[`checks.md` の「検査の後」](../../core/references/checks.md#検査の後)（自分で直す決まりと、人に言う事・言わない事）
> **要るときに読む**: [`script.md`](references/script.md)（台本の JSON で作る前からの口）・[`intake.md`](references/intake.md)（型ごとのキー）・[`codex.md`](references/codex.md)（認証・並列・枠）・[`tastes.md`](../../core/references/tastes.md)（ブランドとテイスト）・[`deploy.md`](references/deploy.md)
> **出荷検品**: 芯の [`INSPECTION.md`](../../core/INSPECTION.md) の共通の章と、[`INSPECTION.md`](INSPECTION.md)（絵のページの章）。設計の理由は [`docs/adr/`](docs/adr/) と [ADR 0040](../../docs/adr/0040-one-core-three-modes.md)。**テスト**: `bash skills/image-slide/tests/run.sh`・`bash core/tests/run.sh modes`（リポの根で）

## 使う所と、使わない所

| 向く | 向かない |
|---|---|
| 表紙・章の扉・締め。場面や気持ちを見せるページ | 表・細かい数字・手順。文字を何度も直すページ → `mode: html` |
| 遠くから見る短いピッチ（1 枚 1 メッセージ） | 文字を選んで写したい資料（絵の中の文字は選べない） |

迷ったら、表紙と扉だけを絵にし、中は図解にする。

## 入口

`python3 <このスキルのフォルダ>/scripts/image_slide.py <入口> …`（Windows では `py -3`）。資料のフォルダの形と入口は 3 つのスキルで同じ。

| したいこと | 入口 |
|---|---|
| 雛形（`mode: image`）を作る | `new <フォルダ> --title "…" [--taste …] [--brand …]` |
| まだ無い絵を描く（1 枚 1〜2 分・8 本まで並列） | `fill <資料>` |
| 描いて書き出す | `build <資料> --out <フォルダ> [--format pdf,png,thumbs,pptx]` |
| 1 枚だけ言葉で直す | `revise <資料> --page <id か番号> --note "人を右に寄せて"`（調子ごと変えるなら `--remake`） |
| 色と画風を今のブランドとテイストにそろえ直す | `fill <資料> --restyle` |
| 前の形の台本を資料のフォルダに読み替える | `convert <フォルダ> --script <台本.json>`（前の口に渡していた `--theme`・`--style`・`--image-look`・`--logo`・`--logo-white`・`--logo-position` も同じ名前で渡せる。テーマに 6 色（background・ink・primary・accent・muted・surface）がそろっていて、全面に描かせない画風（standard や持ち込みの YAML）のときは、前の口と同じ指示になる） |

終了コード: 0 成功／1 描けなかった絵がある／2 資料の誤り／4 道具が足りない・Codex の認証切れ。

## 書き方

```json
{
  "title": "朝の受付を、ひとつに",
  "taste": "pitch", "brand": "#0b7a5b",
  "draw": {"style": "visual", "note": "版画のような太い線"},
  "pages": [
    {"id": "cover", "mode": "image", "title": "受付を、ひとつに",
     "draw": {"words": ["受付を、ひとつに", "窓口の案内"], "scene": "朝の広い受付。案内の人が 1 人、来た人に手を差し出している"}},
    {"id": "flow", "mode": "html", "file": "pages/02-flow.html", "title": "来てから呼ばれるまでを 3 段にする"}
  ]
}
```

- **`words`** … 絵の中に描く文字。1 つ目が主役。**2 つか 3 つまで**。1 つを 15 字くらいまでにすると、字の崩れが少ない
- **`scene`** … 誰が・どこで・何をしているか、いつの光か、どの角度から見るか。「かっこよく」ではなく、写真に撮れる言葉で書く。構図は書かなくてよい
- `draw` に台本の 1 枚（`"type": "big-number"` など型とキー・[`intake.md`](references/intake.md)）を書いてもよい。中身の形（比べる・並べる・数字）を渡したいとき
- **`compare` で比べるだけ（変化ではない）ときは `"arrow": false`・`"accent": "none"` を書く。** 書かないと、左から右への矢印と右側の「注目」の札が付き、「変わる」に見える
- `_characters`（`[{name, image, pose}]`）で、決まった人物を描かせる。参照の画像は 1 枚に 4 枚まで
- 資料の `draw`: `style`（`visual` 既定・`standard`・YAML のパス）・`look`（`photo`・`illustration`・`handdrawn`）・`note`（作風への一言）。省けばテイストの画風
- 名前・場所・社内の事情など、外に出せないことは `words` にも `scene` にも書かない（Codex に送られる）

## 作る流れ

1. ページごとに、言うことを 1 つに決める。`words` を先に書き、`scene` はその 1 つを見せる場面にする
2. `fill` で描く。**描き直すのは、`words`・`scene`・人物を変えたページだけ**（並べ替え・ほかのページ・テイスト・ブランドでは描き直さない）
3. **画像を 1 枚ずつ見て、`words` と一字一句見比べる。** 絵の中の文字は検査では読めない（`inspect.md` に、描かせた文字が並ぶ）。化けていれば `revise --note "「受付」の字を正しく"`、直らなければ `words` を短くする
4. 帯（フッタ・ページ番号・ロゴ）は機械が上に載せる。読めない所には地を敷く。1 ページ目と、表紙・扉の型には載せない
5. `build` を通し、`rc=0` を確かめてから「できた」と言う

## 直すとき

| 言われたこと | すること |
|---|---|
| 「人をもう少し右に」「背景を夕方に」 | `revise --page … --note`（今の絵を土台に、そこだけ） |
| 「まるで違う感じに」・何度言っても変わらない | `revise … --remake` |
| 「このテキストを変えて」 | `layers <資料> --page …` で番号を見て、`edit <資料> --page … --item 2 --to "…"` → `fill --page …`（その 1 枚だけ描き直す。型で書いた注文は、`draw` の中を直す） |
| 「やっぱり文字を直せる形に」 | そのページを `"mode": "html"` にして、`file` に HTML を書く（`draw` は残してよい。戻せる） |

前の絵は、キャッシュの `history/` に残る（`images <資料> --json <書き出すファイル>` で今の絵の場所が分かる）。

## open-slide のデッキに出す

「open-slide に出して」と言われたら、絵のページを open-slide（`@open-slide/core` 2.6.0 で確かめた）のデッキに、全面 1 枚の画像のページとして足す。画面・テーマ・書き出しは open-slide のものを使う。設計は [ADR 0057](../../docs/adr/0057-image-pages-to-open-slide.md)。

```bash
python3 <このスキルのフォルダ>/scripts/image_slide.py open-slide --workspace <作業場所（省けば既定の場所）> --deck <デッキのID> --script <台本.json> [--logo … --layout … --style …]
python3 <このスキルのフォルダ>/scripts/image_slide.py open-slide --workspace <作業場所> --deck <デッキのID> --script <台本.json> --page <N> [--script-page <M>] [--note "直したい点" [--remake]]
python3 <このスキルのフォルダ>/scripts/image_slide.py open-slide --resume <実行ID>
```

- **作業場所**は、`package.json`（`@open-slide/core` の依存）と `open-slide.config.ts` があって、`npm install` を済ませたフォルダ。利用者が自分の作業場所を使うなら指定してもらい、こちらで探し回らない。`--workspace` を省くと Quick Slide の既定の作業場所に足す（まだ無ければ rc=4。`quick_slide_setup.py --setup --open-slide` で作る。この口は作らない）。出したデッキは open-slide の画面で見る（今までの形の資料は、その画面に出ない）。出したデッキを「見せて」と言われたら、その画面を開く。画面を開くのは quick-slide の `slide.py open-slide`（[ADR 0063](../../docs/adr/0063-open-slide-workspace.md)）
- **デッキの ID** は英数字と `-` `_`。無ければ新しく作る。あれば末尾にページを足す。絵・ロゴ・台本の形は `deck` の口と同じ（色の YAML・`--logo`・`--style`・`--layout`・ページの `_characters`）。描き手は `codex`（既定）・`hand`・コマンドで、設定は image-slide のもの
- **台本の読み替え**: 1 ページ 1 枚。`talk` がノート（`notes`）になり、見出し（`headline`・`title`・`quote`・`value`）が画像の `alt` になる。台本の `title` は新しいデッキの題にする。**ページ番号は焼かない**（`page_numbers` は効かない）。ロゴは絵に焼く。`infographic` のような 1 枚にまとめるスタイルは使えない
- `meta.theme` は、`--open-slide-theme <テーマのID>` を指定した新しいデッキにだけ書く（色の YAML の `--theme` とは別）
- テーマ（`themes/<id>.md`）を指定されたら、次のとおりに移して描く。
  - `Palette` の値を使いどころに応じて色の YAML（`--theme`）の 6 色（背景・文字・主役・差し色・補助・面）に移す。差し色が面用と文字用に分かれるときは面用を選ぶ。描く前にテーマのどの値をどの役にしたか書き出し、テーマの文章と突き合わせて確かめる。
  - `--style-note` の画風の文には、機械があとから載せるロゴ・フッタ・ページ番号そのものについて書かない。テーマの文章を移すときも、それらの文を除く。
  - 寸法線・目盛りの飾りは「寸法線と目盛りは数字なしで描く」のように、数字なしで頼む。
  - 移し方の例（架空のテーマ「紺の地に白い線、橙を一点。設計図のような線画」）: 色の YAML は `background: "#14284b"`・`ink: "#ffffff"`・`primary: "#7fa7d9"`・`accent: "#f08a24"`・`muted: "#b8c4d6"`・`surface: "#1d365f"`、`--style-note` は「設計図のような細い線画。寸法線と目盛りは数字なしで描く」。
  - ロゴ・キャラ・名前など、外に出さない物は描き手に渡さない（色の YAML にも画風の文にも書かない）。
  - 参考画像（`--ref`）は、何をまねて何を写さないかを `--style-note` で言う（例: 上部の形をまね、見本の文字は写さない）。
  - 表紙のロゴは描いたあとに見る。置ける角が無いと載らず、指定と違う角に載ることもある。
  - 参考画像の枠（1 ページ 5 枚まで）が足りないときはテイストの画像から外す。優先順は [ADR 0059](../../docs/adr/0059-image-pages-from-theme-and-assets.md) の表を見る。
  - 下の帯が中身を隠していることに気づいたら、利用者に伝える。
- **`--page` を付けなければ、足すのは新しいページの分だけ**（差し替えは下の節）。`index.tsx` を書く直前に読み直し、`design`・並べ替え・文字の直し・ほかのページの `notes` は変えない。直前の保存から 1.5 秒は待つ。読めない形（配列でない `export default`・式の `notes` など）なら、書かずに理由を言って止まる
- **描き手を呼ぶ回数（`--retries` で上限が決まる）**: 失敗した 1 枚は自動で描き直す。`--retries` の既定は 1 なので、描く M 枚に対して最大で `M × 2` 回呼ぶ（`--retries R` なら最大で `M × (1 + R)` 回）。**9 枚なら、既定では最大 18 回・`--retries 0` なら最大 9 回。** 直し（`--note`）もそのぶん別に呼ぶので、回数に限りがあるときは `--retries 0` にして直しの分を残す。描く前の知らせに上限が出る。本物の描き手を呼ぶ前に、これで見積もる（描き手が `hand` のときは呼ばない）
- **描けなかったページがあるとき**: 描けたページだけ足して rc=1（認証は 4）。表示された `--resume <実行ID>` で続ける。描けた絵は描き直さない。後から足したページは末尾に入るので、**並べ替えは open-slide の画面で**行う。`--resume` を使わずに同じ台本を流し直すと、ページが重複して増える
- 作業場所がハードリンクを使えない場所（一部の外付けドライブ・共有フォルダ）なら、足さずに rc=1 で止まる。ハードリンクを使える場所の作業場所で行う
- `hand`（Codex の中では既定）のときは、注文と置く先が表示される。絵を置いてから `--resume <実行ID>`。1 回目の rc=1 と `NG:` は絵の待ちで、失敗ではない

**1 ページの描き直し（差し替え）**

「このページを描き直して」「このページをこう直して」と言われたら、次の順で行う。

1. デッキのページ番号（1 から）と、あれば直したい点を聞き取る
2. 同じ台本に `--page <番号>` を付けて流す。直したい点は `--note "…"`（今の絵の原画を土台にする）。調子ごと変えるなら `--remake` も付ける。直したい点が無ければ `--page` だけ（台本から新しく描く）
3. 描く前に出る「デッキの N ページ目（今の alt）を、台本の M 枚目（見出し）で描き直す」を確かめる。並べ替えや手で足したページがあると、デッキの番号と台本の番号はずれる。ずれるときは `--script-page <M>` を渡す
4. 終わったら「画面を再読み込みしてください」と伝える

- 替わるのは、そのページの画像の指定（import）の 1 か所だけ。新しい絵は新しい名前で置く。前の絵は、この口が付けた名前（`qs-…-p02.png`）で中身が変わっておらず、その絵を作った実行の置き場の `final/` に同じ中身の控えがあり、作業場所に参照が見当たらないときだけ消す。消したときは控えの場所を表示する。ほかは `assets/` に残る（`import.meta.glob` や `'./assets/' + 名前` のように組み立てて読むソース、リンクで指すファイルがあるときも残る）。戻すときは、控え（`final/pNN.png`）を元の名前で `assets/` に写し、import を元の名前に戻す。**`alt` とノートは変えない**（台本の見出しや `talk` を直していても、デッキには入らない）
- 差し替えでも `--workspace` を省ける（足すときと同じく、Quick Slide の既定の作業場所のデッキを直す）
- 1 回に 1 ページ。差し替えられるのは、この口が作った形の画像のページ（import の名前や部品の名前を直していてもよい）。手で書いたページ・中身を足したページは、理由を言って書かずに止まる（rc=2）。描く間に対象が変わった・消えたときは rc=1
- `--note` だけの直しは、今の絵がこの口で仕上げたままで、原画が手元に残っているときだけ。そうでなければ `--remake --note` を付ける
- ロゴを使うときは、足したときと同じ `--logo` などを渡す（指定しないと、ロゴ無しで描く）。色やスタイルの指定も同じ
- **「ロゴを置ける角に1色の地が無い…ロゴは置かない」と出たら**、そのことを頼んだ人に伝え、絵の指示にロゴの場所を空ける 1 行（例: 左下の角は 1 色で空ける）を足して描き直す（今の絵を直すなら `--page <番号> --note "左下の角は 1 色で空ける"`。台本から描き直すとき・最初に足すときは `--style-note "…"`）

**ノートの約束**

- 画面で同じページのノートを直している間は、会話で同じページのノート（`index.tsx` の `notes`）を書かない
- 会話で `index.tsx` のノートを直したら、「画面を再読み込みしてください」と伝える（再読み込みしないまま画面で直すと、会話の変更が消える）

**書き出し**は open-slide の画面の Download（日本語の画面では「ダウンロード」）メニューから（この口では書き出さない）。会話で書き出しまで頼まれたら、quick-slide の `slide.py export-open-slide` で PDF・PPTX を出せる（HTML は画面のメニューから。[使い方](../quick-slide/references/export-open-slide.md)）。

- 日本語の画面の項目名は「PDF として書き出し」「HTML として書き出し」「PPTX として書き出し」「画像 PPTX として書き出し」（英語の画面では Export as PDF / HTML / PPTX / image PPTX）
- PDF はブラウザの印刷ダイアログで保存する。Chrome 系のブラウザで行う（Safari は不可）
- HTML は zip で出て、ノートは入らない
- PPTX も同じメニューから

## 構成

| パス | 中身 |
|---|---|
| `scripts/image_page.py` | 資料のフォルダの 1 枚絵のページ（芯が読む） |
| `scripts/image_slide.py`・`scripts/convert.py` | 入口（資料のフォルダは芯へ、`--script` は前からの口）・台本の読み替え |
| `scripts/script_io.py` | 台本を読む。画像の枠・ノート・見出し |
| `scripts/prompt.py` | 1枚の描く指示（製品の譲れない条項・作風と色・資料全体の文脈・型＝コンテンツ・構図は任せる・描く文字） |
| `scripts/styles.py` | スタイル（standard・visual・カスタムの YAML） |
| `templates/` | カスタムスタイル・カスタムレイアウトの雛形（週報の例） |
| `scripts/layouts.py` | 持ち込みのレイアウト（`--layout`）を読む・ページの `_layout` を引く |
| `scripts/compose.py`・`scripts/layout.py` | 16:9 にそろえる・帯の検査・確認用の合成 ／ 帯と部品の寸法 |
| `scripts/pptx_out.py` | PPTX（全面の絵＋帯の部品＋ノート）と PDF |
| `scripts/open_slide.py`・`scripts/open_slide_tsx.py`・`scripts/open_slide_parse.mjs` | open-slide のデッキに足す・1 ページを差し替える口 ／ `index.tsx` の書き換え ／ 解析（作業場所の `@babel/parser`） |
| `core/slidecore/` | 置き場・キャッシュ・Codex の呼び方・`--format`・OS の違い（3 つのスキルで共通の芯） |
| `themes/` | 台本の口で使う色（3 つ） |
| `tests/` | `run.sh`・`test_logic.py`・偽物の codex（`fake_codex.py`） |

## 制約・落とし穴

- ページごとに別々に描くので、絵柄は少しずつ揺れる。そろわなければ、資料の `draw.note` で画風を言い切る
- `OPENAI_API_KEY` は codex に渡さない（API の従量課金に切り替わるため）。`auth.json` が API キーのログインなら断る
- 認証が切れたら、残りを止めて rc=4。`codex login` のあと `fill` を流せば、続きから描く

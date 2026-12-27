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
| `core/slidecore/` | 置き場・キャッシュ・Codex の呼び方・`--format`・OS の違い（3 つのスキルで共通の芯） |
| `themes/` | 台本の口で使う色（3 つ） |
| `tests/` | `run.sh`・`test_logic.py`・偽物の codex（`fake_codex.py`） |

## 制約・落とし穴

- ページごとに別々に描くので、絵柄は少しずつ揺れる。そろわなければ、資料の `draw.note` で画風を言い切る
- `OPENAI_API_KEY` は codex に渡さない（API の従量課金に切り替わるため）。`auth.json` が API キーのログインなら断る
- 認証が切れたら、残りを止めて rc=4。`codex login` のあと `fill` を流せば、続きから描く

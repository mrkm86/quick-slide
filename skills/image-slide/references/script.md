# 台本の JSON（`--script`）で作る — 前からある口

`image_slide.py check・auth・deck・revise --script <台本.json>`。**引数・出力のファイル名・終了コードは変えない**（ほかの仕組みから呼ばれている）。
帯（ロゴ・フッタ・ページ番号）を PowerPoint の部品として後から直せる PPTX は、この口だけが出す。
新しく作る資料は、[SKILL.md](../SKILL.md) の資料のフォルダ（`deck.json`）で作る。`convert <フォルダ> --script <台本.json>` で読み替えられる。`--theme`・`--style`・`--image-look`・`--logo`・`--logo-white`・`--logo-position` を前の口と同じ値で渡すと、ロゴの位置が同じになる。テーマに 6 色（background・ink・primary・accent・muted・surface）がそろっていて、全面に描かせない画風（standard や持ち込みの YAML）のときは、描く指示も同じになる。

## 入口

| 状況 | 入口 |
|---|---|
| 台本を書いた・描く指示を見たい（Codex は呼ばない） | `check`（`--prompts <フォルダ>` で書き出す） |
| Codex にログインできているかだけ見る | `auth` |
| codex があってログインの記録があるかだけを軽く見る（子プロセスを起こさない。トークンが生きているかは見ない） | `auth --quick` |
| 資料を作る（全ページを描いて PPTX・PDF・ページの画像・サムネイルまで） | `deck` |
| 週報・月報に貼る画像だけ欲しい／ざっと一覧で見たい | `deck --format png` ／ `deck --format thumbs` |
| 一部のページだけ描き直す | `deck --redo 3,5`（中身を変えたページは言わなくても描き直す） |
| 区画に置いた前の絵を、色・スタイルを替えた後でも描き直さずに使う（呼ぶ側が前の版の絵を置いて組み直すとき） | `deck --keep 3,5`（[ADR 0017](../docs/adr/0017-keep-placed-pictures.md)。`--redo` が勝つ） |
| 描いた1枚を指示で直す（「人物を右へ」「黒板の手描きに」） | `revise --page 4 --note "…"`（既定は微修正＝今の絵を土台に渡す。テイストを変えるなら `--remake`＝渡さない。参考画像は `--attach`・ADR 0012） |

すべて `python3 <このスキルのフォルダ>/scripts/image_slide.py <入口> …`（引数は `--help`）。Windows では `python3` を `py -3` に読み替える（`python3` は Microsoft Store のスタブで動かない）。
終了コード: 0=成功 / 1=実行時エラー（描けなかったページがある）/ 2=台本・引数の誤り / 4=依存不足・認証。

## 作る流れ

1. **台本を書く。** 書き方は [`script-format.md`](script-format.md)（型・キー・`talk`・画像の枠）。ストーリー（何をどの順で言うか・枚数）は台本を書く側が決める。見本は [`examples/sample-pitch.json`](../examples/sample-pitch.json)（架空の題材・5枚）
   - 絵で描くので、**文字の長さ・talk とクリックの数では止まらない**。それでも見出しは短く（絵の中の文字は直せない）
   - **スタイル**は `--style visual`（既定・ビジュアル寄り。プレゼン・ピッチ向け。**本文のページも全面に描き**、フッタ・ページ番号・ロゴは絵の上に重ねる・ADR 0009。フッタとページ番号を載せる所で文字が読めなければ描き直し、直らなければ文字の後ろに地を敷く・ADR 0019）か `--style standard`（説明・報告・社内資料向け）か `--style infographic`（**台本の全ページを1枚に凝縮**したポスター。カスタムレイアウトは1枚目の `_layout` が効く）。カスタムスタイルは YAML で `--style <ファイル>`。一言足すなら `--style-note`
   - **構図は指定しない**（Codex が中身から決める・ADR 0005）
   - **見せ方が決まっている資料**（週報・月報など）は、カスタムスタイル（`--style`）とカスタムレイアウト（`--layout` とページの `_layout`）を持ち込む。雛形は `../templates/custom-style.example.yaml`・`../templates/custom-layout.example.yaml`（ADR 0006・0007）
   - そのページだけの描き方の注文は `_visual`（例: `"右上に、輪になって話す人のイラスト"`）
   - そのページに出すキャラは `_characters`（例: `[{"name": "Hana", "image": "<パス>", "pose": "考える"}]`）。絵は呼ぶ側が用意してパスを書く。番号と名前を結んで描かせ、透過は白に合成して渡す（ADR 0011）
2. `python3 …/image_slide.py check --script <台本.json> [--prompts <フォルダ>]` — rc=2 なら `NG:` を読んで直す
3. `python3 …/image_slide.py deck --script <台本.json> [--out <フォルダ>] [--theme default|forest|warm|<YAML>] [--logo <png> [--logo-white <png>] [--logo-position bottom-right|bottom-left|top-right]] [--watermark <文字>] [--ref <png>]… [--style <文>] [--parallel N] [--format pptx,pdf,png,thumbs]`
   - **Codex に ChatGPT でログイン済みであること**（`codex login` を1度だけ）。認証は実行の最初に1度だけ確かめる
   - `--logo` はロゴ（PNG・JPEG）。329×44 の枠に縮めて右下に置き、写真や絵で右下がふさがったページは左下、両方ふさがれば置かない（ADR 0008）。`--logo-position bottom-left|top-right` で角を変えられる（左下 → 右下・右上 → 右下）。**ロゴは加工しない**（色・縦横比を変えない）。visual の本文のページでは、空いた角が無くても指定の角に置き、ロゴが沈む所ではロゴの周りに白いステッカーを敷く（組織の公式の白いロゴがあれば `--logo-white`）。ページ番号は既定でオフ（台本の `page_numbers: true` で中央下に出る）。どこに置いたかは `build.json` の `logo.pages`。`--watermark example.com` のように渡すと、全ページの中央下の端に薄いグレーの透かしを**絵に焼く**（PPTX の絵にも焼くので消しにくい・ADR 0010）。フッタかページ番号があるページは、下の行（ロゴも）を帯の上寄りに置き、下の端を透かしに空ける。`--ref` は全ページに見せる参照画像（画風の手本など。キャラをページごとに変えるなら `_characters`）。1枚に添えられるのは画像の枠・構図の見本・`_characters`・`--ref` を合わせて**5枚まで**（Codex の画像ツールの上限・超えたら rc=2）、`--style` は作風の追加の注文
   - 5枚・並列5で約1分半（1枚あたり 40〜90 秒）
4. 出力（`<出力先>/<台本の名前>/`・[ADR 0013](../docs/adr/0013-outputs.md)）。`--format` で選び、省けば4つとも:

   | `--format` | ファイル | 中身 |
   |---|---|---|
   | `pptx` | `deck.pptx` | 全面の絵＋帯の部品（ロゴ・フッタ・ページ番号）＋ノート |
   | `pdf` | `deck.pdf` | ページの画像を並べたもの（文字は絵の中なので選べない） |
   | `png` | `slides/slide-NN.png` | ページの画像（1920×1080・ロゴ・フッタ・透かし込み）。そのまま渡せる。**PDF と検品の元なので、どの指定でも残る** |
   | `thumbs` | `thumbs.png`（17ページ以上は `thumbs-01.png` …） | 全ページを縮めて「番号 見出し」を添えた一覧（4列） |

   - いつも出るもの: `prompts/`・`build.json`（`outputs` に作ったものの一覧）・`inspect.md`・`logs/`
   - Codex が描いた絵と鍵は出力フォルダではなく**キャッシュの区画**（`~/Library/Caches/quick-slide/image-slide/<フォルダ名>-<ハッシュ>/`・場所は `build.json` の `cache`）。合計が `cache_max_mb`（既定 1024 MB）を超えると、古く使った区画から消える（消えたページは次の deck で描き直す）。PPTX に敷くそろえた絵は実行中だけの tmp（[ADR 0015](../docs/adr/0015-cache.md)）
   - 描くのに時間の大半がかかるので、`--format png` でも速さはほぼ変わらない
   - クリップボードには入れない（呼ぶ側が `slides/slide-NN.png` を `osascript` で入れる）
5. **ページの画像を1枚ずつ見る**（ざっと見るならサムネイル）。 絵の中の文字が台本と一字一句合っているかは機械では見ていない。合っていなければ台本を直すか `_visual` で注文して、`deck --redo <ページ>` で描き直す
   - 絵の見た目を直したいときは `revise`: deck と同じ引数（`--script`・`--out`・`--style`・`--theme`・`--logo` …）に `--page N --note "<直したいこと>"` を足す。
     **微修正（既定）**は今の絵（ロゴ・透かしの前）を土台に渡し、指示だけ反映して残りを保つ。**テイストを変えたい・いくら言っても変わらない**ときは
     `--remake`（今の絵を渡さずに作り直す。キャラなどの素材はそのまま渡す）。描くのはそのページだけで、PPTX・PDF・サムネイルを組み直す（`--format` も deck と同じ）。
     前の絵はキャッシュの区画の `history/` に残る。直した絵は、台本を変えずに deck を流し直しても使い回される（台本を変えたページ・`--redo` は台本から描き直す）
6. 人に渡す資料なら、検品する側に出力先の `inspect.md` と `slides/` の画像を渡して確かめてもらう（基準はこのスキルの [`INSPECTION.md`](../INSPECTION.md)。落ちたら直して出し直す・最大3ラウンド）


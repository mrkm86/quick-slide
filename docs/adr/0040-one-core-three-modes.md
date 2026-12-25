# 0040 スライドのスキルを、1 つの芯と 3 つの描き方に組み直す

- 状態: 採用（2026-12-25）

## 困っていたこと

html-slide・image-slide・motion-slide は、題名・色・ロゴ・検査・書き出しをそれぞれに持ち、同じ中身のファイルを写しで合わせていた。1 冊の中で描き方を混ぜられず、直しは 3 か所に要る。

## 決めたこと

### 1. 芯はリポの直下の `core/` に 1 つ

```
core/
  slidecore/      Python（入口の本体・資料の読み込み・ブランド・導出・テイスト・絵の生成・検査・書き出し・置き場・OS の違い）
  web/            ブラウザで動くもの（組み立て・舞台の CSS・ページ送り・検査の本体）
  tastes/ dictionary/ brands/
  references/     3 つで同じ文書（資料の形・テイスト・挿絵・検査・見本・道具が無い場）
  INSPECTION.md FEEDBACK.md   検品の共通の章・共通の指摘
  tests/
skills/{html,image,motion}-slide/   SKILL.md・書き方・その描き方だけの部品と規則・入口（薄い）
legacy/                             次の依頼でサーバを乗せ替えるまで残す、前のエンジン
```

- プラグインはリポを丸ごと配るので、スキルから相対で読める。入口は `Path(__file__).resolve()` から辿る（スキルのフォルダだけがリンクで置かれていても、実体の隣の芯を読む）。芯が見つからなければ、何が足りないかを言って rc=4。
- Python は `slidecore` というパッケージにする。平らなモジュール名（`review`・`render` など）は、前のエンジンと同じ名前がぶつかるため。

### 2. 資料の設定は 1 つ。ページごとに `mode` を選ぶ

`deck.json` の `mode`（資料の既定）と、`pages[].mode`。値は `html`・`image`・`motion`。**省けば、どの入口から呼んでも必ず `html`**（入口の名前で読み方を変えると、同じ資料が違う結果になる）。スキルの違いは雛形と書き方だけで、image・motion の入口は、`new` で雛形を作るときに `deck.json` へ `mode` を書き込む。

| mode | 書くもの | 芯が受け取る形 |
|---|---|---|
| `html` | `pages/*.html` | そのまま |
| `image` | `draw`（載せる文字・絵の注文。HTML のファイルは要らない） | 描いた 1 枚を全面に敷いた `<section>`。文字は `alt` と検品の写しに出る |
| `motion` | `pages/*.html`＋時間の属性 | そのまま。段の番号から各要素の状態を決める 1 つの関数（下の 3）が、最後の段の形を PDF・画像にする |

- 組み立て・帯（フッタ・ページ番号・ロゴ・透かし）・検査・PDF・画像・PPTX は、3 つとも同じ道を通る。
- 描き方の部品は、それぞれのスキルに置き、芯は `mode` の名前で隣のスキルを読む（`skills/image-slide/scripts/image_page.py`・`skills/motion-slide/engine/`）。芯が描き方の中身を知らずに済み、要らない描き方は読み込まない。

### 3. モーションの時間は属性で書く

段の番号（`data-step`）を正本にし、`data-until`（消える段）・`data-hl`・`data-dim`・`data-strike`・`data-count`・`data-fly`・`data-wire`・`data-ring`・`data-enter` を足す。自動再生の長さ・章・覚える言葉は `<section>` の属性。検査は段ごとに 1 回ずつ測る。

**ある段で各要素がどう見えるかは、段の番号だけから決まる 1 つの関数にする**（`web/` の中。前の状態に依らない）。画面の表示・段ごとの検査・PDF と画像の最後の段が、みな同じ関数を使う。戻る・飛ぶ・最後で止めるは、別の道を持たない。

| 属性 | 意味 | 逆戻り・飛んだとき・最後の段 |
|---|---|---|
| `data-step="n"` | n 段目から見える（省けば最初から） | n より前では見えない |
| `data-until="m"` | m 段目まで見える（m+1 で消える） | 最後の段で見えないものは、紙にも出ない |
| `data-hl="n"`・`"n-m"` | n（〜m）段目で強める | 範囲の外では元に戻る。`n` だけなら、その段だけ |
| `data-dim="n"`・`"n-m"` | n（〜m）段目で薄くする | 同上 |
| `data-strike="n"` | n 段目から線で消す | 最後まで残る |
| `data-count="n"` | 要素に書いた数字まで、n 段目で数え上げる | 飛んだときは書いた数字。HTML には最後の値を書く |
| `data-fly="n"` `data-to="#id"` | n 段目に、書いた場所から `#id` の場所へ動いて着く | n 以後は着いた場所で見える |
| `data-wire="n"` `data-from="#a"` `data-to="#b"` | n 段目に a から b へ線を引く | n 以後は引き終えた線 |
| `data-ring="n"` | n 段目に、その要素を丸で囲む | 次の段で消える。`"n-"` なら残る |
| `data-enter="up"` ほか | 現れ方（`fade`・`up`・`left`・`right`・`scale`・`draw`・`type`） | 見た目の形には影響しない |
| `data-delay`・`data-dur`（ミリ秒） | その段の中の遅れと長さ | 飛んだときは使わない |

`<section>` に、段ごとの再生時間 `data-times="4200,5200"`（段の数と合わなければ誤り）・章 `data-chapter`・覚える言葉 `data-term`。

比べた案: **(A) 属性だけ** と **(B) 場面の JSON に JavaScript（`MS.hook`）を書く今の形**。

| | A 属性 | B JavaScript |
|---|---|---|
| 時間を無視して止めた 1 枚になる | なる（最後の段の形が決まる） | 動かしてみないと決まらない |
| 安全（配る 1 枚・ほかの人の資料） | 芯の無害化をそのまま通る | ページのコードを動かすことになる |
| html のページと行き来できる | 属性を消すだけ | できない |
| 何でも動かせる | 用意した動きだけ | できる |

A を採る。**プレーヤーの機能**（一覧・自動再生・音・台本の表示・全画面・章・覚える言葉・埋め込みの口・動画の書き出し）は、時間の書き方とは別の部品として残す（motion のスキルの `player/`）。その場で触れる部品は、チェック欄・つまみ・`<details>` と CSS（`:has()`）の範囲。入力に合わせて計算する部品は作れなくなる。

### 4. 前のエンジンは `legacy/` に移して残す

常駐サーバは、型の台本（JSON）と、編集できる PPTX・場面の JSON を前提に作ってある。作り直しは別の依頼なので、前の html-slide と motion-slide を `legacy/` に移し、サーバの呼び先だけを向け直す。`skills/` の外なので、スキルの一覧には出ない。写しで持っていた置き場・キャッシュ・OS の違いなどは、芯の 1 本を読む。消すのはサーバを乗せ替えるとき。

- サーバが前のエンジンから読むのは、入口だけでなく、台本の決まりの文書（`deck-format.md`）・色の計算（`deck_palette.py`）・PPTX の取り込みもある。場所を決めるのは `src/quick_slide/paths.py` の `engine_path` の 1 か所にし、`legacy/` を先に見る。
- `legacy/html-slide` は `skills/dads`（キーカラー・アイコン）を、`legacy/motion-slide` は隣の `legacy/html-slide`（テーマ）を読む。

### 5. image-slide の今の呼び方は、そのまま受ける

`image_slide.py check・auth・deck・revise --script <台本.json>` は残す（日々使われている）。引数・既定値・出力のファイル名・終了コード・`NG:` の行・指示文の控えの形を、互換の約束とする。帯の部品を PowerPoint で直せる PPTX も、この口が出す。中では、芯の置き場・キャッシュ・Codex・出力の口を使う。1 ページを描く所は、新しい `mode: image` と同じ関数を通す。

### 6. 画面（次の依頼の UI）から呼びやすい口

| したいこと | 入口 |
|---|---|
| 1 ページだけ描く | `build <資料> --page <id>`（ほかのページは前の結果のまま） |
| 1 ページの 1 つの層だけ直す | `revise --page <id> --slot <枠> --note`（絵）／`set --page <id> …`（題・語り・時間など deck.json の項目） |
| 検査の結果を JSON で | `check --json`（標準出力に 1 つの JSON） |
| 進み具合 | `--progress`（標準エラーに 1 行 1 つの JSON） |

### 7. 設定とキャッシュの名前

芯の設定は `<QUICK_SLIDE_HOME>/engines/slide/config.yaml`。無ければ、前からある `engines/html-slide/config.yaml` を読む（字体・Chrome・Node の場所。入れ直さずに使える）。`image-slide` の古い口は、今までどおり `engines/image-slide/` を読み書きする。キャッシュは 3 つで共通の `slide`（どの入口で描いた絵も使い回せる）。

| | 芯（3 つのスキル） | image-slide の台本の口 | 前の版 |
|---|---|---|---|
| 設定 | `SLIDE_CONFIG` → `engines/slide/` → `engines/html-slide/` | `IMAGE_SLIDE_CONFIG` → `engines/image-slide/` | 今までどおり |
| キャッシュ | `SLIDE_CACHE` → 設定の `cache_dir` → 既定 | `IMAGE_SLIDE_CACHE` → 同じ順 | 今までどおり |
| Codex | `SLIDE_CODEX` → `HTML_SLIDE_CODEX` → `PATH` | `IMAGE_SLIDE_CODEX` → `PATH` | `HTML_SLIDE_CODEX` |
| Chrome・Node | `HTML_SLIDE_CHROME`・`HTML_SLIDE_NODE_MODULES` → 設定 → 既定の置き場 | 使わない | 同じ |

### 8. 文書の辿り方

SKILL.md からは、相対のリンク（`../../core/references/…`）と、**在りかを絶対パスで出す入口 `where`** の両方で辿れるようにする。スキルのフォルダだけがリンクで置かれていると、相対のリンクは切れるため。

## 採らなかった案

- **芯を html-slide の中に置き、ほかの 2 つがそれを読む**: 1 つのスキルが土台を兼ね、そのスキルだけ直すつもりの変更がほかを壊す。
- **3 つを 1 つのスキルに統合する**: 発動の言葉と書き方の文書が混ざり、画像で描く資料を頼んだ人に HTML の書き方を読ませることになる。
- **写しのまま、見比べるテストを増やす**: 今の困りごとが残る。

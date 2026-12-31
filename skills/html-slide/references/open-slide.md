# 図解のページを、新しい画面（open-slide）のデッキに TSX で書く

これから作る図解を画面に出すとき（「画面に出して」「画面で直したい」「open-slide に出して」）と、利用者が画面用の作り直しをはっきり頼んだときは、open-slide のデッキの `slides/<id>/index.tsx` に、React の部品として直接書く。作り直しでは、元の資料は残す。
すでに `deck.json` で作った資料は、今までどおり言葉で直して組み直す。画面に出すと言われていない図解も、今までどおり `deck.json` と `pages/*.html`（[SKILL.md](../SKILL.md)）。

- **この形では、ページは `deck.json` で作らない。** `html_slide.py` を使うのは、色を言われたときに色の値を取るときだけ
- **作業場所の `AGENTS.md` が `create-slide`・`slide-authoring` を使うように書いていても、図解のページの書き方はこの案内に従う。** 画面の機能（切り替え効果・画像の置き方など）で足りないことがあれば、補いに作業場所の `node_modules/@open-slide/core/skills/` を読む（作業場所にスキルは展開されていない）
- 順に出る動きのページは [motion-slide の open-slide の書き方](../../motion-slide/references/open-slide.md)。書き方の考え方（見出し・主役・数字）は [authoring.md](authoring.md) と同じだが、`data-step` などの属性と、`var(--ink)` などの変数は効かない

## 流れ

下の `slide.py` は、`python3 <quick-slide のフォルダ>/scripts/slide.py`（Windows では `py -3`）。

1. 画面を開く。`slide.py open-slide` が開くのは、既定の作業場所の画面だけ
   - 既定の作業場所: `slide.py open-slide`（初回の準備と止め方は [setup.md](../../quick-slide/references/setup.md)）。作業場所の場所は、`quick_slide_setup.py --doctor` の「open-slide の作業場所」の行に出る
   - 利用者が自分の作業場所を挙げたとき: その画面がすでに開いていれば、それを使う。開いていなければ、作業場所の `package.json` の `scripts` で `dev` を確かめて、そのフォルダで流す（`npm run dev` など）。終わらない命令なので裏で起こし、URL は出力から読む。自分で起こした分は、用が済んだら自分で止める（`slide.py open-slide --stop` では止まらない）
2. `<作業場所>/slides/<デッキの id>/index.tsx` を書く（id は英小文字・数字・`-`）。ほかのデッキと、`package.json`・`open-slide.config.ts` は触らない
3. `slide.py open-slide-check <デッキの id>` を流し、指摘を直して流し直す。利用者の作業場所では `--workspace <作業場所>` を付ける。画面は開いているのに「画面が起動していません」と出るときは、`--workspace` の代わりに `--url <画面の URL>` を渡す（`--url` を付けると `--workspace` は読まれない。その表示の「`slide.py open-slide` で開いて」は、既定の作業場所のとき）
4. 撮れた PNG を全部、目で見る（画面では `<画面の URL>s/<デッキの id>`）
5. PDF が要れば `slide.py export-open-slide --deck <デッキの id> --out <出力先> --format pdf`。利用者の作業場所では `--workspace <作業場所>` を付ける（自分でサーバを起こして書き出すので、画面は開いていなくてよい）

## 骨組み

**値は `quiet` のもの。** `pitch`・`paper` では、`design`、`page` の `padding`（`--pad-top`・`--pad-x`・`--pad-bottom`）、見出しの大きさ（`--t-head`）を、下の「テイストと色」の表の値に置き換える。本文の行間（`--leading`）は `page` の `lineHeight`、見出しの字間（`--track-head`）は `head` の `letterSpacing` に書く。

```tsx
import type { DesignSystem, Page, SlideMeta } from '@open-slide/core';

export const design: DesignSystem = {
  palette: { bg: '#ffffff', text: '#152341', accent: '#1c4fd6' },
  fonts: {
    display: '"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif',
    body: '"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif',
  },
  typeScale: { hero: 108, body: 28 },
  radius: 0,
};

const page = {
  width: '100%',
  height: '100%',
  boxSizing: 'border-box',
  display: 'flex',
  flexDirection: 'column',
  padding: '84px 120px 96px',
  background: 'var(--osd-bg)',
  color: 'var(--osd-text)',
  fontFamily: 'var(--osd-font-body)',
} as const;

const head = { margin: 0, fontFamily: 'var(--osd-font-display)', fontWeight: 700, lineHeight: 1.3 } as const;

const Cover: Page = () => (
  <div className="p-cover" style={page}>
    <h1 style={{ ...head, fontSize: 'var(--osd-size-hero)' }}>表紙の題</h1>
  </div>
);

const Body: Page = () => (
  <div className="p-body" style={page}>
    <h2 style={{ ...head, fontSize: 58 }}>このページで言いたい、主張の 1 文</h2>
    <p style={{ fontSize: 'var(--osd-size-body)' }}>主役の図を読むための、短い一言</p>
  </div>
);

export const notes = ['表紙で話すこと', '2 ページ目で話すこと'];

export const meta: SlideMeta = {
  title: 'デッキの題',
  kind: 'html',
  createdAt: '2026-01-01T00:00:00.000Z',
};

export default [Cover, Body] satisfies Page[];
```

- `design` は、この形のまま（`export`・その場に書いた値だけ）にする。画面の「デザイン」で直せる。使う所では `var(--osd-bg)`・`var(--osd-text)`・`var(--osd-accent)`・`var(--osd-font-display)`・`var(--osd-font-body)`・`var(--osd-size-hero)`・`var(--osd-size-body)`・`var(--osd-radius)`
- `export default` は、ページの部品の名前だけを並べた配列。`export const notes` は、ページと同じ順の文字の配列（要らないページは `undefined`）
- `createdAt` は、書く直前に `node -e "console.log(new Date().toISOString())"` で出した値に置き換える
- `kind: 'html'` は、一覧のカードの札になる。前に導入した作業場所の画面には、札は自動では反映されない
- **ページの根に `fontFamily` を必ず書く。** 書かないと、画面の部品の字体になる
- **見出しには `fontWeight` を必ず書く。** `h1`・`h2` は、指定しないと細字になる
- **ページの根の class は、ページごとに別の名前にする。** `<style>` はページの外にも効き、PDF はすべてのページを 1 つの文書に描く

## テイストと色

テイストは、報告・社内の提案なら `quiet`、承認や出資を取りに行く・大きな画面なら `pitch`、配って読ませるなら `paper`。組み方は `core/tastes/<名前>/taste.md` を読む。

**色を言われていなければ、下の表の値をそのまま使う。** 既定の色はテイストごとに違う。

`design` に写す値:

| 項目 | quiet | pitch | paper |
|---|---|---|---|
| `palette.bg`（`--bg`） | `#ffffff` | `#1a1547` | `#efebe0` |
| `palette.text`（`--ink`） | `#152341` | `#f7f8ff` | `#2a2722` |
| `palette.accent`（`--key`） | `#1c4fd6` | `#ffb21a` | `#17606b` |
| `fonts.display`・`fonts.body` | ゴシック | ゴシック | 明朝 |
| `typeScale.hero`（`--t-cover`） | `108` | `136` | `104` |
| `typeScale.body`（`--t-body`） | `28` | `32` | `28` |
| `radius`（`--radius`） | `0` | `0` | `4` |

- ゴシックは `'"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif'`
- 明朝は `'"Noto Serif JP","Hiragino Mincho ProN","Yu Mincho",serif'`

**`design` の `palette.accent` に入れるのは主役の色（`--key`）。** 下の表の `--accent` は別の色（差し色。注意・比べる相手の側）で、名前が似ているだけなので、取り違えない。

`design` に入らない色は、ファイルの中の定数にする:

| 使いどころ | 名前 | quiet | pitch | paper |
|---|---|---|---|---|
| 補足の字 | `--sub` | `#556178` | `#cbcef2` | `#5f594d` |
| 薄い面 | `--surface` | `#edf1f9` | `#2f2e5c` | `#e2dccc` |
| 主役の色の字 | `--key-text` | `#1c4fd6` | `#ffb21a` | `#17606b` |
| 主役の色の線・面の縁 | `--key-edge` | `#1c4fd6` | `#ffb21a` | `#17606b` |
| 主役の面に載せる字 | `--on-key` | `#ffffff` | `#1a1547` | `#ffffff` |
| 主役の濃い・淡い | `--key-strong`・`--key-soft` | `#1a3e97`・`#bcd0f8` | `#fdd08f`・`#504251` | `#27494d`・`#b4c3be` |
| 差し色（面・字・線） | `--accent`・`--accent-text`・`--accent-edge` | `#b4480f` | `#c9ccff` | `#9c3d1e` |
| 差し色の面に載せる字 | `--on-accent` | `#ffffff` | `#1a1547` | `#ffffff` |
| 図の系列 1〜4 | `--series-1`〜`--series-4` | `#1c4fd6`・`#8d95a6`・`#b4480f`・`#c0c5ce` | `#ffb21a`・`#8689b3`・`#c9ccff`・`#505180` | `#17606b`・`#8f897d`・`#9c3d1e`・`#bab5aa` |
| 太い罫・細い罫の色 | `--rule-color`・`--hair-color` | `#152341`・`#c8ceda` | `#f7f8ff`・`#5c5e85` | `#2a2722`・`#b4ad9b` |

字と余白と線（色を変えても同じ。px）:

| 使いどころ | 名前 | quiet | pitch | paper |
|---|---|---|---|---|
| 特大の数字・数字 | `--t-giant`・`--t-figure` | 300・80 | 330・104 | 280・80 |
| 見出し・導入・注記の字 | `--t-head`・`--t-lead`・`--t-note` | 58・36・20 | 68・40・22 | 56・34・20 |
| 見出し・数字の太さ | `--weight-head`・`--weight-num` | 700・400 | 700・700 | 700・400 |
| 見出しの字間・本文の行間 | `--track-head`・`--leading` | 0em・1.65 | -0.01em・1.5 | 0.02em・1.8 |
| ページの余白（左右・上・下） | `--pad-x`・`--pad-top`・`--pad-bottom` | 120・84・96 | 96・68・96 | 150・88・96 |
| 段の間 | `--gap` | 80 | 72 | 96 |
| 余白の段 1〜4 | `--space-1`〜`--space-4` | 8・20・40・72 | 8・20・36・64 | 10・24・44・80 |
| 罫（太い・細い） | `--rule`・`--hair` | 3・1 | 8・2 | 2・1 |
| 図形の線（普通・太い） | `--line`・`--line-strong` | 3・8 | 5・14 | 2・6 |

- 見出しの行間は `1.3`（骨組みの値）。表の `--leading` は本文の行間
- **字は 22px 以上にする。** `open-slide-check` は 22px 未満を指摘する。quiet・paper の注記の字は、表の 20px でなく 22px で書く
- 数字の字体（`--font-num`）:
  - quiet: `'"Helvetica Neue","Arial","Noto Sans JP",sans-serif'`
  - pitch: `'"Avenir Next","Helvetica Neue","Arial","Noto Sans JP",sans-serif'`
  - paper: `'"Hoefler Text","Noto Serif JP","Hiragino Mincho ProN",serif'` に、`fontVariantNumeric: 'lining-nums'` を付ける。付けないと、高さのそろわない数字になり「350」が「35O」のように見える。`core/tastes/paper` の並びにある Georgia は `lining-nums` が効かないので、ここでは入れない
- TSX のページは字体を持ち込まない。画面も書き出しも、その機械に入っている字体で描かれる（先頭の字体が無ければ、並びの次になる）

**色を言われたら**、表の値を手で置き換えず、色の値を作らせて使う。

```bash
python3 <html-slide のフォルダ>/scripts/html_slide.py new <作業用のフォルダ> --taste <テイスト> --brand "<言われた色>"
python3 <html-slide のフォルダ>/scripts/html_slide.py build <作業用のフォルダ> --out <作業用の出力先> --format thumbs --no-fill
```

色を 2 つ言われたら、主役・差し色の順にカンマでつないで 1 つで渡す（`--brand "#0b7a5b,#e8590c"`）。

`<作業用の出力先>/deck-info.json` の `colors` を、上の 2 つの表の名前で読む（`design` には `--bg`・`--ink`・`--key`）。作業用のフォルダは、資料の置き場の外に作り、値を写したら使い終わり。
テイストによって地や主役の色の割り当てが変わるので、言われた色がそのまま `--key` になるとは限らない。主役の色の字には `--key-text` を使う（`design` の `accent` は面と線に使う）。色を 1 つだけ言われたときの `--accent`（差し色）は主役と同じ色味のくすんだ色になる。並べて見分けにくければ、比べる側には `--series-2` を使う。

## 書き方の決まり

- ページの根は縦並びの flex（骨組みの `page`）。見出しの下の図に `flex: 1` を付けると、残りの高さを使い切れる
- **見出しは主張の 1 文。** 「現状」でなく「返却の受付は、朝の 1 時間に集中している」。見出しだけを順に読んで、筋が通る
- **1 枚に 1 つ。主役を 1 つ決めて、画面の 6〜8 割を使わせる。** 主役と補足の大きさは 3 倍以上の差を付ける
- **箱を 3 つ並べて済ませない。** 罫と余白で分け、図は中身に合わせて描く（比は長さか面積、順は並び、関係は線）
- **数字を作らない。** もとの話に無い数は書かない。何の数か（だれ・何件のうち・いつ）をそのページで分かるようにする。架空の例なら、そう書く
- 図や見出しで見えていることを、本文で言い直さない
- 舞台は 1920×1080 px。大きさは px で書き、はみ出す分は削るかページを分ける（`overflow` で隠さない）
- 形は SVG か `div`、長さの変わる文字は HTML。画像は `slides/<id>/assets/` に置いて `import` する。外の URL は使わない

## 落とし穴

- **PDF では、要素のグラデーション、`box-shadow`、擬似要素（`::before`・`::after`）のグラデーションや画像の背景が落ちる。** 単色の背景は、擬似要素でも残る。面は単色で作る（pitch の地も単色）。グラデーションの上の白い字は、PDF で読めなくなる。詳しくは [export-open-slide.md の「PDF で落ちるもの」](../../quick-slide/references/export-open-slide.md#pdf-で落ちるもの伝える)
- **検査は画面を測るので、PDF で落ちる物は指摘しない**
- **比べる棒は太さをそろえる。** 主役だけ太くすると、面積の比が数と合わなくなる。主役は色と数字の大きさで示す
- **長さで数を見せる棒や箱には `flexShrink: 0` を付ける。** 横幅が足りないと flex が黙って縮め、比が狂う。検査には出ない
- **SVG の線や枠は、`viewBox` の端から線の太さの半分より内側に置く。** 端に重なると線が欠ける。検査には出ない
- **下側が空くページ、主役の弱さは、検査に出ない。** 撮れた PNG を目で見る。字面と端の間が 11px 以上ある字は、端に近くても出ない
- **舞台の内側で左右の余白に入り込むだけのはみ出しと、見出しや狭い欄の文が語の途中で折れるのは、検査に出ない。** 横に並べる物の幅と間の合計は、舞台の幅から左右の余白を引いた中に収める（quiet 1680px・pitch 1728px・paper 1620px）。見出しが 1 行に入るのは、全角で quiet・paper は 28 字、pitch は 25 字ほどまで。欄やカードも同じで、1 行に入る字数は「欄の内側の幅 ÷ 字の大きさ」まで。狭い欄の文は短くするか、切れ目で `<br />` を入れる。文を直したら、PNG を見直す

## 検査と書き出し

```bash
python3 <quick-slide のフォルダ>/scripts/slide.py open-slide-check <デッキの id>
python3 <quick-slide のフォルダ>/scripts/slide.py export-open-slide --deck <デッキの id> --out <出力先> --format pdf
```

- `N ページ・指摘 0 件` が出て、「測れなかった」「未完了」が無いことを確かめる。終了コードは、指摘があっても 0
- 端に接する字・舞台の外へ出た字や箱・字を通る線も指摘される（わざと端に置くときは `data-bleed-ok`）。指摘の意味と直し方、検査に出ない物は [checks.md の「open-slide のデッキの検査」](../../../core/references/checks.md#open-slide-のデッキの検査)
- 直したあとの振る舞いは [checks.md の「検査の後」](../../../core/references/checks.md#検査の後)
- 見本（架空の題材・3 ページ）は [`examples/open-slide/index.tsx`](../examples/open-slide/index.tsx)

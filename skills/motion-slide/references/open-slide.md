# 動きのページを、新しい画面（open-slide）のデッキに書く

open-slide のデッキの `index.tsx` で、段の仕組み（`Steps` と `Step`）を使って、順に出る動きのページを作る。
`deck.json` と `pages/*.html` で作る今までの形（[authoring.md](authoring.md)・[motion.md](motion.md)）とは別の書き方で、属性（`data-step` など）は効かない。
**mp4・自動再生・語りの時間・効果音・曲・線や丸の自動配置が要るときは、今までの形を使う。**

動かない図解のページ・テイストと色・検査と書き出しは [html-slide の open-slide の書き方](../../html-slide/references/open-slide.md)。

## 骨組みと、定番の 2 つ

表紙の後ろに、「消えている物を出す」ページと「箱と矢印」のページを並べた、そのまま動く `index.tsx`。

```tsx
import { type Page, type SlideMeta, Step, Steps } from '@open-slide/core';

const base = {
  position: 'relative',
  width: '100%',
  height: '100%',
  overflow: 'hidden',
  background: '#ffffff',
  color: '#152341',
  fontFamily: '"Noto Sans JP","Hiragino Sans","Yu Gothic",sans-serif',
} as const;

const title = { position: 'absolute', left: 140, top: 100, margin: 0, fontSize: 64, fontWeight: 700 } as const;

const Cover: Page = () => (
  <div className="cover" style={{ ...base, display: 'grid', placeItems: 'center' }}>
    <h1 style={{ margin: 0, fontSize: 96, fontWeight: 700 }}>表紙の題</h1>
  </div>
);

// 消えている物を出す
const revealCss = `
.reveal > [data-osd-step] { position: absolute; width: 0; height: 0; overflow: hidden; }
.reveal .answer {
  position: absolute; left: 140px; top: 480px; font-size: 96px; color: #1c4fd6;
  opacity: 0; transition: opacity 500ms ease;
}
.reveal:has([data-osd-step="revealed"] > .q1) .answer { opacity: 1; }
@media (prefers-reduced-motion: reduce) { .reveal * { transition: none !important; } }
`;

const Reveal: Page = () => (
  <div className="reveal" style={base}>
    <style>{revealCss}</style>
    <Steps>
      <Step>
        <i className="q1" />
      </Step>
    </Steps>
    <h2 style={title}>問いを先に見せ、答えは後で出す</h2>
    <div className="answer">ここが結論</div>
  </div>
);

// 箱と矢印。矢印と結果の箱は、同じ段で出す
const flowCss = `
.flow > [data-osd-step] { position: absolute; width: 0; height: 0; overflow: hidden; }
.flow .row { position: absolute; left: 140px; right: 140px; top: 440px; display: flex; align-items: center; gap: 48px; }
.flow .box { flex: 1; height: 220px; display: grid; place-items: center; border: 3px solid #152341; font-size: 56px; }
.flow .result { border-color: #1c4fd6; color: #1c4fd6; }
.flow .next { opacity: 0; transition: opacity 500ms ease; }
.flow:has([data-osd-step="revealed"] > .q1) .next { opacity: 1; }
@media (prefers-reduced-motion: reduce) { .flow * { transition: none !important; } }
`;

const Flow: Page = () => (
  <div className="flow" style={base}>
    <style>{flowCss}</style>
    <Steps>
      <Step>
        <i className="q1" />
      </Step>
    </Steps>
    <h2 style={title}>入力から、結果が出る</h2>
    <div className="row">
      <div className="box">入力</div>
      <svg className="next" width="160" height="48" viewBox="0 0 160 48" role="img" aria-label="右向きの矢印">
        <line x1="0" y1="24" x2="128" y2="24" stroke="#152341" strokeWidth="6" />
        <polygon points="124,6 160,24 124,42" fill="#152341" />
      </svg>
      <div className="box result next">結果</div>
    </div>
  </div>
);

export const meta: SlideMeta = { title: 'デッキの題', kind: 'html' };

export default [Cover, Reveal, Flow] satisfies Page[];
```

`kind: 'html'` は、一覧のカードの札になる。前に導入した作業場所の画面には、札は自動では反映されない。

## 段の書き方

`Step` の中には空の印だけを置き、「何段目まで進んだか」を CSS の `:has()` で読んで、部品の形を変える。動きは `transition` で付く。

```tsx
const css = `
.stage > [data-osd-step] { position: absolute; width: 0; height: 0; overflow: hidden; }
.stage .car { position: absolute; left: 100px; top: 500px; transition: transform 700ms ease; }  /* 最初の形と動き */
.stage:has([data-osd-step="revealed"] > .q1) .car {
  transform: translateX(400px);
}
.stage:has([data-osd-step="revealed"] > .q2) .car {
  transform: translateX(900px);
}
@media (prefers-reduced-motion: reduce) {
  .stage * { transition: none !important; }
}
`;

const Lane: Page = () => (
  <div className="stage" style={{ position: 'relative', width: '100%', height: '100%' }}>
    <style>{css}</style>
    <Steps>
      <Step><i className="q1" /></Step>
      <Step><i className="q2" /></Step>
    </Steps>
    <div className="car">車</div>
  </div>
);
```

決まり:

1. **動きのページを 1 ページ目に置かない。** 発表を始めると、1 ページ目は全段が出た形で始まる。前に 1 枚（表紙など）置く
2. **段の印の class 名（`q1`…）と、図の部品の class 名を分ける。** 同じ名前だと、`:has()` が部品を段の印と取り違える
3. **`Step` の囲みは場所を取らないようにする:** `.stage > [data-osd-step] { position:absolute; width:0; height:0; overflow:hidden }`
4. **同じ物が段ごとに場所を変えるときは、後の段の規則を後ろに書く。** 進んだ段の印は全部 `revealed` のままなので、規則の詳細度が同じなら、後ろに書いた段が前を上書きする。後の段で書かなかったプロパティは、前の段の値が残る
5. **`transition-delay` は、戻るときにも効く。** 戻る動きには、**戻った先の段**で効いている値が使われる。段の規則の中だけに付けても、2 段目から 1 段目へ戻るときは、1 段目の規則の delay が残る（1 段目から最初の画面へ戻るときは、段の規則の外に書いた値になる）。`transition-duration` も同じ
6. **発表者ノートはページに 1 つ。** 段ごとには付けられない。`export const notes` の並びは、ページの番号に合わせる
7. **最後の段が、配る 1 枚。** PDF・PPTX・検査（`open-slide-check`）と、発表中の `o` の一覧・編集画面の左の一覧は、全段が出た形になる。最後の段に、見せたい物が全部そろうようにする。発表者画面の「次」の欄は別で、次が別のページなら 0 段で出る（同じページに段が残っていれば、次の段）
8. **動きを減らす設定には、`transition: none` で応える:** `@media (prefers-reduced-motion: reduce) { .stage * { transition:none !important; } }`

ほかに、ページの根の class（上の `stage`）は、**動きのページごとに別の名前にする**。PDF はすべてのページを 1 つの文書に描くので、同じ名前だと規則がほかのページにも効く。

## データから CSS を作る

部品が多いと、段ごとの規則を手で書くのは大変になる。[`scripts/steps_css.py`](../scripts/steps_css.py) は、状態のデータ（JSON）から `:has()` の規則を作る。標準ライブラリだけで動く。

```bash
python3 <motion-slide のフォルダ>/scripts/steps_css.py states.json    # CSS が標準出力に出る（- は標準入力）
```

```json
{
  "root": "stage",
  "markers": ["q1", "q2"],
  "elements": {
    "car": {
      "1": {"transform": "translateX(400px)", "transition-duration": "900ms"},
      "2": {"transform": "translateX(900px)", "transition-delay": "150ms"}
    }
  }
}
```

| キー | 書くもの |
|---|---|
| `root` | ページの根の class 名 |
| `markers` | 段の印の class 名を、段の順に |
| `elements` | 部品の class 名 → 段の番号（1 から）→ その段からの CSS（プロパティ名 → 文字列の値） |

- 出るのは段の規則だけ。最初の形・`transition`・`Step` の囲みの 1 行・動きを減らす設定は、自分で書いた CSS に置き、出力はその後ろに貼る
- 貼る場所は、CSS の中に `/* steps-css:begin */` と `/* steps-css:end */` の 2 行を置いて示す。作り直したら、この間だけを入れ替える
- 段の小さい順に出る（同じ段の中は、書いた順）。プロパティも書いた順
- プロパティ名は英小文字と `-`。`transition-duration`・`transition-delay` は `0` か `300ms`・`0.3s` の形の**値 1 つだけ**（`0s, 150ms` のようなカンマ区切りは受け付けない。`transition` に複数のプロパティがあるときは、その値が全部に効く）、`opacity` は 0〜1。値に `;` `{` `}`、改行、バッククォート、`\`、`${`、`/*` は使えない
- 値が CSS として正しいかは確かめない。誤りがあれば、場所を標準エラーに出し、CSS は出さず、終了コード 2
- Python からは `generate(辞書)` で同じ文字列が返る。部品が並ぶ物は、数行で作れる:

```python
cars = {f"car{c}": {str(s): {"transform": f"translateX({s * 200 - c * 30}px)"} for s in range(1, 5)} for c in range(1, 7)}
generate({"root": "lane", "markers": ["q1", "q2", "q3", "q4"], "elements": cars})   # 6 台 × 4 段 = 24 規則
```

## 従来の属性の読み替え

[authoring.md](authoring.md) と [motion.md](motion.md) にある書き方を、この形でどう書くか。「段の印＋ CSS」は、上の道具で作れる。
`data-step="2"` の「2」は、2 番目の印（`q2`）にあたる。

| 今までの書き方 | この形での書き方 |
|---|---|
| `data-step` | 段の印＋ CSS。最初は `opacity: 0`、その段で `opacity: 1` |
| `data-until` | 段の印＋ CSS。**次の段**で `opacity: 0`（その段の印が要る） |
| `data-hl` | 段の印＋ CSS。始まる段で枠（`outline` など）を付け、終わる段の次で戻す |
| `data-dim` | 段の印＋ CSS。始まる段で `opacity` を下げ、終わる段の次で戻す |
| `data-strike` | 線の部品を用意して、段の印＋ CSS で出す（`transform: scaleX(0)` から `scaleX(1)`） |
| `data-count` | 数字を段ごとに分けて置き、段の印＋ CSS で切り替える。**連続して数え上げる動きは、この形では無い** |
| `data-fly` | 段の印＋ CSS。出どころに置き、段で `transform` を着く場所へ。座標は自分で決める |
| `data-from`（飛ぶ元） | 出どころの座標を自分で書く。相手の場所を自動で読むことは無い |
| `data-from`・`data-to`（線の両端） | この形では無い |
| `data-wire`（線の自動配置） | この形では無い |
| `data-ring`（丸の自動配置） | この形では無い |
| `data-enter` | `fade`・`up`・`left`・`right`・`scale` は `opacity` と `transform`、`draw`（`stroke-dashoffset`）・`type`（`clip-path`）は自分で CSS を組む。`none` は `transition` を付けない |
| `data-delay` | `transition-delay`（戻るときの効き方は、決まりの 5） |
| `data-dur` | `transition-duration` |
| `data-qs-stop`（いまの段で CSS を変える） | 段の印＋ `:has()`。進んだ段の印は全部残るので、後の段の規則で上書きする |
| `data-times`（自動再生・語りの時間） | この形では無い |
| `data-chapter` | この形では無い |
| `data-term` | この形では無い |
| `data-chrome` | この形では無い |
| `data-overlap-ok` | この形では無い |

属性のほかで、この形では無い物: 自動再生・段ごとの語り（`talk`）・効果音・曲・mp4 の録画。

## 見本と確認

見本は [`examples/steps/`](../examples/steps/index.tsx)（表紙 → 3 段の動きのページ → 終わり）。段の CSS の元は、隣の [`states.json`](../examples/steps/states.json)。
`index.tsx` の `steps-css:begin` と `steps-css:end` の間が道具の出力で、`states.json` を直したら作り直して貼る（ずれると試験が落ちる）。
使うときは、`index.tsx` を open-slide の作業場所の `slides/<デッキの id>/` に写し、`slide.py open-slide` で画面を開く。

確かめること:

1. 発表で前から入ると最初の画面で始まり、キーで 1 段ずつ進み、戻ると 1 段ずつ戻る。次のページから戻ると、全段が出た形で入る
2. 発表中の `o` の一覧・編集画面の左の一覧・PDF が、全段が出た形になる
3. `slide.py open-slide-check <デッキの id>`。見るのは最後の段だけで、途中の段は検査しないので、発表して目で見る

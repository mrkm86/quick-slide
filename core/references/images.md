# 挿絵

図解（関係・量・順）は SVG で描く。**挿絵は、場面・人・物・空気を見せるときだけ**使う。実在の製品・人・画面は描かせず、持ち込みの画像を使う（`<img src="assets/photo.jpg" alt="…">`）。

描くのは Codex（ChatGPT のサブスク枠）。`fill` か `build` がまだ無い絵だけを描く。1 枚 1〜2 分。

## 描く手を選ぶ

環境変数 `SLIDE_PAINTER` か、設定の `painter` で替える。

| 手 | 動き |
|---|---|
| `codex`（既定） | 手元の Codex を呼んで描く |
| `hand` | 描かない。注文を資料の `.slide/orders/<ページ>-<枠>.md` に書く。**その場で絵を描ける道具で描き、注文に書いてある `assets/gen/<ページ>-<枠>.png` に置いて、`build` し直す** |
| コマンド | 標準入力に `{"text", "shape", "refs", "out"}` の JSON を受け、`out` に PNG を書く実行ファイル |

**Codex の会話の中では、何も言わなければ `hand`**（Codex の中から別の Codex を起こさない）。

## 1 枚で描く

```html
<img data-gen="朝の港。小さな漁船が 3 そう並び、網を直す人がいる" data-space="右 1/3 を空ける" alt="朝の港">
```

- 何を描くかだけを書く。画風と色はテイストとブランドが足す。文字は描かせない（HTML で載せる）
- 大きさと位置は CSS で決める。比を決めたいときは `data-aspect="16:9"`

## 背景と部品に分ける

あとで「人物だけ右へ」「表情だけ直して」と言われそうな場面は、分けて描く。

```html
<section data-chrome="none">
  <style>
    .who { left: 1150px; bottom: 0; width: 520px; }
    .desk { left: 980px; bottom: 0; width: 860px; }
  </style>
  <img data-gen="窓から朝の光が入る静かな部屋。床と壁だけ" data-gen-role="background" data-gen-scene="部屋" data-slot="room" alt="">
  <img class="who" data-gen="立って資料を指す人。上半身" data-gen-role="object" data-gen-scene="部屋" data-slot="person" alt="説明する人">
  <img class="desk" data-gen="横に長い木の机。何も載っていない" data-gen-role="object" data-gen-scene="部屋" data-slot="desk" alt="">
  <h2>…</h2>
</section>
```

| 属性 | 意味 |
|---|---|
| `data-gen-role="background"` | 背景。全面・いちばん奥 |
| `data-gen-role="object"` | 透過の部品。周りの透けた所は切り落とされるので、`width` が描かれた物の幅になる。縦横比は描いてから決まるので、足元をそろえるなら `bottom` で置く |
| `data-gen-scene="名前"` | 同じページの中の、同じ場面の絵。画風をそろえ、ほかの部品を描き込まないように伝える |
| `data-slot="名前"` | 枠の名前。`revise --slot` で使う |
| `data-space` | 空ける所 |
| `data-look` | この絵だけ画風を変える |
| `data-gen-clear` | 背景も透過で描く |

- **部品の単位は、描かせる文で決まる。** 「机で働く人」と書くと、人と机が一緒に動く。別に動かす物は別の枠にする。触れ合う物（椅子に座る人）は 1 つにまとめる
- 動かす・縮める・見出しを直す・テイストを替える、では描き直さない。`data-gen` の文を変えると描き直す
- 文字の下に部品が来ると誤り（`part-overlap`）。背景の上の字は、読めるかだけを見る。読みにくければ、字の下に `background: var(--bg)` の面を敷く

## 直す

- `images <資料>`: 枠の一覧と、描いた絵の場所
- `revise <資料> --page <id> --slot person --note "上着を紺に"`: いまの絵を土台に、そこだけ直す。`--remake` で描き直す。`--attach <画像>` で参考を添える。前の絵は残る
- `fill <資料> --restyle`: テイストやブランドを替えたあと、絵の画風と色もそろえる（替えただけでは描き直さず、知らせるだけ）
- 資料と一緒に絵を渡すときは、`assets/gen/<ページのid>-<枠>.png` に写す

## キャラクター

`deck.json` のページに `"_characters": [{"name": "案内役", "image": "assets/guide.png", "pose": "手を挙げる"}]` と書くと、そのページの最初の部品に、その姿で描く。

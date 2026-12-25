# 見せ方の辞書（dictionary/）

見せ方の考え方で選ぶ。1 件は、**どの描き方でも同じ部分**（選ぶ・避ける・組み方）と、**描き方ごとの実現**に分かれ、同じ id でつながる（[ADR 0043](../../docs/adr/0043-dictionary-core-and-ways.md)）。`catalog --text` で一覧、`catalog --out <フォルダ> [--taste pitch] [--brand "#…"]` で並べた画像が出る。

| 描き方 | 実現 | 置き場 |
|---|---|---|
| 図解 | そのまま描ける 1 ページの HTML（共通の部分も、この先頭に書く） | `core/dictionary/<id>.html` |
| 1 枚の絵 | 型の名前。`draw` に `"type": "bar-chart"` のように書く（キーは [`intake.md`](../../skills/image-slide/references/intake.md)） | `skills/image-slide/dictionary/types.json`（言葉は `scripts/prompt.py` の `TYPE_NOTES`） |
| 動き | 図解の見本に、時間の属性だけを足した HTML・出す順・間 | `skills/motion-slide/dictionary/<id>.html` |

`catalog --text` の「描き方」の行に、描き方ごとに「ある／まだ無い」が出る。`catalog --mode image` のように書くと、その描き方で描けるものだけを並べる。

- **写して使う。** エンジンは見本の名前を知らないので、写したあとは何を書き足しても、消してもよい
- 数字と文は架空の例。**全部、自分の中身に替える**。`replace` に書いてある所（図の長さ・面積・位置）も計算し直す
- 合うものが無ければ、使わずにゼロから描く

## 先頭のコメントの項目

| 項目 | 書くこと |
|---|---|
| `title` | 見せ方の名前 |
| `choose`・`avoid` | 選ぶとき・避けるとき |
| `composition` | どう組むか |
| `applications` | ほかの題材への当てはめ |
| `final` | 最後に残る形。主役はどれか |
| `max_parts` | 要素の数の上限 |
| `order` | 段階で出すなら、出る順（秒は書かない） |
| `on_page` | 声が無くても伝わるための一文を、どこに置くか |
| `replace` | 写したあとに替える所 |

`title`〜`applications` は、動画の演出辞書と同じ項目名。

1 枚の絵と動きの側にだけある項目: `of`（つながる芯の id）・`motion_orders`（出す順）・`pause`（間の取り方）。

## 足す・外の見本を読む

- 芯に同じ見せ方があるなら、選ぶ・避けるを描き方の側に書き直さず、id でつなぐ（絵は `of`、動きはファイルの名前）
- 動きの見本は、時間の属性を消すと芯の見本と 1 字も違わない形にする（試験が見る）

- 同梱に足すなら `dictionary/<名前>.html`。3 つのテイストで誤りも警告も出ないこと（`bash core/tests/run.sh recipes`）。実在の会社・人・製品の名前と、出どころの怪しい数字を入れない
- 手元だけの見本や辞書は、設定の `dictionary` にフォルダか `.json` を書くと、一覧に一緒に出る（読むだけで、写さない）

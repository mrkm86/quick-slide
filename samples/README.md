# 同梱の見本

## 資料のフォルダの見本（`decks/`）

3 つのスキルと入口（`quick-slide`）が作る形の見本。そのまま `build` で書き出せる。色（`--brand`）とテイスト（`--taste`）を替えて試してよい。

| フォルダ | 描き方 | 見どころ |
|---|---|---|
| [`decks/meeting/`](decks/meeting/deck.json) | 図解（`html`） | 数字を面積・長さ・位置で見せる 5 ページ |
| [`decks/picture/`](decks/picture/deck.json) | 1 枚の絵（`image`） | 絵の中に文字まで描いたページ。描いた絵は `assets/gen/` に置いてあり、枠を使わずに書き出せる |
| [`decks/steps/`](decks/steps/deck.json) | 動き（`motion`） | 時間の属性を全部使った 6 ページ |
| [`decks/mixed/`](decks/mixed/deck.json) | 混ぜた 1 冊 | 表紙は絵・中は図解・3 ページ目だけ順に出る |

```bash
python3 skills/quick-slide/scripts/slide.py build samples/decks/mixed --out /tmp/mixed --format pdf,png,thumbs
```

数字はどれも架空。検査に誤りが無いことを `core/tests` が確かめる。

## 守ること

- 画像はリポジトリの履歴に残り続ける。描き直しはまとめて行う
- 人名・社内の名前・顧客や他製品の名前を書かない（AGENTS.md）

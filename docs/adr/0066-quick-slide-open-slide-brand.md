# 0066: open-slide の画面を Quick Slide の名前にし、同梱のソースから入れる

- 状態: 採用（2026-12-30）
- 関係: [ADR 0062](0062-open-slide-in-this-repo.md)（取り込みと dist）・[ADR 0063](0063-open-slide-workspace.md)（作業場所の導入。`core` の取得先をこの ADR が引き継ぐ）

## 文脈

open-slide の画面を、Quick Slide の画面として配る。名前・ロゴ・アイコンを替え、画面から `open-slide` を更新させない
（版の更新は Quick Slide の更新の手順だけで行う）。公開の npm の版を入れたままでは、直したソースが届かない。

## 決めたこと

- **入れ方**: 作業場所は今までどおり `@open-slide/cli` の `init` で作り、`@open-slide/core` は、同梱の `open-slide/` を
  作業場所の中で `npm pack --ignore-scripts` した `open-slide-core-<版>.tgz` を、相対の `file:` で入れる
  （作業場所を移しても `npm install` し直せる）。固定する版は `CORE_VERSION` の 1 か所
- **配布元が無い・版が違う・`pack` に失敗したとき**は、公開の版に切り替えず、止まって案内する（通信の案内とは別の文）
- **入れた物の確かめ**: 依存の指定と lock の `resolved` が `file:` であること、lock の `integrity` が直前に作った
  配布ファイルの SHA-512 と同じこと、展開した版と `bin.js`。見るのは作るときだけで、後から配布ファイルと lock の
  両方を書き換えられた場合の真正性は確かめない
- **すでにある作業場所は変えない**（移行も検証もしない）。公開の版を入れてある作業場所は、上流の名前と更新の確認が残る
- **名前とアイコン**: タブの題・サイドバーの見出しは「Quick Slide」。ロゴと `favicon.svg` は `web/studio/icon.svg`、
  `favicon.ico` は `web/studio/favicon.png` を ICO の入れ物に包んだもの。言語の 5 つは、画面に出る名前だけを替える
- **由来の表示**: 版の表示の下に、全言語で同じ `Based on open-slide` を 1 行。README にも 1 行ある。版の表示
  （取り込んだ版の `v2.6.0`）は残すが、押せなくする

## 直したファイル（`open-slide/` の中。どれも `open-slide/` からの相対）

| ファイル | 直したこと |
|---|---|
| `src/app/index.html`・`src/app/lib/use-document-title.ts` | タブの題 |
| `src/app/favicon.svg`・`src/app/favicon.ico`・`src/app/assets/open-slide.svg` | アイコンとロゴ（ファイル名は変えない） |
| `src/locale/en.ts`・`ja.ts`・`es.ts`・`zh-cn.ts`・`zh-tw.ts` | `appTitle` と、更新の文の中の名前。エージェント無効時の文（`disabled`）から設定ファイル名を外す |
| `src/app/components/sidebar/sidebar-footer.tsx` | 更新のカードと「新機能」の入口、更新の確認の開始を外し、由来の 1 行を足す |
| `src/app/components/command/command-menu.tsx` | 更新と「新機能」のコマンドを外す |
| `src/app/app.tsx` | 「新機能」の画面を外す |
| `src/vite/api-plugin.ts` | 更新の口（`/__update-check`・`/__update-package`・`/__release-notes`）を登録しない |
| `src/app/lib/sdk.ts` | `meta` に任意の `kind`（デッキの種類）を足す |
| `src/app/routes/home.tsx` | 一覧のカードに、`meta.kind` があるときだけ札を出す（中身から推測しない） |

`dist/` はこの `src/` から作り直す（`src/vite` は配布ファイルに入らないので、更新の口は `dist/` を作り直して効く）。

## 変えなかった物と理由

- **エージェントの欄の入口・設定・動き**: 取り込んだ版のまま（文は、無効のときの 1 文から設定ファイル名を外しただけ。
  別の名前には書き換えない。設定ファイル名そのものは `open-slide.config.ts` のまま）
- **パッケージ名 `@open-slide/core`・設定ファイル名・`slides/`・localStorage のキー・仮想モジュール名・
  `node_modules/.open-slide/`・雛形・同梱の作成用スキル・エージェントに渡す文・コンソールの文**:
  利用者の画面に出ないか、変えると雛形や `import` が壊れる。上流の更新で衝突を増やさない
- **使われなくなった部品のファイル**（更新のカード・「新機能」の画面・`routes/update.ts` など）: 上流との差を小さくするため残す。
  `routes/update.ts` は、エージェントの SDK を入れる処理も使っている

## 分かっている制限

- `src/app/lib/page-context.tsx` の例外の文（部品の使い方の誤り）は、デッキのエラーに含まれると画面に出うる。
  再起動に失敗したときの API のエラー（`vite/routes/restart.ts`）も名前を含む。正常な画面には出ないので変えていない
  - 誤ったデッキのエラー画面にパッケージ名 `@open-slide/core` が出る点は、**担当者の判断で制限として受け入れた**。
    パッケージ名は変えない決まりで、エラーを直す手がかりにもなる。エラー画面は例外の文やスタックをそのまま出すので、
    この 1 文を直しても、ほかのエラーでは名前が出ることがある
- エージェントの欄を開くと、この機体に `claude`・`codex` の CLI があって SDK が無い場合、上流の動きとして
  作業場所で `npm install -D <SDK>` が走る（通信する）。この ADR では変えていない
- 画面の Google Fonts と SVGL（ロゴの検索）は、利用者の操作に応じて通信する
- **Windows の実機は未確認**（`npm pack` を使う導入と、画面の名前・アイコン）

## 確かめ方

- `core/tests/test_open_slide_workspace.py`（偽の `npm`）: `pack` → 相対の指定で `install`、失敗の扱い、版が 1 か所
- `tests/test_open_slide_dist.py`: `dist` が `src` と合うこと、上流から直したファイルが上の表だけであること、言語ファイルの
  どの行にも上流の名前が無いこと
- `tests/test_open_slide_brand_e2e.py`（`QUICK_SLIDE_OPEN_SLIDE_E2E=1`）: 本物の導入と Chrome で、5 言語の題・ロゴ・
  見える文字、上流への要求が出ないこと（Node に差した部品と Chrome の要求の記録。OS 全体の通信の証明ではない）。
  開くメニュー・欄・ダイアログは、試験の中の名前つきの一覧（`HOME`・`DECK_ITEMS`）で、1 つでも開けなければ落ちる。
  エージェントを無効にした作業場所の欄も 5 言語で見る。接続した CLI が要る欄の中の部品（モデル・権限・履歴）と
  発表中の画面は、この一覧に無い（文は上の言語ファイルの試験で確かめる）

## 採らなかった案

- **公開の版を入れて、起動後に画面のファイルを書き換える**: `npm install` のたびに消え、更新の口は `dist` の中にある
- **更新の文や部品のファイルを消す**: 上流の取り込みで衝突が増える
- **すでにある作業場所も入れ直す**: 利用者の依存やデッキに触れる。範囲外

# 0062 open-slide の core をこのリポに取り込み、dist を追跡して配る

- 状態: 採用（2026-12-30）
- 関係: [ADR 0056](0056-image-pages-on-open-slide.md)・[ADR 0058](0058-export-open-slide-from-outside.md)（open-slide を外から使う）。手順は [`../UPSTREAM.md`](../UPSTREAM.md)

## 文脈

open-slide（MIT）の画面を、Quick Slide の画面として配る。名前を替える・不具合を直すにはソースが要る。
このリポは改名せず、GitHub の fork にもしない。

## 決めたこと

- 上流の `packages/core` を `git subtree split` で切り出し、`open-slide/` に squash で取り込む。上流の履歴は入れない
- 上流の根の `LICENSE` は切り出した物に含まれないので、`open-slide/LICENSE` としてそのまま足す。
  ルートの `LICENSE` の対象から `open-slide/` を除き、`THIRD-PARTY-NOTICES.md` に出どころを書く
- 配布ファイルは **(A)**: `open-slide/dist` を生成物としてリポに入れ（約 0.5 MB）、導入のときに
  `npm pack --ignore-scripts` で tarball を作る
- この Issue では上流の中身を 1 バイトも変えない。`open-slide/` に足したのは `LICENSE`・`LICENSE.third-party.md`・`dist/` だけ

## 却下した案

- **(B) tarball を GitHub Release の添付にする。** プラグインはリポを丸ごと配る。(B) では導入にネットワークと
  リリースの手順が増え、手元の写しと配布ファイルの版がずれうる
- **導入のときにビルドする。** 利用者の機械に pnpm か開発用の依存が要り、同じ物ができる保証もない
- **GitHub の fork。** 別のリポの管理が増え、このリポの配り方（丸ごと 1 つ）に合わない

## dist が src と合っていること

- 道具は `tools/open_slide_dist.py`。写しの中で `tsdown 0.22.14`・`rolldown 1.2.5`・`typescript 7.0.2`（上流の
  `pnpm-lock.yaml` の版）に固定して作る。2.6.0 では、公開されている npm の `@open-slide/core@2.6.0` の `dist` と
  バイトで一致した（`rolldown` が 1.2.19 だと一致しない）。確かめた環境は Node 26.15.1・npm 11.21.3
- 控えは `tools/open_slide_dist.json`（道具の版・入力全体のハッシュ・`dist` のファイルごとのハッシュ）。
  依存の lock は持たない
- 速い試験はハッシュを照らす。`QUICK_SLIDE_OPEN_SLIDE_E2E=1` の試験は、実際に作り直してバイトで比べ、
  tarball を空の作業場所に入れて `open-slide dev` が 200 を返すまでを通す
- 版を固定していない依存（型の定義など）が更新されると、作り直しが一致しなくなることがある。
  そのときは E2E の照合が落ちる

## 第三者のコード

**`dist` に npm の依存は混ざっていない。** `#region` の印はすべて上流の `src/` を指す。

**`src` には第三者由来の部品がある。** `open-slide/src/app` はそのまま npm の tarball に入るので、著作権表示と
MIT の全文は `open-slide/LICENSE.third-party.md` に置く（`package.json` の `files` を変えなくても、npm が tarball に
入れる）。ルートの `THIRD-PARTY-NOTICES.md` は出どころと置き場所を書き、全文はそのファイルを指す。

- shadcn/ui（MIT）: `components.json`（`style` は `new-york`、`registries` の指定は無し）と、`components/ui/` の
  部品を原典（コミット `00d00f6a`）の同じ名前の部品と比べた。`data-slot` の構成とクラスの並びが共通で、
  行の一致は部品により 1〜7 割（Radix を Base UI に替え、見た目を作り直してある）。由来があると判断した。
  `components/command/command.tsx` も同じ形で、`styles.css` の `@custom-variant data-*` は原典の
  `packages/shadcn/src/tailwind.css` と、角丸の段階は `apps/v4/app/globals.css` と同じ
- svgl（MIT）: `provider-logo.tsx` の 2 つのロゴは、`// Marks from svgl.app` とあり、パスが原典
  （コミット `69f2cee9`）の `claude-ai-icon.svg`・`openai.svg` と一致する。ロゴは各社の商標でもある

## 公開の検査

`tools/public_check.py` は変えていない。取り込んだ物（上流の `LICENSE` を含む）に、今の決まりで当たる行は
無かったので、**例外は要らなかった**。`open-slide/` の中も外と同じく検査する。
将来の取り込みで、法的に残す表示が当たったら、その行に限った例外を足す（ファイルやフォルダごと除かない）。
そのとき、subtree の squash コミットはパスに `open-slide/` が付かないことに注意する。

## 取り込みと PR のマージ

次の取り込みは、squash コミットの `git-subtree-split` の行を起点にする。取り込みを含む PR は **merge commit** で
入れる。squash・rebase のマージと、取り込んだあとの rebase はしない。

## 確かめていないこと

- **Windows は未確認**（取り出し・`npm pack`・導入・dist の作り直し）。追跡しているファイルの最長のパスは
  65 文字（`open-slide/` の中は 64 文字）

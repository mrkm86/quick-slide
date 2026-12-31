# 前の版で作った作業場所を、Quick Slide の画面に切り替える

公開の npm の `@open-slide/core` を入れた作業場所（画面の名前が open-slide のもの）を、同梱の `open-slide/`
（画面の名前が Quick Slide のもの。[ADR 0066](adr/0066-quick-slide-open-slide-brand.md)）に入れ直す手順と、戻し方。
命令はありません。手で実行します。

- 資料（`slides/`・`themes/`・`assets/`）と `open-slide.config.ts` は変わりません
- `package.json`・`package-lock.json`・`node_modules/` は変わります
- npm の手順だけを確かめています。pnpm・yarn・bun などは未確認です
- `package.json` の元の指定が公開の版（例: `2.6.0`）でないとき（`file:`・git の URL など）は、この手順を使わないでください

## 先にすること

1. 画面を止める（`slide.py open-slide --stop`。自分で `npm run dev` などで起こした画面は、その端末で止める）
2. 作業場所のフォルダを、別の場所に丸ごと写して控える
3. 作業場所で、元の版と指定を控える

```sh
npm ls @open-slide/core
grep '@open-slide/core' package.json
```

## 切り替える

作業場所のフォルダで実行します。`SOURCE` は、Quick Slide を置いたフォルダの中の `open-slide/` です
（`package.json` があるフォルダ）。

```sh
SOURCE="<Quick Slide を置いたフォルダ>/open-slide"
VERSION=$(node -p 'require(process.argv[1]).version' "$SOURCE/package.json")
npm pack --ignore-scripts --pack-destination . "$SOURCE"
npm install --no-audit --no-fund --save-exact "./open-slide-core-${VERSION}.tgz"
```

できた `open-slide-core-<版>.tgz` は消さないでください（`package.json` がこのファイルを指しています）。

画面を起こし直します（`slide.py open-slide`）。タブの題が「Quick Slide」なら切り替わっています。
`package-lock.json` の `node_modules/@open-slide/core` の `resolved` が `file:open-slide-core-<版>.tgz` になります。

`slide.py open-slide` は Quick Slide の既定の作業場所だけを開きます。ほかの場所の作業場所は、いつもの起こし方で起こします。

## 戻す

版を控え忘れた場合でも、切り替える前なら作業場所で `npm ls @open-slide/core` を実行し、今入っている版を確認できます。

画面を止めてから、作業場所のフォルダで、控えた公開の版を指定して入れ直します。

```sh
npm install --no-audit --no-fund --save-exact "@open-slide/core@<控えた版>"
```

画面を起こし直します。タブの題が「open-slide」、`resolved` が npm の配布元の URL に戻ります。
使わなくなった `open-slide-core-<版>.tgz` は消せます。

## 資料が変わっていないことを確かめる（任意）

切り替える前・切り替えた後・戻した後に、作業場所で次を実行し、控えどうしを `diff` します。
控えの置き場は、作業場所の外にします（macOS・Linux の例。Windows では同じ SHA-256 を出す手段を使います）。

```sh
for d in slides themes assets; do [ -d "$d" ] && echo "$d あり" || echo "$d なし"; done
find slides themes assets -type f -exec shasum -a 256 {} + 2>/dev/null | LC_ALL=C sort
shasum -a 256 open-slide.config.ts
```

## 確かめた結果（2026-12-31）

使い捨ての作業場所で、公開の npm の `@open-slide/core` 2.6.0 → 同梱（2.6.0）→ 公開の 2.6.0 の順に流しました。
Node v26.15.1・npm 11.21.3・macOS。

| 段階 | `resolved` | タブの題 | favicon |
|---|---|---|---|
| 切り替える前 | npm の配布元の URL | open-slide | 公開の版のもの |
| 切り替えた後 | `file:open-slide-core-2.6.0.tgz` | Quick Slide | 同梱のソースと一致 |
| 戻した後 | npm の配布元の URL | open-slide | 切り替える前と一致 |

- 版の番号が同じでも、どちらの向きも npm は中身を入れ替えました
- 3 つの段階で、`slides/`・`themes/`・`assets/` のファイルと `open-slide.config.ts` の SHA-256 は同じでした
- 3 つの段階のどれでも、`slide.py open-slide` で画面が起き、`--stop` で止まりました（作業場所を同梱の版に入れ直すことはしません）
- Windows は未確認です

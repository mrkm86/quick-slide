# open-slide のデッキを PDF・PPTX に書き出す

`python3 <このスキル>/scripts/slide.py export-open-slide [--workspace <作業場所>] --deck <デッキの id> --out <出力先のフォルダ>`

前提: Chrome（headless shell）が要る。無ければ終了コード 4 で止まるので、`quick_slide_setup.py --setup` で入れる（入れてよいかを先に聞く）。

| 引数 | 中身 |
|---|---|
| `--workspace` | open-slide の作業場所。省けば Quick Slide の既定の場所（`slide.py open-slide` で作る。無ければ終了コード 4） |
| `--format` | `pdf`・`pptx`（編集できる形）・`image-pptx`（ページを画像にした形）。繰り返せる。省けば 3 つ全部 |
| `--timeout` | 締め切りの秒数（既定 600。子プロセスを止める時間は含まない） |

**PDF の生成そのものは 55 秒が上限で、`--timeout` を延ばしても変わらない**（open-slide が印刷の終わりを 60 秒で打ち切るため）。

出るファイルは `<id>.pdf`・`<id>.pptx`・`<id>.image.pptx`。同じ名前があれば、全部の形式がそろってから 1 つずつ置き換える（失敗・時間切れでは前のファイルが残る）。置き換えている最中に中断の合図が来たときは、最後まで置き換えてから終了コード 1 になる。
終了コードは 0=成功／1=書き出せなかった・時間切れ／2=入力の誤り／4=道具が足りない（Node・puppeteer-core・Chrome・作業場所の `@open-slide/core`）。

既定の作業場所のパスは、`quick_slide_setup.py --doctor` の「open-slide の作業場所」の行に出る（置き場の決まりは `core/slidecore/places.py`・[ADR 0063](../../../docs/adr/0063-open-slide-workspace.md)）。
画面の Download メニューからも書き出せる（HTML はそちらだけ）。

利用者が画面を開いたままでも使える。作業場所は読むだけで、写し（`package.json`・`open-slide.config.ts`・`slides/`・あれば `themes/`・`assets/`。`node_modules/` はリンク）の側でサーバと Chrome を起こし、終わったら止めて写しを消す。

- 画面で直したノートは、保存される（`Saved` と出る）前に書き出すと入らない
- `open-slide.config.ts` が、写すもの以外のファイルを import していると読み込めず、終了コード 1 になる
- 写すファイルやフォルダに、作業場所の外を指すリンクがあると終了コード 2（中を指すリンクは、中身を写す）
- 締め切りは写しの途中でも見るが、応答しないファイルシステム（切れたネットワークの置き場など）の読み込みは中断できない（既知の限界）
- サーバや Chrome の出すログが合計 64MiB を超えたら、終了コード 1
- 設定のコードは実行される。信頼できる作業場所にだけ使う

## Web フォントのデッキ

**形式を分けて頼む**（`--format` を 1 つずつ）。締め切りは頼んだ形式の合計に掛かり、1 つでも間に合わないと、できていた形式も含めて何も出力しない。

Web フォントを使うデッキは、フォントの埋め込みに時間がかかることがある（`pptx`・`image-pptx`）。open-slide の書き出しの動きで、画面の Download メニューから出しても同じ。書き出しを 60 秒より長く待つと、1 回だけ知らせる。確かめたデッキでは、この命令で `pptx` は 377 秒で出た。`image-pptx` は既定の 600 秒では出なかった。`--timeout` で延ばせるが、`image-pptx` が何秒で出るかは確かめていない。

## 編集できる PPTX で落ちるもの（伝える）

編集できる `pptx` では、擬似要素（`::before`・`::after`）の背景のグラデーションが落ちる（open-slide の変換の限界。この命令では直さない）。グラデーションの上に白い文字を置いたページは読めなくなりうるので、そのときは `image-pptx` を使う。

## PDF で落ちるもの（伝える）

open-slide の PDF の作りで、次が落ちる。画面の Download メニューから出しても同じ。

- 要素の背景のグラデーション
- 影（`box-shadow`）
- 擬似要素（`::before`・`::after`）の背景（グラデーションも画像も）

**グラデーションの上に白い文字を置いたページは、PDF で地が消えて読めなくなりうる。** そのときは `image-pptx` を使う。PDF に発表者ノートは入らない。

## 版

確かめた `@open-slide/core` は **2.6.0**。違う版は警告を出して続ける。版を上げるときは、書き出しを通して中身を見る。壊れやすい所:

| 頼っている所 | 壊れ方 |
|---|---|
| ボタンと項目の英語の名前（`Download`・`Export as PDF`・`Export as PPTX`・`Export as image PPTX`） | 項目が見つからず時間切れ |
| 言語の保存の鍵 `open-slide:locale`（非公開） | 表示の言語が変わり、名前が合わなくなる |
| 画面の幅（狭いと Download が別のメニューにまとまる） | ボタンが見つからない |
| 設定の `build.allowHtmlDownload`（2.6.0 の `dev` は `false` でもボタンを出す） | 版が変わって従うようになると、ボタンが見つからない。備えて、写しの側の設定で打ち消している |
| PDF が `window.print()` と `afterprint` で作られていること | 作り方が変わると PDF が出ない・空になる |
| 宛先 `/s/<id>` と、ダウンロードの出し方 | 開けない・受け取れない |
| `node_modules/.open-slide/` と `OPEN_SLIDE_CACHE_DIR`（非公開） | 写しで分けたつもりの状態が混ざる |
| `open-slide dev` が子プロセスでサーバを起こすこと | 親だけを `SIGKILL` で落とすと子が残りうる（この命令は組ごと止める） |

本物の通し: `QUICK_SLIDE_FRESH_E2E=1 bash tests/run.sh -k OpenSlideExportEndToEnd`（ネットワーク・Poppler・LibreOffice が要る）。

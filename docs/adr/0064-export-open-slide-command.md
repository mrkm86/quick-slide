# 0064 open-slide の書き出しの命令は、共通の芯に置き、作業場所の写しから出す

- 状態: 採用（2026-12-30）
- 関係: [ADR 0058](0058-export-open-slide-from-outside.md)（外から命令で動かせることの確かめ）

## 決めたこと

`slide.py export-open-slide` を足し、open-slide のデッキを PDF・PPTX 2 形式に書き出す。使い方は `skills/quick-slide/references/export-open-slide.md`。

- **置き場は共通の芯**（`core/slidecore/open_slide_export.py` と `core/web/open_slide_*.mjs`）。どの描き方のページでも、デッキを丸ごと出すだけなので、3 つの描き方に寄せない。共通の `cli.py` の口には足さない（`video`・`screen` と同じく `slide.py` が振り分ける）
- **作業場所の写しから出す。** `node_modules/` はドットで始まるもの（`.open-slide`・`.vite` など）を除いて 1 つずつリンクする。scope（`@…`）は実フォルダにして中身を 1 つずつ（Windows はフォルダを junction、ファイルは写し）
- **作業場所の外を指すリンクは断る**（終了コード 2）。写す 1 つずつの実体を見る。たどると外の中身が出力に入りうる。中を指すリンクは中身を写す
- **置き場は、写しの側で Vite の `loadConfigFromFile` に読ませて知る。** open-slide の起動と同じ読み方なので、関数の形の設定も扱える。静的な解析はしない。写すのは `package.json`・設定・`slides/`・`themes/`・`assets/`（置き場を設定で変えていればその先）だけで、import の先は追わない
- **設定は薄い包みで上書きする。** 利用者の設定を別名で写し、`agent.enabled: false` と `build.allowHtmlDownload: true` を足した `open-slide.config.ts` を置く
- **サーバの番号は、写しに書かれた `server.json` を読む。** 写しは自分だけのものなので、そこに出るのは起こしたサーバ。空き番号が先に取られて隣へ移っても、そのままつなぐ
- **Chrome は Python が直に起こし、Node は `--remote-debugging-port=0` の口へつなぐ。** 起こした子はどれも Python が持つ組になり、Node が固まっても止められる。`puppeteer.launch` だと Chrome が別の組になり、Node が先に落ちると番号が分からなくなる。通常の起動引数は自分で渡す
- **子は組が空になるまで見て止める**（`oscompat.stop_group`）。`kill_group` は子が先に終わると戻るので、`SIGTERM` を無視する孫が残る。`kill_group` の動きは変えない
- **`HOME` などを分けるのは、設定の読み込みとサーバだけ。** Chrome はプロファイルだけを分ける（利用者の字体が見えなくならないように）
- **締め切りは作業の分**（`--timeout`・既定 120 秒）。止める時間は別の上限（猶予 5 秒ずつ）
- **写しは 1MiB ずつ読み書きして、締め切りを見る。** 通常のファイルでないもの（名前つきパイプなど）は開かずに断る。応答しないファイルシステムの読み込みは中断できない（既知の限界）
- **子のログはファイルに流し、合計 64MiB を超えたら終了コード 1。** PIPE と読み取りスレッドは足さない
- **出力は、同じフォルダの一時ファイルにそろえ、子を止めてから 1 つずつ置き換える。** 途中で置き換えに失敗したら、どれを置き換えたかを出して終了コード 1。排他ロックと、前のファイルへの戻しはしない
- 作業場所の確かめ（`check`・`Stop`・`DECK_ID`）は `core/slidecore/open_slide_workspace.py`（[ADR 0063](0063-open-slide-workspace.md)）に置き、`image_slide.py open-slide` と共に使う。Node の版と、パッケージの名前と版も同じ所を読む

## 却下した案

- **Node の `puppeteer.launch` で起こして PID を書き出す**: 起こしてから書くまでに落ちると Chrome が残る
- **ポートと PID の親子を確かめる**: 写しに新しくできる状態ファイルで足りる。親子の調べ方は OS ごとに違う
- **設定の import を静的にたどって写す**: 書き方が多く、取りこぼす。読み込めなければ理由を出して止まれば足りる
- **複数の出力をまとめて戻せるようにする**: 同じ名前の一括の置き換えは OS に無く、戻しの失敗という状態が増える
- **同じ出力先への同時の書き出しをロックする**: 置き換えはファイルごとに一度に起き、壊れたファイルはできない

## 確かめたこと・確かめていないこと

macOS で、`@open-slide/core` 2.6.0 と headless shell を使って 3 形式を出し、ページ数・順番・大きさ・ノート・画像・画面での直しの反映を試験で見た。**Windows と Linux の本物の通しは未確認。** PowerPoint・Keynote で開いた見た目と、実際の作業場所（画面を開いたまま）への書き出しは、人が確かめる。

# 0045. 動画も `--format` で選ぶ

- 状態: 採用（2026-12-26）
- 関わる所: `core/slidecore/{cli,outputs,modes}.py`・`skills/motion-slide/scripts/video.py`

## 決めたこと

- `build --format mp4` で `deck.mp4` を出す。撮る中身は motion-slide の `video.py` のまま。芯は、書き終えた `deck.html` を渡すだけ
- **書いたときだけ撮る。** `--format` を省いたときの 4 つ（pptx・pdf・png・thumbs）には入れない。動画の長さの 2〜4 倍かかり、`ffmpeg` も要るため
- 順に出るページも `player` も無い資料は rc=2、`ffmpeg` が無ければ rc=4。どちらも、描き始める前・前の出力を消す前に断る
- 一部だけを描き直したとき、古くなった `deck.mp4` は PDF・PPTX と同じく消して知らせる
- 台本の JSON で作る前からの口（image-slide の `--script`・前の html-slide）の `--format` は、今までの 4 つのまま
- `video` の入口は残す（途中から・コマ数・音なし・時刻表は、こちらだけが持つ）

## 捨てた案

- **`video` の引数を全部 `build` に移す**: 描き方の 1 つだけが使う引数が、3 つのスキルの共通の入口に 6 つ増える

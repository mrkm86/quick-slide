# AGENTS.md — Quick Slide で作業するエージェントへの指示

## 0. 最初に守ること

1. **このリポは配布物そのもの。** プラグインの登録はリポジトリの丸写しで、`.gitignore` は見られない。Codex は `.git` ごと配る（履歴も出る）。
   - 直下に置くのは配ってよいものだけ。実験・検分の置き場はリポジトリの外（`../quick-slide-v2-scratch/` など）
   - 例外: 試しの画像・書き出したファイルは、このリポジトリの `tmp/` に置く（フォルダごと `.gitignore` 済み・コミットしない）。
     作業の結果を見せるときは、ここに置いて相対パスで伝える（別のフォルダに置くと、見る側がプロジェクトを切り替えることになる）。
     題材は問わない。丸写しの配り方では `tmp/` も一緒に出るので、ほかの機械へ丸ごと写すときは `tmp/` を除く
   - **人名・社内の名前・顧客や他製品の名前・社内のパスを書かない。** コード・コメント・テスト・文書・コミットメッセージのどれにも。
     公開リポジトリなので、**PR の本文・Issue・コメントも同じ**（push したものは PR の控えとして残り、こちらからは消せない）
   - コミットの作者は GitHub の隠しアドレス（`…@users.noreply.github.com`）にする
   - **push の前の検査を、機械ごとに一度入れる:** `python3 tools/public_check.py install`（全体の hooks も今までどおり呼ぶ）。
     社内の名前の一覧はリポジトリの外に置き、`git config quick-slide.denylist <ファイル>` で場所を教える。
     hooks の無い機械でも `bash tests/run.sh` の `test_public_check` が追跡しているファイル全体を見る
   - コミットしていない編集もそのまま配られる
2. **画像は ChatGPT のサブスク枠で描く。** 実行時に絵を描くのは `codex` CLI。従量課金 API を既定にしない
3. **置き場は `places.py` を通す。** データの置き場（`QUICK_SLIDE_HOME`・既定 `~/.quick-slide/`）やキャッシュの場所を、ほかの場所に書かない。
   文書でも絶対パスを書き散らさない（改名・移管のときに直す場所を1か所にする）
4. **仕様の判断に迷ったら実装せず質問する。**

## 1. 構成

| パス | 中身 |
|---|---|
| `.claude-plugin/`・`.codex-plugin/`・`.agents/plugins/` | プラグインのマニフェスト（Claude Code と Codex） |
| `core/` | 3 つのスライドのスキルの**共通の芯**: `slidecore/`（Python。資料の読み込み・ブランドと色の導出・テイスト・絵の生成・検査・書き出し・置き場・OS の違い）、`web/`（ブラウザで動くもの。検査の本体 `check.js`）、テイスト・絵の辞書・共通の文書・検品の基準・受けた指摘（`docs/adr/0040-one-core-three-modes.md`） |
| `skills/html-slide/` | 描き方: 1 ページ 1 ファイルの自由な HTML から PDF・画像・1 枚で完結する HTML |
| `skills/image-slide/` | 描き方: 画像生成で 1 枚ずつ描く資料 |
| `skills/motion-slide/` | 描き方: html-slide のページに時間の指定を足し、順を追って見せる資料。発表の部品（一覧・自動再生・台本・音）と動画の書き出し |
| `legacy/html-slide/`・`legacy/motion-slide/` | 前の版のエンジン（編集できて動く PPTX・場面が動く HTML 1 枚）。サーバがまだ呼ぶので残してある。新しい機能は足さない |
| `skills/quick-slide/` | 会話の入口。3 つの描き方を選んで混ぜ、言葉での直しを「どのページの・どの層を・どうする」に読み替える（`docs/adr/0041-edits-by-name.md`）。前の画面に入れる手順は `references/app.md` |
| `skills/illust/` | 挿絵を SVG で描いて確かめ、PNG にする（エンジンからは呼ばない。サーバが呼ぶ） |
| `samples/decks/` | 資料のフォルダの見本 4 冊（図解・1 枚絵・動き・混ぜた 1 冊）。試験と一覧の画像もここを読む |
| `samples/` | 前の画面に入る見本（モードごとに 1 冊。最初の起動で入る）。台本の正本は `samples/<見本>/script.json`、`built/` は `samples/build.py` が書く（手で直さない。`docs/adr/0007-bundled-samples.md`） |
| `src/quick_slide/studio/`・`web/studio/` | 言葉で直す画面（`slide.py screen <作業フォルダ>`）。資料のフォルダをそのまま映す。DB も前のサーバも使わない（`docs/adr/0042-screen-by-words.md`） |
| `src/quick_slide/`（上のほか）・`web/app/` | 前の画面の常駐サーバ（台本係・描き係のワーカーを含む）と画面（段の進め方は `docs/DESIGN.md` §7、控えは `docs/P1-NOTES.md`〜`docs/P5-NOTES.md`） |
| `CHANGELOG.md`・`tools/release.py` | 版ごとの変更（そのまま GitHub のリリースの本文になる）と、版を上げる手伝い。手順は `docs/RELEASING.md` |

何を芯に置き、何を描き方ごとに置くかは [`core/PRINCIPLES.md`](core/PRINCIPLES.md)（下書き）。18 観点のいまの状態は [`core/MATRIX.md`](core/MATRIX.md)。
`core/` か `skills/{html,image,motion}-slide/` を変えたら `python3 core/audit/audit.py` を流す（`bash core/tests/run.sh` にも入っている）。

エンジンは状態を持たず、ほかのスキルを呼ばない（素材はファイルで受ける）。

## 2. エンジンの正本はここ

- `core/`・`skills/html-slide/`・`skills/image-slide/`・`skills/motion-slide/` が正本。スキルのフォルダは、ほかの環境からシンボリックリンクで使われていることがある
- そのため **このリポは普段 `main` を checkout したままにする。** 試しは `git worktree` で行う（ブランチを切り替えると、リンク越しに使っている側も変わる）
- **同じ中身のプログラムを 2 か所に置かない。** 置き場・キャッシュ・Chrome の探し方・OS の違いなどは `core/slidecore/` の 1 本を読む（写しが出来たら `core/tests` が落ちる）
- サーバがエンジンの場所を決めるのは `src/quick_slide/paths.py` の `engine_path` の 1 か所

## 3. テスト

```bash
bash skills/image-slide/tests/run.sh   # 本物の Codex は呼ばない
bash core/tests/run.sh                 # 芯と html-slide（本物の Chrome で描いて測る）
bash legacy/html-slide/tests/run.sh    # 前の版（サーバが呼ぶ）
bash legacy/motion-slide/tests/run.sh
bash skills/illust/tests/run.sh
bash tests/run.sh                      # サーバと画面（本物のヘッドレス Chrome で画面を開く試験を含む）
QUICK_SLIDE_FRESH_E2E=1 bash tests/run.sh   # 上に加えて「配った機体」の通し（写しと空の HOME で導入から書き出しまで。puppeteer-core と Chrome を落とす）
```

テストは使い捨ての `QUICK_SLIDE_HOME` とキャッシュで走り、実の置き場を読まない・書かない。
PR では、GitHub Actions が同じものを Windows で回す（`.github/workflows/test.yml`。**回るのは、PR の下書きを外したときと、ラベル `windows` を付けたとき**。push のたびには回さないので、PR は下書きで出し、直しが収まってから下書きを外す。そのあとに push したら、ラベルを付け直す。文書だけの変更・リリースの PR・main への push では回さない。macOS は公開後に足す・`docs/adr/0023-ci-windows-first.md`）。

## 4. 進め方

- 設計判断はスキルの `docs/adr/` か、リポ全体なら `docs/adr/`（1判断1ファイル。採った案と却下した案、その理由）
- **動かして確かめていないものを「完了」と書かない**

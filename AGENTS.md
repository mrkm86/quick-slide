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
| `core/` | 3 つのスライドのスキルの**共通の芯**: `slidecore/`（Python。資料の読み込み・ブランドと色の導出・テイスト・絵の生成・検査・書き出し・置き場・OS の違い）、`web/`（ブラウザで動くもの。検査の本体 `check.js`）、テイスト・共通の文書・検品の基準・受けた指摘（`docs/adr/0040-one-core-three-modes.md`） |
| `skills/html-slide/` | 描き方: 1 ページ 1 ファイルの自由な HTML から PDF・画像・1 枚で完結する HTML |
| `skills/image-slide/` | 描き方: 画像生成で 1 枚ずつ描く資料 |
| `skills/motion-slide/` | 描き方: html-slide のページに時間の指定を足し、順を追って見せる資料。発表の部品（一覧・自動再生・台本・音）と動画の書き出し |
| `skills/quick-slide/` | 会話の入口。3 つの描き方を選んで混ぜ、言葉での直しを「どのページの・どの層を・どうする」に読み替える（`docs/adr/0041-edits-by-name.md`）。導入と更新は `references/setup.md` |
| `open-slide/` | 上流 open-slide（MIT）の core を取り込んだもの。手で直す前に `docs/UPSTREAM.md`（更新の取り込み・dist の作り直し。`docs/adr/0062-open-slide-in-this-repo.md`） |
| `samples/decks/` | 資料のフォルダの見本 4 冊（図解・1 枚絵・動き・混ぜた 1 冊）。試験と一覧の画像もここを読む |
| `src/quick_slide/studio/`・`web/studio/` | 言葉で直す画面（`slide.py screen <作業フォルダ>`）。資料のフォルダをそのまま映す。DB は使わない（`docs/adr/0042-screen-by-words.md`） |
| `src/quick_slide/`（上のほか） | 画面が使う部品（CLI の探し方・子プロセスの起こし方・文を書く CLI の呼び方）と、版の番号・更新の確かめ。**`__init__.py` の場所と `__version__ = "…"` の形は変えない**（手元に入っている前の版の更新の道具が、ここを読んで成功を判定する） |
| `CHANGELOG.md`・`tools/release.py` | 版ごとの変更（そのまま GitHub のリリースの本文になる）と、版を上げる手伝い。手順は `docs/RELEASING.md` |

何を芯に置き、何を描き方ごとに置くかは [`core/PRINCIPLES.md`](core/PRINCIPLES.md)。18 観点のいまの状態は [`core/MATRIX.md`](core/MATRIX.md)。
`core/` か `skills/{html,image,motion}-slide/` を変えたら `python3 core/audit/audit.py` を流す（`bash core/tests/run.sh` にも入っている）。

エンジンは状態を持たず、ほかのスキルを呼ばない（素材はファイルで受ける）。

## 2. エンジンの正本はここ

- `core/`・`skills/html-slide/`・`skills/image-slide/`・`skills/motion-slide/` が正本。スキルのフォルダは、ほかの環境からシンボリックリンクで使われていることがある
- そのため **このリポは普段 `main` を checkout したままにする。** 試しは `git worktree` で行う（ブランチを切り替えると、リンク越しに使っている側も変わる）
- **同じ中身のプログラムを 2 か所に置かない。** 置き場・キャッシュ・Chrome の探し方・OS の違いなどは `core/slidecore/` の 1 本を読む（写しが出来たら `core/tests` が落ちる）

## 3. テスト

```bash
bash skills/image-slide/tests/run.sh   # 本物の Codex は呼ばない
bash core/tests/run.sh                 # 芯と 3 つの描き方（本物の Chrome で描いて測る）
bash tests/run.sh                      # 画面・導入・更新（本物のヘッドレス Chrome で画面を開く試験を含む）
QUICK_SLIDE_FRESH_E2E=1 bash tests/run.sh   # 上に加えて「配った機体」の通し（写しと空の HOME で導入から書き出しまで。puppeteer-core と Chrome を落とす）
```

テストは使い捨ての `QUICK_SLIDE_HOME` とキャッシュで走り、実の置き場を読まない・書かない。
PR では、GitHub Actions が同じものを Windows で回す（`.github/workflows/test.yml`。**回るのは、PR の下書きを外したときと、ラベル `windows` を付けたとき**。push のたびには回さないので、PR は下書きで出し、直しが収まってから下書きを外す。そのあとに push したら、ラベルを付け直す。文書だけの変更・リリースの PR・main への push では回さない。macOS は公開後に足す・`docs/adr/0023-ci-windows-first.md`）。

## 4. 進め方

- 設計判断はスキルの `docs/adr/` か、リポ全体なら `docs/adr/`（1判断1ファイル。採った案と却下した案、その理由）
- **動かして確かめていないものを「完了」と書かない**

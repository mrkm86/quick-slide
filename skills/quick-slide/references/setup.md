# 導入・更新・Windows と Codex での注意

> 使う場面: Quick Slide を入れる・更新する／「足りない」と言われた／Windows・Codex で動かす。下の `${SKILL_DIR}` は `skills/quick-slide/` のこと。
> **前の画面（ホーム・台本係・デザインテンプレート・PowerPoint の取り込み）は無くなった。** 前の画面で作った資料と設定は消していない。データの置き場（既定 `~/.quick-slide/`）にそのまま残っているので、聞かれたらそう答える。新しい形へ移す道具は無い。

## Windows で使うとき（Python の呼び方）

- **このファイルの `python3` は、Windows では必ず `py -3` に読み替える。** `python3` は Microsoft Store のスタブで、`Python`
  とだけ出して終わる。`python` は `py -3` と版も入っているパッケージも違うことがあるので、**`py` が無いときだけ** `python` を使う
  （`--setup` が入れたパッケージは、`--setup` を流した Python にしか入らない。いつも同じ起こし方をする）
- **`py -3` が `No installed Python found!` と言うとき**（Codex の砂場の中など。利用者ごとに入れた Python の登録が見えない）:
  `python` の前に、`%LOCALAPPDATA%\Programs\Python\Python3*\python.exe` のうち 3.12 以上で一番新しいものを直に指して使う。
  `python` は PATH の先にある別の古い Python のことがある。Quick Slide は **3.12 以上**が要る
- **Python が見つからないとき**: `py -3 --version`・`python --version` を順に試す。Store のスタブ（`Python` とだけ出て終了
  コード 49）は「無い」とみなす。無ければ、利用者の同意を取ってから `winget install -e --id Python.Python.3.13 --scope user`
  を流す（winget が無ければ python.org の入手先を案内する）。入れたらターミナルを開き直してもらう
- 診断の「置き場のアクセス権」「置き場のクラウド同期（OneDrive）」「長いパス」は Windows だけの確かめ。「注意」が出たら
  利用者に伝える（止めない。直し方は出力の `fix`）

## 導入を確かめる（この機械で初めて使うとき・足りないと言われたとき）

次のどれかのときに走らせる（何も書かない・数秒）: この機械で初めて使う／入口が「Node・puppeteer-core・Chrome などが足りない」「Codex にログインできていない」と言った（rc=4）／利用者が「導入して」「動かない」と言った。

```bash
python3 "${SKILL_DIR}/scripts/quick_slide_setup.py" --doctor
```

最終行の JSON の `checks[]`（`level` が `ng` のもの）と `ready` を読む。`pages` が真なら図解と動きのページ、`images` が真なら絵のページも作れる。

1. **`ng` と導入先を利用者に伝える。診断だけの依頼なら、入れてよいか聞く。** 導入を依頼済みなら、その範囲は確認を繰り返さず進める。
   入れるのは管理者の権限が要らないものだけ（`~/.quick-slide/engines/html-slide/` の puppeteer-core と Chrome の headless shell・`pip --user` の Python のパッケージ）。ダウンロードが数百 MB あることも言う
2. 依頼か承知があれば流す（`--yes` を付けないと計画を出して止まる）

   ```bash
   python3 "${SKILL_DIR}/scripts/quick_slide_setup.py" --setup --yes
   ```

3. **Quick Slide が入れないもの**（出力の `manual`）は、コマンドを会話に書いて利用者にしてもらう: Node（nodejs.org・mac は `brew install node`・Windows は `winget install -e --id OpenJS.NodeJS.LTS`）・`codex` CLI（`npm install -g @openai/codex`）・ログイン（`codex login`。ChatGPT で）。**ログインを代わりにしない**
4. もう一度 `--doctor` を流し、使いたいものの `ready` が真になったら作り始める

- macOS で puppeteer-core・Chrome の取得が途中で止まった・止めたときは、[`docs/INSTALL.md`](../../../docs/INSTALL.md) の「導入が途中で止まった・止めたとき」を、確認も含めて利用者のターミナルで流してもらう

## open-slide の画面

画面は open-slide 由来の 1 つだけ。今までの形の資料（`deck.json` のフォルダ）は画面に出ないので、直すときは言葉で頼んで組み直す。画面を開くときは次を流す。作業場所が無ければ作り（Quick Slide の置き場の `open-slide/workspace/`。初回だけ 20〜30 秒ほど（回線しだいでは数分）。通信する）、サーバが起きていなければ起こして、ブラウザで開く。サーバは命令が終わっても動き続ける（常駐の登録はしない）。開けない場では URL が出るので、利用者に伝える。

```bash
python3 "${SKILL_DIR}/scripts/slide.py" open-slide               # --port N（既定 4970。使われていれば別の番号）・--no-open
python3 "${SKILL_DIR}/scripts/slide.py" open-slide --stop        # この命令が起こしたサーバを止める
```

- **Windows では `--stop` で止められない**（分かっている制限）。止めるときは、利用者にタスク マネージャーの「詳細」でコマンドライン列を出してもらい、`open-slide\workspace` を含む `node.exe` を終了してもらう。こちらで名前を指定してプロセスを止めない
- 画面を開かずに入れておくだけなら `python3 "${SKILL_DIR}/scripts/quick_slide_setup.py" --setup --open-slide`
- Node は 20.19 以降の 20 系か 22.12 以降が要る（無い・古いときは rc=4 で直し方が出る）
- 新しく作る作業場所は、画面が日本語で、見本のデッキは入っていない（すでにある作業場所は変えない）
- 「作業場所が不完全です」と出たら、中のデッキを消さないように中身を確かめてから、利用者と決める。こちらで消さない
- 絵のページを足すのは image-slide の「open-slide のデッキに出す」。`--workspace` を省くと、この作業場所に足す

## Codex から使うとき

Codex は会話の中のコマンドを砂場（サンドボックス）で走らせる。作業場の外に書けず、PATH も利用者のターミナルと違うので、**入っている `codex`・`claude`・Node・Python が見えないことがある**。

- 診断の JSON の `inside_codex` が真なら、Node・`codex` が `ng` でも、**入れる案内をすぐに書かない。** まず利用者に、自分のターミナルで `--doctor` を走らせてもらう（コマンドは出力の `fix` にある）。そこでも足りなければ入れてもらう
- Chrome を起こせない・画面を開けないときも、コマンドを会話に書いて利用者のターミナルで流してもらう。置き場を作業場の中に作り直す、などの回り道をしない

## 更新する（「Quick Slide を更新して」と言われたとき）

1. まず確かめる（何も変えない・数秒。GitHub の最新のリリースを見る）

   ```bash
   python3 "${SKILL_DIR}/scripts/quick_slide_update.py"
   ```

   最終行の JSON の `status` で分ける:

   | `status` | 会話ですること |
   |---|---|
   | `up_to_date` | `message` をそのまま伝えて終わる |
   | `update_available` | 現在のバージョン（`current_version`）・新しいバージョン（`latest_version`）・変更点（`notes` を短くまとめる。**「互換性に注意」の行は省かない**）・リリースの頁（`release_url`）を伝え、**更新してよいか聞く** |
   | `manual` | `message` をそのまま伝える（フォルダから読んでいるときは、こちらから git を動かさない） |
   | `error` | `message` をそのまま伝える（GitHub に届かない・リリースがまだ無い） |

2. 承知されたら `--yes` で更新する（聞かずに流さない）。`status: updated` なら `message` をそのまま伝える（Claude Code は `/reload-plugins` か新しい会話、Codex は起動し直し）。`manual`・`error` のときは、`message` にあるコマンドを会話に書き、利用者のターミナルで流してもらう

**Codex から更新するとき**: 更新は `~/.codex` に書くので、砂場の中では通らない。`--yes` は砂場の外で走らせる承認を求めて流す。断られたら、`commands` を会話に書く。

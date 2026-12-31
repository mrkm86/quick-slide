# 導入・検証ガイド

通常の導入は [README](../README.md) の会話への依頼で進めます。
このページは手動で操作するときと、実機の検証に使います。
プラグイン未導入から会話で進める場合は [初回導入プロンプト](FIRST-INSTALL.md) を使ってください。

## 手動で準備する

`<プラグイン>` は、インストールされた Quick Slide の根です。
更新後も展開元の古いコピーを実行し続けないよう、使っているスキルの場所を確認してください。

```text
python3 "<プラグイン>/skills/quick-slide/scripts/quick_slide_setup.py" --doctor
python3 "<プラグイン>/skills/quick-slide/scripts/quick_slide_setup.py" --setup --yes
python3 "<プラグイン>/skills/quick-slide/scripts/quick_slide_setup.py" --doctor
```

Windows は `python3` を `py -3` に替えます。空白のあるパスは引用符で囲みます。
ログインは別に `codex login`、Claude Code では `/login` を行います。
`--setup` の結果の `manual` に残ったものは、表示された案内に従って準備してください（`--doctor` では、`checks` のうち `level` が `ng` のものの `fix` に出ます）。
セットアップはプラグイン登録やアカウントへのログインを代行しません。
画面（「画面を開いて」）は、この機体の中で開きます。

### 導入が途中で止まった・止めたとき（macOS）

puppeteer-core か Chrome の取得が途中で止まった（止めた）ときのやり直し方です。
環境変数や設定で、置き場の外の puppeteer-core や Chrome を指している場合は対象外です。
中身が壊れていても `--doctor` が OK と出ることがあります。OK と出ても、下の手順でやり直してください。

1. 導入の実行が終わるのを待ってから次を実行し、何も出なくなるまで繰り返します。実行が終わった後も、取得の処理が残ることがあります。
   出る番号は待つためだけに使い、そのプロセスは止めないでください（ほかの Quick Slide の作業中も番号が出ます）。

   ```text
   pgrep -f 'quick_slide_setup[.]py|npm install puppeteer-core|engines/html-slide'
   ```

2. `--doctor` を実行し、1 行目の「道具の置き場」を確かめます。次の `<置き場>` はそのパスに読み替えます。
3. 取得したフォルダを、新しく作る控えのフォルダへ移します（削除はしません）。次の 3 行を、同じターミナルで 1 行ずつ実行してください。

   ```text
   old=$(mktemp -d "<置き場>/engines/html-slide/old-XXXXXX") && echo "$old"
   mv "<置き場>/engines/html-slide/node" "${old:?}/"
   mv "<置き場>/engines/html-slide/chrome" "${old:?}/"
   ```

   1 行目がエラーになったら、先へ進まず `<置き場>` を確かめます。
   2・3 行目のエラーのうち、そのまま進んでよいのは `No such file or directory` だけです。ほかのエラーが出たら、手順 4 へ進まず原因を確かめてください。
   `No such file or directory` が両方に出たら、`<置き場>` が `--doctor` の表示と同じかを確かめてから進みます。
4. 最初と同じ Python・同じコマンドで、`--setup --yes` をもう一度実行します（取得し直すので、通信が必要です）。

### 管理された Python でパッケージを入れられない場合

Homebrew 等の Python で `externally-managed-environment` が出る場合は、
環境の管理を解除する代わりに、プラグインの外の利用者が管理するフォルダに仮想環境を作れます。
以下の `<導入用フォルダ>` はプラグイン更新で消えない場所にします。

```text
python3 -m venv "<導入用フォルダ>/venv"
"<導入用フォルダ>/venv/bin/python" -m pip install python-pptx lxml Pillow PyYAML
"<導入用フォルダ>/venv/bin/python" "<プラグイン>/skills/quick-slide/scripts/quick_slide_setup.py" --setup --yes
```

診断・書き出し・画面はすべて、この仮想環境の Python で実行してください。
仮想環境の場所と実行する Python を導入結果に残し、次の会話でも同じものを使います。
Windows の仮想環境の Python は `<導入用フォルダ>/venv/Scripts/python.exe` です。
`--setup` 自体が仮想環境を自動で作るわけではありません。

## 手元のフォルダから入れる

配布元のリポジトリを使わず、手元のフォルダ（リポジトリの写しや、ZIP を展開したもの）から入れることもできます。
フォルダには隠しフォルダ `.codex-plugin`・`.claude-plugin` と `skills`・`src` が必要です。ZIP は隠しフォルダごと展開してください。

```text
codex plugin marketplace add "<フォルダ>"
codex plugin add quick-slide@quick-slide

claude plugin marketplace add "<フォルダ>"
claude plugin install quick-slide@quick-slide
```

この形で入れたものは、配布元から新しい版を自動で取ってきません。更新のしかたは下の「ローカルフォルダ・ZIP から更新する」です。

## デスクトップアプリで確認する

macOS・Windows のそれぞれで、Codex・Claude Code を個別に確認します。
Cowork はホスト側の CLI・ブラウザに到達できるかも別途確認します。

- プラグイン一覧に Quick Slide があり、新しい会話で `quick-slide` と `quick-slide-setup` が認識される。
- セットアップを依頼して診断が動き、`ready` の `pages`・`images` が真になる。
- 同梱の見本を写して書き出し、`out/deck.html` が表示される。
- 「画面を開いて」と頼み、会話で返った URL を内蔵ブラウザで開き、画面が実際に表示される。URL を出せただけでは合格にしない。
- 内蔵ブラウザが使えない場合は外部ブラウザで開ける。結果は内蔵／外部を区別して記録する。
- 会話から短い資料を作り、完成したページが表示される。画像の CLI にサブスクのログインを使う。
- 会話で1ページを直し、指定したページに反映される。
- PDF・PPTX を開ける。動きのページは HTML で順に出る。
- アプリを再起動してもプラグインと作成した資料が残る。

記録には OS・アプリと CLI の版・導入元・確認した形式・ブラウザの経路・結果を残します。
実機のログインや内蔵ブラウザは、自動テストの偽物の CLI では検証できません。

## 更新する

会話で次のように依頼します。

> Quick Slide を更新して。登録済みの配布元から更新し、資料と設定は残して。
> 更新前後の版と診断結果を確認して、再起動など必要な操作を教えて。

Codex・Claude は更新スキルから `skills/quick-slide/scripts/quick_slide_update.py` を実行し、
最新の版と変更点を確認して更新します。以下は手動で操作するときの補足です。
両方入っている機械では、どちらを更新するか指定できます。Windows でもプラグイン管理のコマンドは同じです。

### 2.0.1 までの画面を自動で起こしていた場合（更新の前にやる）

3.0.0 で前の画面（`slide.py screen`）は無くなりました。ログインや起動のたびに自動で起こすように自分で登録していた人は、
**更新の前に**、動いている画面を止めて、登録を外してください。外し忘れると、無くなった命令を起こし続けます。
資料と設定はデータの置き場（既定 `~/.quick-slide/`）にそのまま残ります。
自動で起こしていなければ、ここは飛ばせます。

自動起動の道具は OS ごとに違います。macOS の手順で確かめたのは、使い捨てのラベルの登録で画面を起こし、
登録を外して plist を別のフォルダに移すところまでです。**実際の `LaunchAgents` に置いた登録と、ログインし直したあとに
起きてこないことは、確かめていません。**
**Linux と Windows の手順は、実際の機械では未確認です。**

#### 1. 動いている画面を確かめて止める

ターミナルで起こしたものは、そのターミナルで `Ctrl+C` を押して止めます。
自動で起こしたものは、止めるだけだとすぐ起こし直されることがあるので、次の「2」の手順で止めます。
動いているかは、macOS・Linux では次で分かります（何も出なければ動いていません。`quick_slide` は、`python -m quick_slide.server` で起きる 1.x の画面に当てます）。

```text
ps -axo pid=,command= | grep -E "[s]lide\.py screen|[q]uick_slide\.server"
```

Windows（PowerShell）:

```text
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'slide\.py.+screen|quick_slide' } | Select-Object ProcessId, CommandLine
```

#### 2. 自動起動の登録を探して外す

登録の中身に自分で作った起動用のスクリプトを指定した場合は、命令の名前が出てきません。そのときは、スクリプトの中身も確かめてください。
**どれが前の画面の登録か分からないときは、外さずに中身を確かめてください。**

macOS（launchd）。自分の `LaunchAgents` フォルダから探し、ラベルを確かめます。

```text
for f in ~/Library/LaunchAgents/*.plist; do plutil -p "$f" | grep -q -e slide.py -e quick_slide && echo "$f"; done
plutil -extract Label raw "<見つかった plist>"
launchctl print gui/$(id -u)/<ラベル>
```

`print` に出る `path` が、見つけた plist と同じことを確かめてから、登録を外します（起こし直す指定があっても、これで止まります）。
plist を残すと次のログインで戻るので、`LaunchAgents` の外へ移します。

```text
launchctl bootout gui/$(id -u)/<ラベル>
mv "<見つかった plist>" "<LaunchAgents の外の、控えを置くフォルダ>/"
```

Linux（systemd のユーザーサービス。実機では未確認）:

```text
grep -l -e slide.py -e quick_slide ~/.config/systemd/user/*.service
systemctl --user disable --now <サービス名>
mv ~/.config/systemd/user/<サービス名> "<控えを置くフォルダ>/"
systemctl --user daemon-reload
```

Windows（タスク スケジューラ。実機では未確認）。PowerShell で次を実行するか、「タスク スケジューラ」の画面で、
操作（実行するプログラムと引数）を見て探します。

```text
Get-ScheduledTask | Where-Object { ($_.Actions | ForEach-Object { "$($_.Execute) $($_.Arguments)" }) -match 'slide\.py|quick_slide' } | Select-Object TaskPath, TaskName
Stop-ScheduledTask -TaskPath "<TaskPath>" -TaskName "<TaskName>"
Unregister-ScheduledTask -TaskPath "<TaskPath>" -TaskName "<TaskName>"
```

#### 3. 外し終わったかを確かめる

「1」の一覧に前の画面が出ないことに加えて、次を確かめます。

- macOS: `launchctl print gui/$(id -u)/<ラベル>` が `Could not find service` になり、plist が `LaunchAgents` に残っていない
- Linux: `systemctl --user list-unit-files` と `systemctl --user list-units --all` にサービスが出ない（実機では未確認）
- Windows: `Get-ScheduledTask -TaskName "<TaskName>"` が見つからないと言う（実機では未確認）

一度ログアウトして入り直し、画面が起きてこないことを見ると確実です。そのあとで更新してください。

### 登録先と現在の版を確認する

Codex:

```text
codex plugin marketplace list
codex plugin list --json
```

Claude:

```text
claude plugin marketplace list
claude plugin list --json
```

以下の `quick-slide` はマーケットプレイス名の既定値です。違う名前で登録されていたら実際の名前を使います。
対象のインストール先、版、有効状態と、配布元の種類を確認します。
CLI の対応コマンドは版によるため、未対応なら `--help` で確認し、アプリのプラグイン画面で更新します。

### Git の配布元から更新する

Codex:

```text
codex plugin marketplace upgrade quick-slide
codex plugin add quick-slide@quick-slide --json
codex plugin list --json
```

`upgrade` は Git の配布元を更新します。続いて `add` でインストールを反映し、結果の版とインストール先を確認します。
既存インストールの更新に対応しない版なら、アプリのプラグイン画面で更新します。
既存の有効状態を記録し、意図せず変わっていれば元に戻します。アンインストールを更新の既定手順にしません。

Claude:

```text
claude plugin marketplace update quick-slide
claude plugin update quick-slide@quick-slide
claude plugin list --json
```

複数の scope に入っている場合は `--scope` で対象を指定します。
管理者が管理するインストールは、管理者の更新手順に従います。

非公開リポジトリの更新には、利用者がその配布元を読めるアクセス権と Git の認証が必要です。
アクセス拒否のときは権限・認証を直してから再実行します。更新のために配布元を公開へ切り替える必要はありません。

### ローカルフォルダ・ZIP から更新する

ローカル登録は、新しい ZIP を自動で取得しません。登録済みの元フォルダを新しい配布物に更新してから、
ホスト別にインストール済みコピーへの反映を確認します。Codex のローカル登録では `marketplace upgrade` は
Git 登録ではないためエラーになります。これを省き `codex plugin add quick-slide@quick-slide --json` を実行します。
Claude は `claude plugin marketplace update quick-slide` と `claude plugin update quick-slide@quick-slide` を使います。
ZIP は別フォルダで展開して隠しフォルダを含む構成を確認します。古いファイルが残る単純な上書きは避け、
元フォルダを退避して新しいものを同じ場所へ置きます。利用者が編集したファイルは退避してから扱います。
元フォルダが Git の作業コピーなら、変更のないことと登録されたブランチを確認して `git pull --ff-only` を使います。
固定 ref を勝手に最新ブランチへ変更しません。ローカル登録では `upgrade` だけで元フォルダは更新されません。

### 新しいコードで動作を確認する

インストール結果から新しい `<プラグイン>` を確認し、同じ Python で実行します。

```text
python3 "<プラグイン>/skills/quick-slide/scripts/quick_slide_setup.py" --doctor
```

Windows は `py -3` を使います。デスクトップアプリを再起動し、新しい会話でスキルの認識を確認してください。
更新結果は「プラグイン更新済み」「アプリで確認済み」を区別して報告します。資料の作り直しは要りません。

### 1.2 までの画面から上げるとき

ホーム・台本係・デザインテンプレート・PowerPoint の取り込みのある画面は無くなりました。
**前の画面で作った資料と設定は消しません。** データの置き場（既定 `~/.quick-slide/`）にそのまま残ります。
動いたままの前の画面は、更新しても自動では止まりません。使い終えたら、起こしたターミナルで止めるか、機械を起動し直してください。
前の画面をまだ使うときは、`v1.2.0` のタグを手元のフォルダに取り出して使えます。

### 配布する側の準備

配布の手順は [リリースの手順](RELEASING.md) です。版は `tools/release.py prepare` で 3 か所を同じ新しい版へ上げます。
同じ版のまま中身だけ変更すると、利用者が反映を判断しにくくなります。
登録名と配布元を維持して、変更点と必要な追加依存ソフト・再起動の案内を添えます。
配布前には使い捨ての設定で旧版の導入から新版への更新を確認します。

参考: [Codex の公式プラグイン管理](https://developers.openai.com/plugins/build/plugins)、
[Claude の公式マーケットプレイス管理](https://code.claude.com/docs/en/plugin-marketplaces)。

## 開発側の確認

```text
claude plugin validate .
bash tests/run.sh
QUICK_SLIDE_FRESH_E2E=1 bash tests/run.sh
```

最後の試験は使い捨ての環境にコピーして導入から書き出しまで確認します。
描画用ブラウザをダウンロードしますが、本物の文・画像生成の CLI は呼びません。
プラグインの実インストールとデスクトップアプリの確認は、上の実機項目で別に行います。

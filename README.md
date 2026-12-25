# Quick Slide

**話しながらスライドを作り、言葉で直す。**

Codex・Claude に「この内容をスライドにして」と頼むと、中身に合わせて見せ方を選び、1 冊の資料を作ります。
「3 ページ目の見出しを短く」「全体をピッチ向けに」のような言葉で、そこだけを直せます。macOS・Windows 向けのローカルプラグインです。

| 描き方 | 向く場面 | 見本 |
|---|---|---|
| 図解（html-slide） | 正確に説明する・数字を見せる・何度も直す・PDF で渡す | [`decks/meeting`](samples/decks/meeting/deck.json) |
| 1 枚の絵（image-slide） | 表紙・章の扉・印象で伝えるピッチ。文字も絵の中に描く | [`decks/picture`](samples/decks/picture/deck.json) |
| 動き（motion-slide） | 話す順に見せる。自動再生・話す台本・動画もある | [`decks/steps`](samples/decks/steps/deck.json) |
| **混ぜた 1 冊** | 表紙は絵・中は図解・1 ページだけ順に出す | [`decks/mixed`](samples/decks/mixed/deck.json) |

![混ぜた 1 冊の表紙（1 枚の絵のページ）](samples/decks/mixed/assets/gen/cover-page.webp)

- **色はブランドの 1 色から決まる。** 読める濃さ・上に載る字の色まで作るので、色を替えても作り直しは要りません
- **調子は後から替えられる。** 報告（`quiet`）・ピッチ（`pitch`）・読み物（`paper`）。中身はそのままです
- **描いた画面を測って確かめる。** はみ出し・重なり・読めない字・図と字のぶつかりを、場所と直し方つきで返します
- **渡す形**: PDF・ページの画像・1 枚で開ける HTML・PPTX（ページの画像を貼った形）・動画（mp4）

## はじめる

### 1. プラグインを追加する

配布元は GitHub のリポジトリ `mrkm86/quick-slide` です。
会話にまとめて依頼したい方は、[初回導入プロンプト](docs/FIRST-INSTALL.md) を Codex または Claude Code に貼ってください。
プラグイン未導入でも使える依頼文です。

**ChatGPT デスクトップ（Codex）**

Codex の会話に次の文を貼ります。

> GitHub の mrkm86/quick-slide を Quick Slide のプラグインとして登録・インストールしてください。
> 既存のプラグイン設定を保持し、終わったら次にする操作を教えてください。

登録するコマンドは以下です（ターミナルで実行する場合も同じ）。

```text
codex plugin marketplace add mrkm86/quick-slide
codex plugin add quick-slide@quick-slide
```

`plugin add` がない版では、マーケットプレイス登録後に ChatGPT を再起動し、
Plugins Directory のソース「Quick Slide」から追加してください。追加後は新しい会話で使います。
[公式のプラグイン導入手順](https://developers.openai.com/plugins/build/plugins)

**Claude デスクトップ・Claude Code**

Claude Code の会話で次を実行します。

```text
/plugin marketplace add mrkm86/quick-slide
/plugin install quick-slide@quick-slide
```

Claude デスクトップでは、Customize → Plugins → Add → Add marketplace →
Add from a repository に `https://github.com/mrkm86/quick-slide` を入れ、Quick Slide を追加することもできます。
[公式のプラグイン導入手順](https://support.claude.com/en/articles/13837440-use-plugins-in-claude)

手元のフォルダから試す方法は [導入・検証ガイド](docs/INSTALL.md#手元のフォルダから入れる) にあります。

Quick Slide は手元のファイルとコマンドを使います。Claude ではローカル実行のできる
Claude Code で使ってください。Cowork での利用は、実行環境からホスト側の CLI と
ローカルサーバに届くかを確認する必要があります。通常のチャットへの追加だけでは動作を保証しません。

### 2. 準備を依頼する

インストール後、新しい会話で次のように頼みます。

> Quick Slide を使えるようにセットアップして。必要なものを確認し、
> 管理者権限なしで入れられるものを入れてください。ログインが必要なら案内して。
> 最後にサーバを起動して、見本を開いてください。

セットアップスキルが診断し、入れられる依存ソフトを導入します。
初回はブラウザなど数百 MB のダウンロードがあり、数分かかります。
**アカウントへのログインと、アプリの再起動は利用者が行います。**

| 必要なもの | 準備のしかた |
|---|---|
| Python 3.12 以上 | 未導入なら python.org から導入。Windows は `py -3` で実行 |
| Node.js 18 以上 | 未導入なら nodejs.org から導入 |
| Codex CLI と ChatGPT のログイン | `npm install -g @openai/codex`、続いて `codex login` |
| 台本を書く CLI | Codex または Claude Code のどちらかにログイン。自動設定では、会話元の CLI がなければもう一方を使う |
| Python のパッケージ・描画用ブラウザ | セットアップスキルが導入。モーション用の Playwright も診断 |
| 前の画面の PPTX の字体 | Windows は OS の游ゴシック。macOS は PowerPoint 付属の游ゴシック、または字体設定 |

次の 2 つは任意です。無くても資料は作れます。

| あると良いもの | 何のため |
|---|---|
| Noto Sans JP の TTF（`~/.quick-slide/fonts/noto-sans-jp/`）と、Python の `fonttools`・`brotli` | `deck.html` に字体を埋め込み、どの機械でも同じ見た目にする。無ければ、開いた機械の字体で出る |
| `ffmpeg` | 動きのある資料を動画（mp4）にする |

絵を描くのは **ChatGPT のサブスクにログインした Codex CLI** です。
Claude から使う場合も、絵には Codex のログインが必要です。API キーは不要です。

Codex のサンドボックスからサーバを起動できない場合は、提示されるコマンドを
利用者のターミナルで一度実行します。プラグインのインストールだけで依存ソフトやログインが揃うわけではありません。

### 3. 作る・直す・書き出す

> この会話を、提案用のスライドにして。表紙は絵で、中は図解で。

> 3ページ目の見出しを短くして。

> 全体をピッチ向けにして。やっぱり元に戻して。

聞かれるのは「誰に何を伝える資料か」「素材はどこか」の 2 つまでです。出来た資料は作業フォルダの中に置かれ、
`out/deck.html` をブラウザで開けば、サーバを起こさずに見られます（←→ で送る。`?check` を付けると検査の結果を重ねる）。

**画面で見ながら直す**: 「画面を開いて」と頼むと、作業フォルダを映す画面が localhost で開きます。左にページの番号、真ん中にページと検査の結果、
右に「どうするか（言葉で）」の欄があり、「2 番の案にして」のように番号でも選べます。会話で直した結果も、画面に自動で出ます。

**前からある画面**（ホーム・台本係・デザインテンプレート・文字を直せる PPTX・PPTX の取り込み）も、そのまま使えます。
「Quick Slide の画面で作って」「この PPTX を取り込んで」と頼んでください。手順は [前の画面の手引き](skills/quick-slide/references/app.md)。

### 台本を1ページずつ詰める（レビューモード）

前の画面で作る台本（JSON）の話です。台本のページに `_memo`（狙い・数字の出どころ）、`_ok`（OK なら畳む）、`_wish`（いまのエンジンでは出せない見せ方の希望）を書くと、
全ページを並べて見る画面（`review.html`）にメモ・希望・検査結果が出ます。`_wish` は全ページ分を一覧（Markdown）に書き出せます。
スライドの見た目は書き出す PDF と同じです。使い方は [html-slide の説明書](legacy/html-slide/SKILL.md)。
希望を書くのは記録のためで、書いただけでエンジンが変わるわけではありません。

## 更新する

新しいバージョンが公開されると、ホームの画面の頭にお知らせが出る（変更点は GitHub のリリースの頁、更新のしかたは 設定 › 更新）。
変更の記録は [`CHANGELOG.md`](CHANGELOG.md)。

更新は、次のどれかでする。

1. **会話で頼む**（おすすめ）: Claude Code か Codex に「**Quick Slide を更新して**」と伝える。スキルが新しいバージョンと変更点を見せ、
   よいか聞いてから、使っているアプリのコマンドで更新する（`skills/quick-slide/scripts/quick_slide_update.py`）
2. **コマンドを会話に貼る**: 下のコマンドを、Claude Code か Codex の会話にそのまま貼り付ける
3. **ターミナルで実行する**: 下のコマンドを自分で実行する

```text
# Claude Code（そのあと /reload-plugins か、新しい会話）
claude plugin marketplace update quick-slide
claude plugin update quick-slide@quick-slide

# Codex（そのあと Codex を起動し直す）
codex plugin marketplace upgrade quick-slide
codex plugin add quick-slide@quick-slide
```

動いている Quick Slide のサーバは止めなくてよい。次に使ったとき、新しいバージョンの入口が古いバージョンのサーバを起こし直す
（処理中の作業があれば終わってから）。Codex から使うときは、ターミナルで `--start-server` をもう一度流す。

新しいバージョンがあるかは、サーバが GitHub（`api.github.com`）の最新のリリースを 6 時間に 1 回まで問い合わせて確かめる。送るのは
問い合わせと、いま使っているバージョンの番号だけ。止めるには 設定 › 更新 の切り替えか、環境変数 `QUICK_SLIDE_NO_UPDATE_CHECK=1`。


手元のフォルダから入れた場合の更新は [更新手順](docs/INSTALL.md#更新する) を参照してください。

## Windows にも入れる

Windows 機でも同じ配布元からプラグインを追加し、その機械の会話で上のセットアップを依頼します。
macOS 側のログインや依存ソフトは移りません。Python の呼び方は `python3` ではなく **`py -3`** です。
OneDrive の同期先や長すぎるパスを避けると導入が安定します。診断もこれらを確認します。

実機での確認項目と、手動セットアップは [導入・検証ガイド](docs/INSTALL.md) を参照してください。
Windows での既存の開発テストと、デスクトップアプリからのプラグイン導入・内蔵ブラウザの通し確認は別に扱います。

## 詳しい使い方・開発

- [会話から使うスキル](skills/quick-slide/SKILL.md)・[言葉で直すときの読み替え](core/references/edits.md)
- [同梱の見本と再生成](samples/README.md)
- [導入・検証ガイド](docs/INSTALL.md)
- [作業ルールとテスト](AGENTS.md)
- [保守の手引き（見せ方の希望のまとめ方）](CONTRIBUTING.md)
- 見せ方の要望は [Issue](https://github.com/mrkm86/quick-slide/issues/new/choose) へ（ひな形あり）。採用は保守者が判断します

データや描画用の道具はプラグインの外に保存します。置き場は `places.py` が決め、
`QUICK_SLIDE_HOME` で変更できます。プラグインの更新とスライドの保存は独立しています。

## 同梱している第三者のソフトウェア

- [**yomiyasu**](https://github.com/nanaism/yomiyasu)（日本語の文章のリンター・MIT）— 台本係が書いた台本の検査に使う。写しとライセンス文（`LICENSE`・`UNICODE-LICENSE.txt`）、版と更新の手順は
  [`src/quick_slide/vendor/yomiyasu/`](src/quick_slide/vendor/yomiyasu/README.md)

- デザイン素材・アイコン — 出典、加工の表記とライセンスは [素材の説明](skills/dads/README.md#出典加工の表記とライセンス) を参照してください。

## 利用条件

Quick Slide はソースを公開するソフトウェアですが、OSSではありません。
**個人の非商用利用を許可します。商用・業務利用、本体の改変・派生物作成・再配布・販売は、
権利者の事前の書面による許可が必要です。** 通常のインストール・更新・バックアップのための複製は許可します。

業務利用は、社内での利用や個人の端末での利用も含みます。個別に許可された方は、その許可の範囲で利用できます。
設定画面での設定変更、自分の原稿・画像・ロゴの入力、生成したスライドの編集は本体改変に含めません。
業務利用の許可だけでは、本体の改変・再配布・販売は許可されません。
詳細は [利用許諾条件](LICENSE) を参照してください。許可の申請は配布元リポジトリの管理者へお願いします。
同梱する第三者の著作物は、それぞれのライセンスに従います。

### 生成した資料・画像について

**生成した資料を公開・配布・提出する前に、素材や生成画像の権利・利用条件、内容の正確性を
利用者自身で確認し、必要な許可を取得してください。** Quick Slide は成果物の適法性、正確性、
第三者の権利を侵害しないことを保証しません。

画像生成には Codex を利用します。生成画像には、生成元を示す来歴情報（C2PA）や、
目には見えない電子透かし（SynthID）が含まれる場合があります。
これらは異なる仕組みです。[OpenAI の公式説明](https://developers.openai.com/api/docs/guides/content-provenance)

Quick Slide は、各画像への付与状況や、編集・PPTX・PDF 等への書き出し後の保持・検出を保証しません。
提出先・公開先の AI 生成物に関するルールや表示の要否も、利用者自身で確認してください。

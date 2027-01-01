# Windows の試験の CI が続けて落ちた原因の調べ（Issue 212）

調べただけの記録。コード・試験・workflow は直していない。

- 対象: 最後に成功した run 52687126667（12-30 05:29 UTC）と、その後の失敗 23 回
- 材料: その 24 回と、対照の 4 回の Actions のログ。各 run の checkout のログにある `Merge <head> into <base>` の 2 つから中身を特定した
- 時刻はすべて UTC。「いまの main」は `9841f09`（3.0.2）
- 実機の Windows は無い。CI を手で流してもいない

## 結論

1. **落ちた試験は 4 件だけ**。23 回で失敗は延べ 33 件。`tests/run.sh` の段（画面・導入・更新）は 23 回とも失敗 0
2. **A・B の分類は「試験の書き方」（ログとコードで確定）。C・D は未確定**で、有力な候補は「試験の記録の欠け」。CI の環境と言える根拠は見つからなかった。製品の不具合は、A・B では根拠が無く、C・D では否定しきれていない
3. 「回ごとに違う」ように見えたのは、**A・B が入れ替わり**、そこに**同じ中身でも結果が割れる C・D が重なった**ため。23 回のどの回も A か B のどちらかは落ちている。新しい試験が PR ごとに 1 件ずつ落ちていたのではない
   - 件数では、A 12・B 14 の 26 件と、揺れの C 5・D 2 の 7 件。対象の回では、A は直す前の 12 回、B は含まれる 14 回すべてで失敗した
4. **A は直っている。B・C・D は いまの main に残っている**

## 失敗の一覧

| | 試験（段） | 分類 | 落ちた回数 / 試験を含む回数 | 最初に落ちた run | いまの main |
|---|---|---|---|---|---|
| A | 書けない作業場所（形・ID・外を指す・シンボリックリンク）は、描く前に断る（image-slide・`t_refuses_before_drawing`） | 試験の書き方（確定） | 12 / 23（直す前の 12 回は全部） | 52710829509 | 直った（`948fef0`） |
| B | 通信と時間切れは型で分け…（芯・`test_oserrors.t_network_and_timeout`） | 試験の書き方（確定） | 14 / 14 | 52841059962 | 残っている |
| C | 描き手を呼ぶ回数の上限を描く前に言う…（image-slide・`t_calls_are_announced_and_capped`） | 未確定（候補: 試験の記録の欠け） | 5 / 14 | 52895412729 | 残っている |
| D | 描いている間にデッキが対応できない形に変わったら…（image-slide・`t_deck_changes_while_drawing`） | 未確定（候補: 試験の記録の欠け） | 2 / 23 | 52994728241 | 残っている |

### A: 解析の控えが、OS ごとに違う件数に左右されていた

- 根拠（例: run 52710829509・image-slide の段・08:30:13）: `AssertionError: この内容の解析結果が fixtures に無い`
- この試験はリンクの 2 例を `os.name != "nt"` のときだけ足していた。最後に書くデッキの中身には実行 ID が入り、ID は断った例の数で進む。Windows では例が 2 つ少ないので中身が変わり、保存してある解析結果（中身のハッシュで引く）に当たらない
- 直し: `948fef0` がリンクの例を別の試験に分け、最後の実行の前に ID を振り直した。これを含む 52895412729 以降の 11 回は全部通っている
- いつから: 試験が `e99252f` で入った回から（最初の回で落ちた）

### B: 期待する文のパスが `/` 固定

- 根拠（例: run 52841059962・芯の段・21:23:30）: `AssertionError: BrokenPipeError(32, 'Broken pipe'): 何をした（操作に失敗した: \somewhere\file）。…`
- 試験の期待は `/somewhere/file`。製品（`core/slidecore/oserrors.py` の `_place`）は `Path` を通すので、Windows では `\` になる。Windows の利用者に出る文としては正しい
- 表の中でパスが出るのはこの行（`BrokenPipeError`）だけなので、この 1 行だけが落ちる
- いつから: 試験が `097ecef` で入った回から。以後 14 回すべて

### C・D: 未確定（有力な候補: 偽の描き手の記録の欠け）

偽の描き手（`test_open_slide.py` の `PAINTER`）は、ページごとに別のプロセスで並列に起き、同じファイルを `"a"` で開いて 1 行足してから、絵を保存するか `描けない` と言って終わる。C・D はこの記録を照合して落ちる。記録の中身と呼び出しを 1 件ずつ対応させる手段が無いので、原因は決められない。

ログで見えること:

- D（2 回）: run 53057110625・image-slide の段・23:46:48 の `AssertionError: 描いていない` は、同じ出力に `✓ 1.` `✓ 2.` `✓ 3.` の 3 枚があるのに、記録が `[1, 2, 3]` でない。52994728241（15:58:43）も同じ形。失敗の文に記録の中身は出ないので、行が足りないのか多いのかは分からない
- C のうち 3 回: 52959933426（11:58:30）・52994728241（15:58:53）・53039869442（21:22:29）。3 枚とも `（gen: 描けない）` が出ている（偽の描き手の stderr の最後の行。`core/slidecore/painter.py` の `command`。記録の行より後に出る）のに、記録に現れるページが 3 つに足りない。数えるのはページの種類なので、余分な呼び出しでは、この形にはならない
- C の残り 2 回: 52895412729（03:43:33）・53051520775（22:58:17）の `AssertionError: 2: [1, 1, 1, 2, 2, 3, 3, 3]`。9 回のはずの記録が 8 件。失敗の文に描き手の出力が無い

残る別の可能性:

- **製品が描き手を余分に呼んだ**。C で呼び出しが上限を超えるなら、製品の不具合になる。製品の再試行は `core/slidecore/codex_run.py` の `Runner` で、1 枚の呼び出しは「1 + `--retries`」回まで。描き直すときは `N.: <種類>（M回目）。描き直す` の行が出る。D と C の 3 回は `--retries 0`（または負の値）で、描き直さない作り。失敗の出力にこの行は無い。C の 2 回の 8 件は、上限の 9 を超えていない。コードとログからは余分な呼び出しの形は見えないが、呼び出しそのものを数えた記録は無い
- 描き手が記録の行より前で失敗した（起動できない・ファイルを開けないなど）。C の 2 回では、描き直しに数えられて記録だけが 1 件減る形がありうる

記録が欠けるなら、プロセスをまたぐ追記が Windows で不可分でないため、と考えられるが、確かめていない。

揺れであること:

- 合流後の中身を比べると `skills/image-slide/` は同一で、`core/` の差が `core/tests/test_motion_steps_css.py` だけの回どうしで、結果が割れている。C は 53049350521（通）と 53051520775（失敗）、D は 53041732404（通）と 53057110625（失敗）
- C は `097ecef`、D は `e99252f` で入った。どちらも入った直後の回は通っている。C の失敗は 52895412729、D は 52994728241 が最初だが、上のとおり結果が割れるので、その回の変更が原因とは言えない

## いつから

- 最後の成功（52687126667）の次の 52710829509（08:21）は、A の試験を足した変更の回。**成功側にはこの試験が無い**ので、「前は通っていた試験が壊れた」境界ではない
- 4 件とも 12-30 以降に足された試験（`e99252f`・`097ecef`）
- 12-27 にも失敗が続いたあと成功しているが、そのときは 4 件の試験がまだ無いので、同じ失敗ではない（そのときに何が落ちたかは、ログを見ていないので未確認）。「最後の成功」は、その時点の試験が通ったという意味で、安定していた証拠ではない

## run ごとの結果

段の数は、`tests/run.sh` が「件数/skip/失敗した組」、ほかは「pass/skip/fail」。`—` はその回の中身に試験が無い。52882472017 までの image-slide と芯は skip を別に数えておらず、pass に skip が含まれる（A〜D には当時 skip の条件が無い）。

| run | 開始 | head → base | tests/run.sh | image-slide | 芯 | A | B | C | D |
|---|---|---|---|---|---|---|---|---|---|
| 52687126667 | 12-30 05:29 | `a6d1feb` → `e9da796` | 155/3/0 | 57/0/0 | 106/0/0 | — | — | — | — |
| 52710829509 | 12-30 08:21 | `e99252f` → `860164e` | 154/3/0 | 80/0/1 | 106/0/0 | **失敗** 08:30:13 | — | — | 通 |
| 52725097719 | 12-30 09:52 | `6d8d619` → `60e47c0` | 154/3/0 | 88/0/1 | 106/0/0 | **失敗** 10:00:58 | — | — | 通 |
| 52733712860 | 12-30 10:45 | `a37091e` → `4cad8b1` | 154/3/0 | 88/0/1 | 106/0/0 | **失敗** 10:54:31 | — | — | 通 |
| 52741705022 | 12-30 11:35 | `4e0cc11` → `5ebdb73` | 164/4/0 | 88/0/1 | 106/0/0 | **失敗** 11:45:21 | — | — | 通 |
| 52745152918 | 12-30 11:58 | `9989831` → `f61fca7` | 164/4/0 | 90/0/1 | 144/0/0 | **失敗** 12:07:20 | — | — | 通 |
| 52769568346 | 12-30 14:25 | `6a3147e` → `efac0d9` | 169/8/0 | 90/0/1 | 149/0/0 | **失敗** 14:34:19 | — | — | 通 |
| 52771550426 | 12-30 14:36 | `8cc7f74` → `efac0d9` | 204/42/0 | 90/0/1 | 144/0/0 | **失敗** 14:43:32 | — | — | 通 |
| 52779137699 | 12-30 15:18 | `9885e54` → `b590691` | 209/46/0 | 90/0/1 | 181/0/0 | **失敗** 15:27:23 | — | — | 通 |
| 52790501294 | 12-30 16:21 | `71869c9` → `3105f17` | 137/46/0 | 90/0/1 | 181/0/0 | **失敗** 16:24:53 | — | — | 通 |
| 52841059962 | 12-30 21:12 | `097ecef` → `58eccc8` | 146/50/0 | 95/0/1 | 195/0/1 | **失敗** 21:16:51 | **失敗** 21:23:30 | 通 | 通 |
| 52852724753 | 12-30 22:25 | `696218c` → `4921243` | 168/70/0 | 95/0/1 | 233/0/1 | **失敗** 22:29:09 | **失敗** 22:34:21 | 通 | 通 |
| 52882472017 | 12-31 01:56 | `a95336b` → `5fb4d88` | 168/70/0 | 95/0/1 | 293/0/1 | **失敗** 02:00:37 | **失敗** 02:07:10 | 通 | 通 |
| 52895412729 | 12-31 03:39 | `1f3d5b6` → `f8d0b56` | 168/70/0 | 91/7/1 | 157/159/1 | 通 | **失敗** 03:49:14 | **失敗** 03:43:33 | 通 |
| 52959933426 | 12-31 11:54 | `68a8799` → `7faa2b5` | 171/71/0 | 91/7/1 | 157/161/1 | 通 | **失敗** 12:04:18 | **失敗** 11:58:30 | 通 |
| 52994728241 | 12-31 15:55 | `5be3613` → `95cbc15` | 172/72/0 | 90/7/2 | 157/161/1 | 通 | **失敗** 16:03:32 | **失敗** 15:58:53 | **失敗** 15:58:43 |
| 52998092263 | 12-31 16:17 | `139dd42` → `0daeac2` | 172/72/0 | 98/7/0 | 157/161/1 | 通 | **失敗** 16:28:47 | 通 | 通 |
| 53039636878 | 12-31 21:16 | `ce39444` → `f27cda7` | 172/72/0 | 98/7/0 | 162/161/1 | 通 | **失敗** 21:27:55 | 通 | 通 |
| 53039869442 | 12-31 21:18 | `8065abe` → `f27cda7` | 178/78/0 | 97/7/1 | 158/161/1 | 通 | **失敗** 21:29:03 | **失敗** 21:22:29 | 通 |
| 53041732404 | 12-31 21:32 | `b27e6e6` → `50fba26` | 178/78/0 | 98/7/0 | 178/161/1 | 通 | **失敗** 21:42:27 | 通 | 通 |
| 53049350521 | 12-31 22:35 | `21239a0` → `09de58e` | 178/78/0 | 98/7/0 | 180/161/1 | 通 | **失敗** 22:45:52 | 通 | 通 |
| 53051520775 | 12-31 22:53 | `858c857` → `09de58e` | 178/78/0 | 97/7/1 | 178/161/1 | 通 | **失敗** 23:04:47 | **失敗** 22:58:17 | 通 |
| 53057014176 | 12-31 23:42 | `687f6b6` → `dd1a6ec` | 178/78/0 | 100/7/0 | 182/161/1 | 通 | **失敗** 23:50:10 | 通 | 通 |
| 53057110625 | 12-31 23:42 | `88979a7` → `dd1a6ec` | 178/78/0 | 97/7/1 | 180/161/1 | 通 | **失敗** 23:53:21 | 通 | **失敗** 23:46:48 |

## 環境・並列・対照

- 28 回すべて同じ: runner の image `windows-2025-vs2026`（版 `20261213.340.1`）、Chrome headless shell `159.0.8154.112`、Node `v22.24.0`。puppeteer-core の版はログに無く不明（「added 25 packages」だけ）
- Python の依存は XlsxWriter が 3.3.7 と 3.3.8 の 2 通り。ほかは同じ。4 件の失敗との関係は見つからない
- 並列は段ごとに違う
  - image-slide: 試験は 1 件ずつ順。ただし 1 件の中で、描き手を並列に起こす（C・D はここ）
  - 芯: 試験を最大 8 本のスレッドで同時に流す。B は文の不一致で、並列とは関係ない
  - `tests/run.sh`: `-j 2`。23 回で失敗 0
- 時間切れ・資源不足を示すログは、4 件のどれにも無い
- 対照（同じ head と base で、成功と失敗の両方がある 2 組。成功側も 3 段すべて回っていて、件数は同じ）

| head → base | 失敗した run | 成功した run | 落ちた試験（`tests/run.sh` の段） |
|---|---|---|---|
| `1865ae2` → `a65f54e` | 52026770337 | 52028344847 | `test_studio_screen` の `test_wheel_keeps_going_and_keys_do_not_bounce` |
| `7e4aa6d` → `53e36d4` | 52023074926 | 51956672770 | `test_studio_screen` の `test_order_hide_scroll_show_and_pdf`（`90 秒待っても真にならなかった`） |

この 2 件は、同じ中身で結果が割れる「揺れ」だったと言える（混みが原因かまでは言えない）。`test_studio_screen` は `71869c9` で画面ごと外れていて、今回の 4 件とは別。揺れの根拠を、4 件の失敗に広げることはできない。

## skip の内訳

最新の run 53057110625。image-slide と芯はログの `skip:` の行、`tests/run.sh` はログに名前が出ないので、その回の中身の skip の条件から数えた（合計がログの 78 と一致）。

- ① Windows で動かせない物
- ② 動かせるのに skip している物。**どれも Windows で流して確かめてはいないので、全件が「見込み」**。動かせば落ちる可能性がある

| 段 | ① | ② | 計 |
|---|---|---|---|
| image-slide | 3 | 4 | 7 |
| 芯 | 45 | 116 | 161 |
| `tests/run.sh` | 3 | 75 | 78 |
| 計 | 51 | 195 | 246 |

注:

- a. 理由文は「リンクを作るのに権限が要る」だが、同じ run の `test_build.t_core_linked`（リンクを作れなければ skip する作り）が通っている（芯の段・`✅ スキルのフォルダだけがリンクで置かれていても動く`）。この CI ではフォルダのリンクを作れる。ファイルのリンクも同じ権限なので、② に入れた。利用者の Windows（開発者モードでない・管理者でない）では作れないことがある。Issue の例では ① なので、① に寄せるなら 5 件が移る
- b. Issue が ① の例に「起動と停止が未確認」を挙げているので ① に入れた。中身は「未確認」で、動かせないと確かめたわけではない。② に寄せるなら 38 件が移る
- c. CI の checkout は深さ 1。深くすれば流せる見込み

### ① Windows で動かせない（51 件）

#### image-slide（3 件）

- **1 件** — `chmod(0)` で読めないファイルを作れない
  - `test_open_slide`: 「読めない auth.json も rc=4」
- **1 件** — 書けない権限を作れない（ログの理由「権限を外せない（Windows・管理者）」）
  - `test_open_slide`: 「書けない作業場所は日本語の 1 行（何が・どこ・次の手）で止まる」
- **1 件** — macOS の置き場の確かめ（Windows には当てはまらない）
  - `test_open_slide`: 「macOS のキャッシュの既定は ~/Library/Caches/quick-slide/<スキル>（macOS のとき）」

#### 芯（45 件）

- **38 件（見込み）** — 「起動と停止は未確認」（Issue の例に従い ①。注 b）
  - `test_open_slide_workspace`: `t_create_open_reuse_stop`、`t_two_at_once`、`t_other_server_on_the_port`、`t_other_server_on_ipv6`、`t_moved_port`、`t_stale_and_broken_server_json`、`t_stop_only_what_it_started`、`t_caller_killed_while_starting`、`t_changed_group_is_not_doubled`、`t_commit_never_replaces`、`t_crash_around_popen`、`t_group_left_without_path`、`t_same_path_gets_no_signal`、`t_stop_during_install`、`t_crash_before_commit`、`t_new_workspace_has_no_sample_and_is_japanese`、`t_success_sentences`、`t_node_messages`、`t_leftover_staging_is_swept`、`t_interrupted_install_is_swept`、`t_install_failures`、`t_node_missing_or_old`、`t_start_failures`、`t_setup_and_doctor`、`t_missing_or_wrong_source`、`t_pack_failure_is_not_a_network_error`、`t_install_that_is_not_the_bundled_one`、`t_existing_workspace_is_left_alone`、`t_check_note_once`、`t_check_note_shapes`、`t_check_note_io_failures`、`t_check_note_same_file`、`t_check_note_same_file_setup`、`t_check_note_skipped_setup`、`t_check_note_skipped_open`、`t_check_note_silent_when_beaten`、`t_existing_workspace_untouched`、`t_setup_touches_nothing_in_existing_workspace`
- **1 件** — SIGKILL の終わり方が無い
  - `test_open_slide_check`: `t_killed_end_is_unfinished`
- **1 件** — 合図（signal）が届かない。Job ごと止まる
  - `test_edits`: `t_stop_painting`
- **2 件** — 実行の権限を外せない
  - `test_oserrors`: `t_entries_say_node_could_not_start`、`t_entries_say_ffmpeg_could_not_start`
- **1 件（見込み）** — 起こした Chrome を数える手段が試験に無い
  - `test_open_slide_check`: `t_timeouts_leave_no_chrome`
- **2 件（見込み）** — mac・Linux の上で Windows を模擬する試験（実機向けではない）
  - `test_browser_lifecycle`: `t_no_taskkill_for_finished_pid`、`t_jobless_holder`

#### `tests/run.sh`（3 件）

- **1 件** — mac の字体の候補の確かめ
  - `test_windows_compat`: `FontTests.test_mac_font_candidates_did_not_change`
- **1 件** — nvm の置き場は mac・Linux のもの
  - `test_clidirs`: `SearchPathTest.test_the_newest_nvm_node_comes_first`
- **1 件** — mac・Linux の止め方の確かめ
  - `test_live_browser`: `BrowserRetryTests.test_posix_retry_after_reap_sends_nothing`

### ② 動かせるのに skip している（見込み 195 件）

#### image-slide（4 件）

- **2 件（見込み）** — リンクを作る権限（理由文）。この CI では作れている（上の注 a）
  - `test_open_slide`: 「シンボリックリンクの index.tsx・外を指す assets は、描く前に断る」、「差し替え: 画像がシンボリックリンクなら、描く前に断る」
- **2 件（見込み）** — `QUICK_SLIDE_OPEN_SLIDE_E2E=1` を付けていないだけ。この調べの範囲のログでは Windows で通していない
  - `test_open_slide`: 「本物の open-slide で通す（QUICK_SLIDE_OPEN_SLIDE_E2E=1 のとき）」、「作業場所を作って開き、足して、止める（QUICK_SLIDE_OPEN_SLIDE_E2E=1 のとき）」

#### 芯（116 件）

- **62 件（見込み）** — 「Windows は未確認」とだけ（停止・中断）
  - `test_stop_interrupted`: `t_painter_main_timeout`、`t_painter_main_error`、`t_painter_main_signal`、`t_painter_worker_timeout`、`t_painter_worker_error`、`t_painter_worker_signal`、`t_codex_main_timeout`、`t_codex_main_error`、`t_codex_main_signal`、`t_codex_worker_timeout`、`t_codex_worker_error`、`t_codex_worker_signal`、`t_auth_timeout`、`t_auth_signal`、`t_auth_term_while_waiting`、`t_step_timeout`、`t_step_error`、`t_step_signal`、`t_step_signal_term`、`t_server_timeout`、`t_server_error`、`t_server_error_before_noted`、`t_server_note_fails`、`t_server_abandon_after_reap`、`t_server_signal`、`t_server_signal_term`、`t_check_timeout`、`t_check_error`、`t_check_signal`、`t_check_signal_term`、`t_dist_timeout`、`t_dist_error`、`t_dist_signal`、`t_dist_signal_term`、`t_check_signal_while_waiting`、`t_step_shell_status`、`t_server_shell_status`、`t_check_shell_status`、`t_dist_shell_status`、`t_export_fake_server_timeout`、`t_export_fake_server_error`、`t_export_fake_server_signal`、`t_export_no_second_taskkill`、`t_export_no_taskkill_after_normal_end`、`t_outcome_painter`、`t_outcome_codex`、`t_outcome_auth`、`t_outcome_step`、`t_outcome_dist`、`t_outcome_check`、`t_outcome_export`、`t_probe_player_timeout`、`t_probe_live_timeout`、`t_probe_motion_timeout`、`t_probe_motion_error`、`t_probe_motion_int`、`t_reused_group_number`、`t_reused_group_number_later`、`t_broken_stderr_keeps_exception`、`t_broken_stderr_export`、`t_setup_open_slide_term_init`、`t_setup_open_slide_term_install`
- **33 件（見込み）** — 「Windows は未確認」とだけ（Chrome の後始末）
  - `test_browser_lifecycle`: `t_export_normal`、`t_export_timeout`、`t_export_exception`、`t_export_stopped`、`t_watch_finds_nested_leftovers`、`t_engine_normal`、`t_engine_timeout`、`t_engine_exception`、`t_engine_stopped`、`t_stop_keeps_ignored_hangup`、`t_render_straggler_holding_stdout`、`t_render_straggler_silent`、`t_video_normal`、`t_video_timeout`、`t_video_exception`、`t_video_stopped`、`t_build_video_stopped`、`t_check_normal`、`t_check_page_timeout`、`t_check_caller_timeout`、`t_check_exception`、`t_edit_normal`、`t_edit_timeout`、`t_edit_caller_timeout`、`t_edit_exception`、`t_cli_run_restores_handlers`、`t_interrupt_run_group`、`t_interrupt_render`、`t_interrupt_render_timer`、`t_stop_failure`、`t_hold_signals`、`t_stop_returns_false`、`t_hold_signals_while_restoring`
- **8 件（見込み）** — 「Windows は未確認」とだけ（動画の中断）
  - `test_video_interrupt`: `t_video_interrupt_stderr`、`t_build_video_interrupt_stderr`、`t_video_stop_failure_survives`、`t_video_real_errors_survive`、`t_video_reason_survives_a_held_pipe`、`t_video_interrupt_with_a_held_pipe`、`t_video_long_output_without_newline`、`t_stopped_with_a_full_stderr`
- **5 件（見込み）** — 「Windows は未確認」とだけ（検査の停止）
  - `test_open_slide_check`: `t_parent_terminated`、`t_parent_interrupted`、`t_node_killed`、`t_profile_place`、`t_no_node_no_profile`
- **1 件（見込み）** — 「Windows は未確認」とだけ（中で node へのリンクを作る）
  - `test_skip_count`: `t_partial_checks_are_not_lost`
- **4 件（見込み）** — ffmpeg・ffprobe が CI に無いだけ（入れれば流せる）
  - `test_edits`: `t_video_waits_for_the_build`。`test_motion`: `t_motion_mp4_file`、`t_motion_new_video_refusals`、`t_motion_new_video_length`
- **2 件（見込み）** — リンクを作る権限（理由文）。この CI では作れている（上の注 a）
  - `test_isolated`: `t_link_to_outside_is_refused`。`test_open_slide_check`: `t_check_leaves_workspace_links_alone`
- **1 件（見込み）** — `QUICK_SLIDE_OPEN_SLIDE_E2E=1` を付けていないだけ
  - `test_open_slide_check`: `t_real_open_slide`

#### `tests/run.sh`（75 件）

- **47 件（見込み）** — 偽の Chrome を shebang で起こす作りと「停止とリンクは未確認」（偽物の起こし方を直せば流せる）
  - `test_open_slide_export`: `OpenSlideExportTests.test_all_formats_replace_existing_output`、`OpenSlideExportTests.test_omitted_workspace_uses_the_default_place`、`OpenSlideExportTests.test_omitted_workspace_without_a_default_says_how_to_make_one`、`OpenSlideExportTests.test_omitted_workspace_that_is_incomplete_is_checked_as_before`、`OpenSlideExportTests.test_default_timeout`、`OpenSlideExportTests.test_long_wait_is_reported_once`、`OpenSlideExportTests.test_short_export_is_not_reported`、`OpenSlideExportTests.test_longest_name_of_each_format_is_exported`、`OpenSlideExportTests.test_name_over_the_limit_stops_before_writing`、`OpenSlideExportTests.test_one_long_format_keeps_every_existing_output`、`OpenSlideExportTests.test_direct_export_checks_the_length_first`、`OpenSlideExportTests.test_length_is_counted_in_bytes`、`OpenSlideExportTests.test_full_width_name_is_refused_without_writing`、`OpenSlideExportTests.test_selected_formats_without_duplicates`、`OpenSlideExportTests.test_slide_entry_passes_the_subcommand`、`OpenSlideExportTests.test_server_on_another_port_is_followed`、`OpenSlideExportTests.test_grandchild_that_ignores_sigterm_is_stopped`、`OpenSlideExportTests.test_other_version_warns_and_continues`、`OpenSlideExportTests.test_one_format_failing_keeps_old_outputs`、`OpenSlideExportTests.test_silent_server_times_out`、`OpenSlideExportTests.test_hanging_exporter_times_out`、`OpenSlideExportTests.test_sigterm_stops_children`、`OpenSlideExportTests.test_port_check_sees_a_running_server`、`OpenSlideExportTests.test_server_that_exits_fails`、`OpenSlideExportTests.test_unreadable_config_fails`、`OpenSlideExportTests.test_replace_failure_reports_what_was_replaced`、`OpenSlideExportTests.test_replace_without_its_source_names_both_sides`、`OpenSlideExportTests.test_input_errors`、`OpenSlideExportTests.test_missing_tools`、`OpenSlideExportTests.test_folder_linking_outside_is_refused`、`OpenSlideExportTests.test_entry_linking_outside_is_refused`、`OpenSlideExportTests.test_links_inside_the_workspace_are_copied`、`OpenSlideExportTests.test_link_to_its_own_parent_is_refused`、`OpenSlideExportTests.test_scope_is_merged_and_hidden_entries_are_left`、`OpenSlideExportTests.test_success_after_the_deadline_is_not_published`、`OpenSlideExportTests.test_deadline_passes_inside_one_file`、`OpenSlideExportTests.test_named_pipe_is_refused_without_blocking`、`OpenSlideExportTests.test_finished_config_group_is_stopped_before_the_server`、`OpenSlideExportTests.test_config_group_that_cannot_be_stopped_fails`、`OpenSlideExportTests.test_endless_log_stops_the_export`、`OpenSlideExportTests.test_signal_between_spawn_and_registration`、`OpenSlideExportTests.test_signal_right_after_making_temporaries`、`OpenSlideExportTests.test_signal_while_replacing_finishes_all`、`OpenSlideExportTests.test_signal_just_before_cleanup`、`OpenSlideExportTests.test_replace_failure_with_a_signal_still_reports`、`OpenSlideExportTests.test_signal_while_stopping_does_not_signal_a_pid_twice`、`OpenSlideExportTests.test_wrapper_overrides_agent_and_download`
- **19 件（見込み）** — 「Windows では未確認」とだけ
  - `test_live_browser`: `BrowserCleanupTests.test_browser_normal`、`BrowserCleanupTests.test_browser_start_timeout`、`BrowserCleanupTests.test_browser_exception_without_close`、`BrowserCleanupTests.test_class_setup_failure_with_teardown_only`、`BrowserCleanupTests.test_browser_sigterm`、`BrowserCleanupTests.test_sigterm_while_chrome_is_starting`、`BrowserCleanupTests.test_sigterm_inside_a_test_method_ends_the_process`、`BrowserCleanupTests.test_group_sighup`、`BrowserCleanupTests.test_second_sigterm_during_cleanup`、`BrowserCleanupTests.test_failing_page_close_does_not_stop_cleanup`、`BrowserCleanupTests.test_failing_page_close_at_exit`、`BrowserCleanupTests.test_interrupted_close_is_retried_at_exit`、`BrowserCleanupTests.test_interrupt_twice_during_close`、`BrowserCleanupTests.test_failed_stop_keeps_registration`、`BrowserCleanupTests.test_second_close_does_not_stop_again`、`BrowserCleanupTests.test_spawn_failure_removes_profile_at_once`、`BrowserCleanupTests.test_group_sigint`、`BrowserCleanupTests.test_ignored_sighup_is_kept`、`BrowserCleanupTests.test_existing_sigterm_handler_is_kept`
- **5 件（見込み）** — `QUICK_SLIDE_OPEN_SLIDE_E2E=1` を付けていないだけ
  - `test_open_slide_brand_e2e`: `BrandTests.test_brand_and_visible_text_in_five_languages`、`BrandTests.test_agent_disabled_text_in_five_languages`、`BrandTests.test_no_upstream_update_checks`。`test_open_slide_card_kind_e2e`: `CardKindTests.test_badge_is_shown_only_for_decks_with_kind`。`test_open_slide_dist`: `RealTests.test_rebuild_pack_install_and_serve`
- **1 件（見込み）** — `QUICK_SLIDE_FRESH_E2E=1` を付けていないだけ
  - `test_p5_fresh_machine`: `FreshMachineTests.test_fresh_machine`
- **1 件（見込み）** — `QUICK_SLIDE_FRESH_E2E=1` が無いことに加え「Windows では未確認」
  - `test_open_slide_export_e2e`: `OpenSlideExportEndToEndTests.test_export_three_formats_and_reflect_screen_edits`
- **1 件（見込み）** — リンクを作る権限（理由文）。この CI では作れている（上の注 a）
  - `test_script_help`: `ScriptHelpTests.test_video_through_a_linked_skill_folder`
- **1 件（見込み）** — 浅い clone で上流の木が無い（Windows とは無関係。注 c）
  - `test_open_slide_dist`: `FastTests.test_only_the_listed_upstream_files_are_changed`

## CI を手で流す場合の 1 件（流していない）

C・D は未確定なので、候補の仕組み（並列の追記で行が欠ける）が Windows で起きるかを、コードを変えずに確かめられる。`test.yml` の `only` に次の 1 行を渡す（3 つのプロセスが同じファイルに `"a"` で 1 行ずつ足すのを 300 回。数分）。手元では 3 回に減らして、構文が通ることだけを確かめた。

```bash
python3 -c 'import os,subprocess,sys,tempfile,time;c="import sys,time;time.sleep(max(0,float(sys.argv[2])-time.time()));f=open(sys.argv[1],chr(97),encoding=sys.argv[4]);f.write(sys.argv[3]+chr(10));f.close()";d=tempfile.mkdtemp();run=lambda p,t:([q.wait() for q in [subprocess.Popen([sys.executable,"-c",c,p,t,str(i),"utf-8"]) for i in range(3)]],len(open(p).read().split()));r=[run(os.path.join(d,str(k)),str(time.time()+0.5)) for k in range(300)];ok=[n for codes,n in r if not any(codes)];print("rounds",len(r),"child errors",len(r)-len(ok),"lost",sum(n<3 for n in ok))'
```

読み方:

- `lost` が 1 以上: この runner で追記が欠ける。候補を強く支持する。ただし、過去の失敗がそれだったという証明ではない
- `lost 0`: 未確定のまま（当たる時機が狭いだけかもしれない）
- `child errors` が 1 以上の回は、`lost` に数えていない（子が書けなかった回。別の形として読む）

## 既にある Issue との関係

- Issue 11（Windows を必須にし、4 並列に上げる）: **残す**。必須にするのは、B を直し、C・D の原因を確かめて手当てしてから。並列を上げる対象の画面の試験は `71869c9` で外れたので、その項目は見直しが要る
- Issue 180（Job Object を作れなかった場合の 2 件）: not planned で閉じられている。今回の 33 件に Job Object の失敗は無く、重ならない

## 確かめていないこと

- C・D の原因（記録の欠けか、余分な呼び出しか、記録前の失敗か）
- Windows の並列の追記で行が欠けるか
- ② の各試験が Windows で通るか
- 12-27 以前の失敗の中身
- 4 件を直したあとに、別の揺れが残っていないか

## 直すなら（小さい案の一覧。直すかは利用者が決める）

1. B: 期待する文のパスを `str(Path("/somewhere/file"))` で作る — **小**
2. C・D（候補への手当て）: 偽の描き手の記録を、呼び出しごとに別のファイルにする（数えるときに集める）。欠けか余分な呼び出しかも見分けられる — **小**
3. skip（検証案）: リンクの 5 件の条件を「実際に作れなければ skip」にして流してみる — **小**
4. skip（検証案）: checkout を深くして、上流の木の 1 件を流す — **小**
5. skip（検証案）: CI に ffmpeg・ffprobe を入れて 4 件を流す — **小**
6. skip（検証案）: 「Windows は未確認」の組を 1 組ずつ流して確かめる（停止・中断、Chrome の後始末、動画、書き出し） — **大**

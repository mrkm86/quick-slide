#!/usr/bin/env bash
# image-slide のテスト。これ1本で全部走る。
#
# 方針:
#   - 本物の Codex は呼ばない（サブスク枠を減らさない）。偽物の codex（fake_codex.py）と偽の実ホームで、
#     認証の確認が1回だけ・並列・失効で止まる・描き直し・枠切れの待ち・帯の検査・使い回しを確かめる
#   - 失敗したら非ゼロで落ちる
set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1   # スキルの中に __pycache__ を残さない（配る物・リンク先）

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chmod +x "$DIR/fake_codex.py"
# 雛形の XXXXXX は GNU の mktemp（Windows の Git Bash）が要る。`-t <名前>` は mac でしか通らない
TMPBASE="${TMPDIR:-/tmp}"   # mac の TMPDIR は / で終わる。// が残ると、パスを見比べる試験がずれる
SCRATCH="$(mktemp -d "${TMPBASE%/}/image-slide-tests.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT
# 試験が tempfile で作る一時フォルダもここへ寄せ、落ちた試験の分も最後にまとめて消す
mkdir -p "$SCRATCH/tmp" "$SCRATCH/quick-slide-home" "$SCRATCH/image-slide-cache"
export TMPDIR="$SCRATCH/tmp"
export QUICK_SLIDE_TEST_ROOT="$SCRATCH"
: > "$SCRATCH/.quick-slide-test-root"   # 試験の側の確かめ（core/tests/isolated.py）が見る目印
# 実の置き場（~/.quick-slide・~/Library/Caches/quick-slide）を読まない・書かない
export QUICK_SLIDE_HOME="$SCRATCH/quick-slide-home"
export IMAGE_SLIDE_CACHE="$SCRATCH/image-slide-cache"
export SLIDE_CACHE="$SCRATCH/slide-cache"
export SLIDE_CONFIG="" HTML_SLIDE_CONFIG="" IMAGE_SLIDE_CONFIG=""

python3 "$DIR/../../../core/tests/isolated.py" || exit   # 置き場の確かめを読まない試験ファイルがあれば、始める前に止める

pass=0
skip=0
fail=0

run() {   # run "テスト名" 関数名 [試験のファイル]
  local name="$1"; shift
  out=$(python3 "$DIR/${2:-test_logic.py}" "$1" 2>&1)
  case $? in
    0)
      echo "  ✅ $name"
      pass=$((pass + 1)) ;;
    77)   # 試験の側の skip（core/tests/isolated.py の SKIPPED）
      echo "  ⏭️ $name"
      echo "$out" | grep '^skip:' | sed 's/^/     /'
      skip=$((skip + 1)) ;;
    *)
      echo "  ❌ $name"
      echo "$out" | sed 's/^/     /'
      fail=$((fail + 1)) ;;
  esac
}

echo "=== image-slide tests ==="
echo "--- 受け口（台本）"
run "全部の型に描き方の言葉がある" every_type_has_words
run "見本の台本が通る" sample_passes
run "台本の誤り（一番外の知らないキー・知らない型・必須・URL・画像なし）は rc=2・codex を呼ばない" script_errors
run "描く指示: 中身と文脈は入る・talk とパスと _ のキーは入らない・帯は要るときだけ" prompt_content
run "画像の枠は決まった置き場を見て参照画像にする・5枚を超えたら rc=2（Codex の上限）" image_refs
run "_characters: ページごとのキャラを名前つきで添える・枚数に数える・透過は白に合成して渡す" characters
run "--image-look: 3語・指定したときだけ1行足す・鍵が変わる" image_look
run "revise: 1枚だけ直す・微修正は今の絵を土台に添え、作り直しは添えない・前の絵を残す・直した絵を deck が使い回す" revise
echo "--- 構図は任せる"
run "構図は指定しない・スタイルの既定は visual・製品のレイアウトの棚は無い" composition_left_to_codex
echo "--- スタイル（--style）"
run "組み込み（standard・visual）・前の名前の案内・カスタムスタイルの YAML・誤りは rc=2・レイアウトのファイルに style は書かない" styles_builtin_and_custom
run "infographic: 5枚の台本が1枚に（exec 1回・区画・PPTX 1枚・ページ番号なし・ノートに全ページ）" infographic_one_page
run "infographic: 1枚目の _layout が効く・ほかのページの別レイアウトは rc=2・カスタムの one_page" infographic_layout_and_errors
run "templates/ のカスタムスタイル・カスタムレイアウトの雛形がそのまま読める" templates_load
run "テーマの主役の色と差し色（描く指示の使い分け・古い書き方は rc=2）" theme_primary_accent
run "描く指示: 飾りの数字・記号的に描く・kpi の頼んでいない強調・compare の既定はそのまま" prompt_extra_clauses
run "テーマが無いときは探した絶対パスと台本のフォルダを言う・--help に相対パスの起点" theme_missing_says_where
run "改行の入った題: 代替テキストは詰まらない・ノートの改行は残る" alt_keeps_line_breaks_apart
echo "--- 持ち込みのレイアウト（--layout）"
run "描く指示: 構図・部品の文字・作風・構図の見本の番号・_layout の無いページは任せる・中身で鍵が変わる" custom_layout_prompt
run "check に出る・渡していない名前・無い部品・形の誤り・無いファイル・知らないキーは rc=2" custom_layout_cli_and_errors
run "deck: 構図の見本は指定したページだけに添える・build.json と inspect.md に出る" custom_layout_deck
run "利用者の絵: 途中で切れた JPEG は 5 つの入口と convert の写しで日本語の 1 行・正常な絵は通る" broken_user_pictures
run "利用者の絵: Pillow が無い・上限超過・JPEG でも PNG でもない絵は、壊れと言わずに 1 行出して通す（ロゴは止める）" unchecked_user_pictures
echo "--- 合成"
run "16:9 にそろえる（伸縮・左右を切る・地の色で足す）・透明な所は地の色に合成する" normalize
run "帯の検査（白・物あり・無地の暗い帯）と、帯の上の文字の色" band_check
echo "--- 認証と並列（偽物の codex）"
run "並列で描く・認証の確認は1回・API キーを渡さない・隔離ホームは別々で消える・実 auth.json は不変" deck_parallel
run "出力: 既定で PPTX・PDF・ページの画像・サムネイル・--format で選ぶ・誤りは rc=2・減ったページの画像を消す" formats_and_thumbs
run "同じ中身は描き直さない（codex も認証も呼ばない）・変えたページだけ・--redo" deck_cache_and_redo
run "--keep: 置いてある絵は鍵が変わっても描き直さない・鍵は前のまま・--redo が勝つ（ADR 0017）" deck_keep
run "描いた絵はキャッシュの区画・出力フォルダに raw/・base/ を残さない・前の形の raw/ は移して使い回す（ADR 0015）" cache_area
run "キャッシュの上限: 古い区画から消す・今の区画・少し前の区画・印の無いフォルダは消さない・0 は消さない" cache_trim
run "置き場: 根っこは QUICK_SLIDE_HOME（既定 ~/.quick-slide）・設定と出力は engines/<スキル>/・環境変数と設定が優先" places
run "macOS のキャッシュの既定は ~/Library/Caches/quick-slide/<スキル>（macOS のとき）" places_mac_cache
run "認証の失効で残りを止めて rc=4・PPTX を書かない" auth_dead_stops
run "並列で走っている最中の失効でも、ほかのワーカーを止めて隔離ホームを消す" auth_stops_running_workers
run "ログインしていない・auth.json が無いと rc=4" not_logged_in
run "auth --quick: codex を呼ばずに、本体とログインの記録だけを見る" quick_auth_looks_without_calling_codex
run "期限間近のトークンは実ホームで1回だけ更新する・日数だけでは更新しない（codex と同じ）・API キーのログインを見分ける" stale_token_refreshes_once
run "失敗は1回描き直す・描けなければ rc=1 で PPTX を書かない" retry_on_failure
run "枠切れ（429）は待って続ける" rate_limit_waits
run "帯が空いていなければ理由を添えて描き直す・直らなければ板を敷いて警告" band_retry_and_plate
run "ワーカーの中のトークンの更新を数えて警告する" worker_refresh_is_reported
echo "--- Codex レビュー r1 の指摘の再発防止"
run "並びの中の role・side は中身として残す／配置の指定は別に渡し、鍵にも入る" content_keeps_nested_and_layout
run "photo の全面の hide_text: 使えない置き方では止める・出典のほかは描かせない・false は鍵を変えない" photo_image_only
run "画像の枠の名前（gallery は image1…）" image_slots
run "描き直しに失敗しても、前の絵と鍵の組は崩れない" failed_redo_keeps_old_pair
run "描き手の切れた絵は採用しない・消せなくても検査できなくても、前の絵と鍵の組は崩れない" broken_candidate
run "準備の途中で落ちても、隔離ホーム（auth.json のコピー）を残さない" private_home_cleanup
run "壊れた auth.json・タイムゾーンの無い時刻・時間切れも rc=4 の扱い" auth_malformed_is_rc4
run "トークンはログ・build.json・画面に出さない" secrets_redacted
run "警告の中の語（token_revoked・429.png）を失効・枠切れと読み違えない" warning_words_not_misread
run "PPTX の帯の文字は確認用の絵と同じ大きさ（11pt）" pptx_text_size
echo "--- Codex レビュー r2 の指摘の再発防止"
run "止めたワーカーのログも、トークンを伏せてから写す" stopped_worker_logs_redacted
run "絵が返っていても失効が出たら止めて rc=4" auth_with_image_stops
run "壊れた鍵（書きかけの .json）のページは描き直す" broken_meta_redraws
run "ログの行の読み方: 時刻つきの ERROR・警告の中の語・429.png・--json の失敗のイベント" failure_lines_reading
run "読めない auth.json も rc=4" unreadable_auth_is_rc4
echo "--- ロゴ（ADR 0008）"
run "透明な余白を切る・縮めるだけ・右下 → 左下 → 置かない・1色でない所（ぼけ・グラデーション）には置かない・本文は帯の右下・--logo-position（左下 → 右下・右上 → 右下）" logo_place
run "deck: 表紙に帯を頼まない・ふさがった角には置かない・帯の板の上・地とロゴは別の部品・ページ番号は中央下・左下ならフッタはロゴの右・左上は止める" logo_deck
run "ページ番号は既定でオフ（page_numbers: true のときだけ）" page_numbers_default_off
run "透かし（--watermark）: 全ページの中央下の端・PPTX の絵にも焼く・下の行はフッタか番号があるときだけ上げる（透かしの有無では動かない）" watermark
run "visual は本文も全面に描かせる（帯を頼まない・板を敷かない）・standard は帯" visual_bleed
run "全面のページ: フッタ・ページ番号を載せる所で、重ねる文字が読めるかを見る" chrome_check
run "全面のページ: 読めなければ描き直し、直らなければ文字の後ろに地を敷く（PPTX・記録にも）" chrome_redraw_and_plate
echo "--- PPTX"
run "PPTX: 16:9・全面の絵・代替テキスト・ロゴ・フッタ・ページ番号のフィールド・ノート" pptx_structure
echo "--- open-slide への出し先"
run "足すだけで元のバイトは変えない（notes の補い・BOM・CRLF・末尾の改行・コメント・名前の重なり）" insert_keeps_everything test_open_slide.py
run "新しいデッキ（題・作成日・notes・meta.theme は指定したときだけ）" new_deck test_open_slide.py
run "読めない形（配列でない・spread・notes の式など）は理由を言って断る" refused_forms test_open_slide.py
run "open-slide.config.ts の slidesDir を、一意に決まるときだけ読む" config_forms test_open_slide.py
run "偽の描き手: 1920×1080 にそろえ・ロゴを焼き・ページ番号は焼かず・毎回新しい名前で足す" command_painter_adds_pages test_open_slide.py
run "デッキが無ければ作る" new_deck_from_command test_open_slide.py
run "一部が描けない: 描けたページだけ足し rc=1・--resume で末尾に足し、二重に足さない" partial_failure test_open_slide.py
run "全部描けない: デッキを作らない・既存のデッキは変えない" all_failed_makes_nothing test_open_slide.py
run "hand: 注文を書いて待つ・置いた分だけ足す・置かれた絵は消さない" hand_resume test_open_slide.py
run "codex は image-slide の設定と IMAGE_SLIDE_CODEX を使う・失効は rc=4" codex_uses_image_slide_config test_open_slide.py
run "index.tsx の置き換えに失敗: 元のまま・同じ絵で再開し、描き直しも上書きもしない" write_failure_resumes_with_the_same_picture test_open_slide.py
run "書いた後で止まっても、続きで二重に足さない" stop_after_write_does_not_add_twice test_open_slide.py
run "直前の保存から 1.5 秒待つ・読んでから書くまでの保存を消さない・書き換わり続けたらやめる" waits_and_rereads test_open_slide.py
run "書けない作業場所（形・ID・外を指す）は、描く前に断る" refuses_before_drawing test_open_slide.py
run "シンボリックリンクの index.tsx・外を指す assets は、描く前に断る" refuses_symlinks test_open_slide.py
run "続きは、入力が変わっていれば断る・実行 ID の形" resume_rejects_changed_input test_open_slide.py
run "確かめた後に同じ名前の画像が現れたら、上書きしない（同じ中身なら使う）" asset_created_by_someone_else test_open_slide.py
run "新しいデッキを作る直前に作られたら、そのデッキへの追記にする" new_deck_created_by_someone_else test_open_slide.py
run "作る前に失敗して、続きまでにほかが作ったら、この実行が作ったとは扱わない" deck_created_before_resume test_open_slide.py
run "ハードリンクを使えない場所では、画像も index.tsx も作らずに止まる" without_hard_links test_open_slide.py
run "描いている間にデッキが対応できない形に変わったら、何も置かずに止まる" deck_changes_while_drawing test_open_slide.py
run "描けないページがあり、書き込みも失敗したら、両方を言う" drawing_and_writing_both_fail test_open_slide.py
run "呼び出し元を守る: auth/check/deck/revise/convert・slide.py・TYPES" existing_entries test_open_slide.py
run "--workspace を省くと、足すのも差し替えも既定の作業場所・無ければ rc=4" default_workspace test_open_slide.py
run "描き手を呼ぶ回数の上限を描く前に言う・実際の回数は超えない" calls_are_announced_and_capped test_open_slide.py
run "書けない作業場所は日本語の 1 行（何が・どこ・次の手）で止まる" unwritable_place_is_said_in_japanese test_open_slide.py
run "OS の失敗の文は日本語の 1 行（errno ごと・画像・まとめた失敗）" os_errors_in_japanese test_open_slide.py
run "ハードリンクの失敗の番号ごとの文（置く所に注入）" hard_link_failure_at_the_call test_open_slide.py
run "解析の node を起こせないときは PATH を案内する" parser_launch_failure test_open_slide.py
run "SKILL.md の open-slide の節と、入口の 2 行" skill_text test_open_slide.py
run "差し替え: 画像の指定 1 か所だけが変わる（BOM・CRLF・末尾の改行・絵文字・二重引用符・手直し）・前の絵は消える" replace_changes_only_the_picture test_open_slide.py
run "差し替え: --note は今の絵の原画を土台に・2 回続けられる・--remake・土台が無ければ断る" replace_note test_open_slide.py
run "差し替え: 台本のページを別に指定でき、描く前に言って食い違いを警告する" replace_other_script_page test_open_slide.py
run "差し替え: ロゴを置ける角が無ければ、そう言う" replace_logo_without_a_plain_corner test_open_slide.py
run "差し替え: 引数の誤り・対応外の形・無いページは、描く前に rc=2" replace_refuses_before_drawing test_open_slide.py
run "差し替え: 画像がシンボリックリンクなら、描く前に断る" replace_refuses_a_linked_picture test_open_slide.py
run "差し替え: 並べ替えても同じ部品を直す・対象が変わったら書かない" replace_follows_the_component test_open_slide.py
run "差し替え: hand・描けない・置き換えの失敗・書いた直後の停止から、続きを流す" replace_resume test_open_slide.py
run "差し替え: 前の絵は、どこからも参照されていないときだけ消す（描けない・書けない回は消さない）" replace_removes_the_old_picture test_open_slide.py
run "差し替え: 中身違い・リンクは残す・消せなくても差し替えは成功" remove_old_keeps_what_it_cannot_prove test_open_slide.py
run "差し替え: 前の絵の参照（UTF-16・エスケープ・組み立て・リンク）は残す・説明の文章は数えない" old_picture_references test_open_slide.py
run "差し替え: 直前の保存を待ち、読んでから書くまでの保存を消さない" replace_waits_and_rereads test_open_slide.py
run "本物の open-slide で通す（QUICK_SLIDE_OPEN_SLIDE_E2E=1 のとき）" e2e test_open_slide.py
run "作業場所を作って開き、足して、止める（QUICK_SLIDE_OPEN_SLIDE_E2E=1 のとき）" e2e_workspace test_open_slide.py

echo "=== pass $pass / skip $skip / fail $fail ==="
[ "$fail" -eq 0 ]

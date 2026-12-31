#!/usr/bin/env bash
# 導入と更新・公開前の検査のテスト。これ1本で全部走る（芯と描き方のテストは core/tests・skills/image-slide/tests の run.sh）。
#
# 方針:
#   - 実の置き場（~/.quick-slide）を読まない・書かない。使い捨てのフォルダを使う
#   - 本物のブラウザ（ヘッドレス Chrome）を使う試験の道具は tests/live。Chrome が無ければ skip する
#   - 本物の claude / codex は呼ばない。絵を描く手の既定を「呼ばれたら落ちる」偽物にしておき、
#     試験は自分で偽物を差す。描いた絵のキャッシュも使い捨てのフォルダへ
#   - .pyc を書かない（このリポは配布物そのもので、__pycache__ を残さない）
#   - 失敗したら非ゼロで落ちる
#
# 使い方: bash tests/run.sh [-v] [-j 並列数]（既定 4、-j 1 は直列）
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$ROOT/src"
unset QUICK_SLIDE_BROWSER
REFUSE="$ROOT/tests/fakes/refuse.py"
chmod +x "$REFUSE" "$ROOT"/skills/*/tests/fake_codex.py "$ROOT"/core/tests/fake_codex.py 2>/dev/null
export SLIDE_CODEX="$REFUSE" HTML_SLIDE_CODEX="$REFUSE" IMAGE_SLIDE_CODEX="$REFUSE"
# PATH の外のよくある置き場（npm のグローバル・Homebrew など）は探させない。そこにある本物の claude・codex を見つけてしまう
export QUICK_SLIDE_CLI_DIRS=""
# 雛形の XXXXXX は GNU の mktemp（Windows の Git Bash）が要る。`-t <名前>` は mac でしか通らない
TMPBASE="${TMPDIR:-/tmp}"   # mac の TMPDIR は / で終わる。// が残ると、パスを見比べる試験がずれる
SCRATCH="$(mktemp -d "${TMPBASE%/}/quick-slide-tests.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT
# 試験が tempfile で作る一時フォルダもここへ寄せ、落ちた試験の分も最後にまとめて消す
mkdir -p "$SCRATCH/tmp"
export TMPDIR="$SCRATCH/tmp"
export QUICK_SLIDE_TEST_ROOT="$SCRATCH"
: > "$SCRATCH/.quick-slide-test-root"   # 試験の側の確かめ（core/tests/isolated.py）が見る目印
# Chrome と Node の在りかだけは、置き場を使い捨てに替える前に引いておく
if [ -z "${HTML_SLIDE_CHROME:-}" ] || [ -z "${HTML_SLIDE_NODE_MODULES:-}" ]; then
  eval "$("$PY" "$ROOT/core/slidecore/browser.py" | "$PY" -c '
import json, shlex, sys
r = json.load(sys.stdin)
for name, key in (("HTML_SLIDE_CHROME", "chrome"), ("HTML_SLIDE_NODE_MODULES", "node_modules")):
    if r[key]["ok"]: print("export " + name + "=" + shlex.quote(r[key]["path"]))')"
fi
export QUICK_SLIDE_HOME="$SCRATCH/home"
export SLIDE_CACHE="$SCRATCH/slide-cache" IMAGE_SLIDE_CACHE="$SCRATCH/image-slide-cache"
export CODEX_HOME="$SCRATCH/no-codex-home"
export SLIDE_CONFIG="" HTML_SLIDE_CONFIG="" IMAGE_SLIDE_CONFIG=""

cd "$ROOT"
"$PY" "$ROOT/core/tests/isolated.py" || exit   # 置き場の確かめを読まない試験ファイルがあれば、始める前に止める
# `python -m unittest` と同じ。ただし試験を回すこのプロセスの表示（-v の試験名・失敗の報告）だけは UTF-8 にする
# （Windows の既定は cp932）。PYTHONIOENCODING や -X utf8 は使わない: 子のプロセスや本体の open() にも効いて、
# 本体の文字コードの書き忘れを隠してしまう
"$PY" -c 'import sys
for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8")
sys.argv[0] = "python -m unittest"
import runpy
runpy.run_path("tests/parallel.py", run_name="__main__")' "$@"
rc=$?
# 念のため（PYTHONDONTWRITEBYTECODE を外して走らせた後でも残さない）
find "$ROOT/src" "$ROOT/tests" "$ROOT/skills" "$ROOT/core" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null   # エンジンを子で呼ぶ試験が skills にも残す
exit $rc

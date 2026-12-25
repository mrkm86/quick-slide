#!/usr/bin/env bash
# html-slide-next のテスト。これ1本で全部走る。
# ネットワークにも、実の置き場（~/.quick-slide）にも触らない。本物の Codex は呼ばない（呼んだら落ちる偽物を差す）。
set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMPBASE="${TMPDIR:-/tmp}"
SCRATCH="$(mktemp -d "${TMPBASE%/}/html-slide-next-tests.XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT
mkdir -p "$SCRATCH/tmp" "$SCRATCH/home"

# Chrome と Node の在りかだけは、実の置き場から先に引いておく（下で置き場を使い捨てに替えるため）
if [ -z "${HTML_SLIDE_CHROME:-}" ] || [ -z "${HTML_SLIDE_NODE_MODULES:-}" ]; then
  eval "$(python3 "$DIR/../scripts/browser.py" | python3 -c '
import json, shlex, sys
r = json.load(sys.stdin)
if r["chrome"]["ok"]: print("export HTML_SLIDE_CHROME=" + shlex.quote(r["chrome"]["path"]))
if r["node_modules"]["ok"]: print("export HTML_SLIDE_NODE_MODULES=" + shlex.quote(r["node_modules"]["path"]))')"
fi
export TMPDIR="$SCRATCH/tmp" QUICK_SLIDE_HOME="$SCRATCH/home" HTML_SLIDE_NEXT_CACHE="$SCRATCH/cache" CODEX_HOME="$SCRATCH/no-codex"
export HTML_SLIDE_CODEX="$DIR/refuse_codex.py"
chmod +x "$DIR"/*codex.py 2>/dev/null

echo "=== html-slide-next tests ==="
python3 "$DIR/run_tests.py" "$@"

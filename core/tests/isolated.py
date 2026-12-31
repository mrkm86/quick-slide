"""試験が実の置き場に書かないようにする確かめ。試験の側の 3 か所（core/tests・image-slide の tests・tests/）がここを読む。

どの run.sh も、自分で作った使い捨てのフォルダに目印のファイルを置き、その場所を QUICK_SLIDE_TEST_ROOT で渡す。TMPDIR と
置き場は全部その下に置く（tests/parallel.py の子と、試験が起こす子は、目印の変数を引き継ぐ）。目印が無い・外を指す置き場がある・
外から設定を足されるときは、直接起こされたとみなして何も書かないうちに止める。
unittest は import 中の SystemExit を失敗の 1 件にして続けるので、os._exit を使う。

この確かめは誤操作を防ぐためのもので、悪意のある試験からの隔離ではない。目印のファイルと環境変数を手で用意する回り道は防がない。
`sys.path` の差し替えなどで別の部品を読ませる回り道は防がない。
`unguarded` は、試験ファイルがこの部品を読んでいることを、実行せずに構文だけで見る（実行時の条件や偽装は証明しない）。

skip の数え方もここに置く。試験は `skip(理由)` で止め、ランナーは `run_case` の終了コード 77 を skip に数える。
"""
import ast
import os
import sys
import unittest
from pathlib import Path

ROOT_VAR, MARK = "QUICK_SLIDE_TEST_ROOT", ".quick-slide-test-root"
PLACES = ("TMPDIR", "QUICK_SLIDE_HOME", "SLIDE_CACHE", "IMAGE_SLIDE_CACHE")
CONFIGS = ("SLIDE_CONFIG", "HTML_SLIDE_CONFIG", "IMAGE_SLIDE_CONFIG")
# 描き手の選び（core/slidecore/painter.py）を変える変数。流す側の環境（Codex の端末の中など）で試験の結果が変わらないように外す
PAINTER_VARS = ("SLIDE_PAINTER", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX")


def _disposable() -> bool:
    def real(value: str) -> str:
        return os.path.normcase(os.path.realpath(value))

    root = os.environ.get(ROOT_VAR)
    if not root or not os.path.isfile(os.path.join(root, MARK)) or any(os.environ.get(n) for n in CONFIGS):
        return False
    under = real(root) + os.sep
    return all(os.environ.get(n) and real(os.environ[n]).startswith(under) for n in PLACES)


def require(*, run: str) -> None:
    if not _disposable():
        print(f"NG: 試験の置き場が使い捨てになっていないので止める。{run} で流す", file=sys.stderr, flush=True)
        os._exit(2)
    for name in PAINTER_VARS:           # 要る試験は、自分で設定する
        os.environ.pop(name, None)


# --- 試験ファイルが、この部品を読んでいるか -------------------------------------------------------

TEST_DIRS = ("core/tests", "skills/*/tests", "tests")
# この部品を代わりに読む共通部品 → 正規の置き場。同じ名前でも、ほかのフォルダのものは認めない
VIA = {"common": "core/tests", "helpers": "tests", "test_logic": "skills/image-slide/tests"}


def _guards(body: list) -> bool:
    """モジュールの先頭の段で `import isolated` し、その後ろで `isolated.require(...)` を呼んでいるか。"""
    imported = False
    for node in body:
        if isinstance(node, ast.Import) and any(a.name == "isolated" and a.asname is None for a in node.names):
            imported = True
        elif imported and isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            f = node.value.func
            if isinstance(f, ast.Attribute) and f.attr == "require" and isinstance(f.value, ast.Name) and f.value.id == "isolated":
                return True
    return False


def _body(path: Path) -> list:
    return ast.parse(path.read_bytes(), str(path)).body


def unguarded(root: Path) -> list[str]:
    """root の下の試験ファイルのうち、この部品を読んでいないもの（と、読めないもの）。空なら全部読んでいる。"""
    bad = []
    for pattern in TEST_DIRS:
        files = sorted(root.glob(f"{pattern}/test_*.py"))
        if not files:
            bad.append(f"{pattern}: 試験ファイルが見つからない")
        for file in files:
            name = file.relative_to(root).as_posix()
            try:
                body = _body(file)
                imports = {a.name for n in body if isinstance(n, ast.Import) for a in n.names}
                imports |= {n.module for n in body if isinstance(n, ast.ImportFrom) and not n.level}
                ok = _guards(body) or any(file.parent == root / VIA[m] and _guards(_body(root / VIA[m] / f"{m}.py"))
                                          for m in imports & VIA.keys())
            except (OSError, SyntaxError, ValueError) as e:
                bad.append(f"{name}: 読めない（{type(e).__name__}）")
                continue
            if not ok:
                bad.append(f"{name}: 置き場の確かめ（isolated.require）を読んでいない")
    return bad


def check_tree(root: Path) -> None:
    bad = unguarded(root)
    if bad:
        print("NG: 試験を始める前に止める\n" + "\n".join(f"  {b}" for b in bad), file=sys.stderr, flush=True)
        sys.exit(1)


# --- skip ----------------------------------------------------------------------------------------

SKIPPED = 77


def skip(reason: str) -> None:
    raise unittest.SkipTest(reason)


def run_case(load) -> int:
    """試験 1 件を流す。load() は試験の関数を返す（import もここで行う）。0=通った・77=skip。失敗の例外はそのまま出る。"""
    try:
        load()()
    except unittest.SkipTest as e:
        print(f"skip: {e}", flush=True)
        return SKIPPED
    except SystemExit as e:          # 試験の中の sys.exit(0) や sys.exit(77) を、通った・skip と読まない
        print(f"試験が SystemExit を投げた: {e.code!r}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        _stream.reconfigure(encoding="utf-8")
    check_tree(Path(__file__).resolve().parents[2])

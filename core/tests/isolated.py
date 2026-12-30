"""試験が実の置き場に書かないようにする確かめ。試験の側の 3 か所（core/tests・image-slide の tests・tests/）がここを読む。

どの run.sh も、自分で作った使い捨てのフォルダに目印のファイルを置き、その場所を QUICK_SLIDE_TEST_ROOT で渡す。TMPDIR と
置き場は全部その下に置く（tests/parallel.py の子と、試験が起こす子は、目印の変数を引き継ぐ）。目印が無い・外を指す置き場がある・
外から設定を足されるときは、直接起こされたとみなして何も書かないうちに止める。
unittest は import 中の SystemExit を失敗の 1 件にして続けるので、os._exit を使う。
"""
import os
import sys

ROOT_VAR, MARK = "QUICK_SLIDE_TEST_ROOT", ".quick-slide-test-root"
PLACES = ("TMPDIR", "QUICK_SLIDE_HOME", "SLIDE_CACHE", "IMAGE_SLIDE_CACHE")
CONFIGS = ("SLIDE_CONFIG", "HTML_SLIDE_CONFIG", "IMAGE_SLIDE_CONFIG")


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

"""試験の共通部品（一時フォルダ・偽物の起こし方）。"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.append(str(REPO / "core" / "tests"))
import isolated  # noqa: E402

isolated.require(run="bash tests/run.sh")
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

FAKES = REPO / "tests" / "fakes"

# 環境を一から作る試験でも引き継ぐ、Windows が子を起こすのに要る変数（無い機械では何も足さない）。
# SYSTEMROOT が無いと socket も codex の名前解決も失敗する（B6）。COMSPEC・PATHEXT は .cmd の包みを起こすのに要る
WINDOWS_BASE_VARS = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT")


def windows_base_env() -> dict[str, str]:
    return {name: os.environ[name] for name in WINDOWS_BASE_VARS if name in os.environ} if os.name == "nt" else {}


def runnable(script: Path) -> str:
    """偽物（`.py`）を、コマンドとして起こせる形で返す。

    Windows は `.py` を直接起こせない（`shutil.which` も `PATHEXT` に無いので見つけない）。同じ Python で走らせる
    `.cmd` の包みを一時フォルダに作って返す。cmd.exe は包みを OEM のコードページで読むので、その字で書く。
    偽物は `-X utf8` で起こす（本物の codex・claude と同じく、stdin・stdout を UTF-8 で読み書きする）。
    """
    if os.name != "nt":
        return str(script)
    cmd = Path(tempfile.mkdtemp(prefix="quick-slide-launch-")) / f"{script.stem}.cmd"
    cmd.write_text(f'@"{sys.executable}" -X utf8 "{script}" %*\r\n', encoding="oem", newline="")
    return str(cmd)


def temp_dir(testcase, prefix: str = "quick-slide-test-") -> Path:
    tmp = Path(tempfile.mkdtemp(prefix=prefix)).resolve()  # /var → /private/var（置き場は実パスで扱う）
    testcase.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
    return tmp

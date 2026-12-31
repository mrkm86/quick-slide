#!/usr/bin/env python3
"""html-slide の入口。中身は芯（core/slidecore/cli.py）。リンク越しに置かれていても、実体の隣の芯を読む。"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True   # 置いた場所（配る物の中・ほかの環境からのリンク先）に __pycache__ を残さない
CORE = Path(__file__).resolve().parents[3] / "core"
if not (CORE / "slidecore" / "cli.py").is_file():
    sys.exit(print(f"NG: 共通の芯が無い（{CORE}）。このスキルは、リポジトリを丸ごと置いて使う", file=sys.stderr) or 4)
sys.path.insert(0, str(CORE))
from slidecore import cli, oserrors  # noqa: E402

if __name__ == "__main__":
    oserrors.close_uncaught()
    sys.exit(oserrors.say_stopped(lambda: cli.run("html-slide")))

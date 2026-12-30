#!/usr/bin/env python3
"""motion-slide の入口。中身は芯（core/slidecore/cli.py）。リンク越しに置かれていても、実体の隣の芯を読む。

`video`（自動再生を動画にする）だけは、このスキルの video.py が受ける。
"""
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
    if sys.argv[1:2] == ["video"]:
        for _out in (sys.stdout, sys.stderr):
            _out.reconfigure(encoding="utf-8", newline="\n")
        sys.path.insert(1, str(Path(__file__).resolve().parent))
        import video
        sys.exit(oserrors.say_stopped(video.main, sys.argv[2:]))
    sys.exit(oserrors.say_stopped(lambda: cli.run("motion-slide")))

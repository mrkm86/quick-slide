#!/usr/bin/env python3
"""quick-slide の入口。中身は芯（core/slidecore/cli.py）で、3 つの描き方のどれでも同じ口。

動画（`video`）は motion-slide の video.py、画面（`screen`）は src/quick_slide/studio、open-slide の画面（`open-slide`）は
芯の open_slide_workspace.py、open-slide のデッキの書き出し（`export-open-slide`）は open_slide_export.py、
open-slide のデッキの検査（`open-slide-check`）は open_slide_check.py が受ける。
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True   # 置いた場所（配る物の中・ほかの環境からのリンク先）に __pycache__ を残さない
ROOT = Path(__file__).resolve().parents[3]
if not (ROOT / "core" / "slidecore" / "cli.py").is_file():
    sys.exit(print(f"NG: 共通の芯が無い（{ROOT / 'core'}）。このスキルは、リポジトリを丸ごと置いて使う", file=sys.stderr) or 4)
sys.path.insert(0, str(ROOT / "core"))
from slidecore import cli  # noqa: E402

if __name__ == "__main__":
    if sys.argv[1:2] == ["open-slide"]:
        for _out in (sys.stdout, sys.stderr):
            _out.reconfigure(encoding="utf-8", newline="\n")
        from slidecore import open_slide_workspace
        sys.exit(open_slide_workspace.main(sys.argv[2:]))
    if sys.argv[1:2] == ["open-slide-check"]:
        for _out in (sys.stdout, sys.stderr):
            _out.reconfigure(encoding="utf-8", newline="\n")
        from slidecore import open_slide_check
        sys.exit(open_slide_check.main(sys.argv[2:]))
    if sys.argv[1:2] == ["video"]:
        for _out in (sys.stdout, sys.stderr):
            _out.reconfigure(encoding="utf-8", newline="\n")
        sys.path.insert(1, str(ROOT / "skills" / "motion-slide" / "scripts"))
        import video
        sys.exit(video.main(sys.argv[2:]))
    if sys.argv[1:2] == ["screen"]:
        for _out in (sys.stdout, sys.stderr):
            _out.reconfigure(encoding="utf-8", newline="\n")
        sys.path.insert(1, str(ROOT / "src"))
        from quick_slide.studio.main import main
        sys.exit(main(sys.argv[2:]))
    if sys.argv[1:2] == ["export-open-slide"]:
        from slidecore import open_slide_export
        sys.exit(open_slide_export.main(sys.argv[2:]))
    sys.exit(cli.run("quick-slide"))

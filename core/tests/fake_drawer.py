#!/usr/bin/env python3
"""偽物の描き手（描くコマンドの形と、codex の形の両方）。呼ばれるたびに、PLAN に , で並べた振る舞いを順にする。

    PLAN      good（正常な絵）/ cut（途中で切れた JPEG）/ nothing（何も書かず 0）/ fail（何も書かず 1）/ good_fail（絵を書いて 1）
    PLAN_LOG  呼ばれた回数を数えるフォルダ（必須）
"""
import io
import json
import os
import pathlib
import sys


def main() -> int:
    from PIL import Image
    argv = sys.argv[1:]
    if argv[:2] == ["login", "status"]:
        print("Logged in using ChatGPT")
        return 0
    log = pathlib.Path(os.environ["PLAN_LOG"])
    log.mkdir(parents=True, exist_ok=True)
    n = len(list(log.iterdir()))
    (log / str(n)).write_text("", encoding="utf-8")
    plan = os.environ["PLAN"].split(",")
    act = plan[min(n, len(plan) - 1)]
    asked = sys.stdin.buffer.read()
    if argv[:1] == ["exec"]:
        folder = pathlib.Path(os.environ["CODEX_HOME"]) / "generated_images" / "one"
        folder.mkdir(parents=True, exist_ok=True)
        to = folder / "exec-1.png"
    else:
        to = pathlib.Path(json.loads(asked)["out"])
    drawn = io.BytesIO()
    Image.linear_gradient("L").resize((800, 450)).convert("RGB").save(drawn, "JPEG", quality=85)
    if act == "cut":
        to.write_bytes(drawn.getvalue()[:len(drawn.getvalue()) // 2])
    if act in ("good", "good_fail"):
        to.write_bytes(drawn.getvalue())
    return 1 if act in ("fail", "good_fail") else 0


# 候補の削除・退避・後片付けを失敗させる（入口の前に実行する。{core} は芯の場所）
STUCK = """
import errno, pathlib, shutil, sys
sys.path.insert(0, {core!r})
from slidecore import oscompat
_unlink, _replace, _rmtree = pathlib.Path.unlink, oscompat.replace, shutil.rmtree
def unlink(self, *a, **k):
    if ".try-" in str(self):
        raise PermissionError(errno.EACCES, "injected", str(self))
    return _unlink(self, *a, **k)
def replace(src, dst):
    if str(dst).endswith(".broken"):
        raise PermissionError(errno.EACCES, "injected", str(src))
    return _replace(src, dst)
def rmtree(path, *a, **k):
    if ".try-" not in str(path):
        return _rmtree(path, *a, **k)
pathlib.Path.unlink, oscompat.replace, shutil.rmtree = unlink, replace, rmtree
"""

# 候補の 1 回目の検査だけを失敗させる（{error} は投げる例外の式）
FLAKY = """
import errno
from PIL import Image
_open, _seen = Image.open, []
def open_(f, *a, **k):
    if ".try-" in str(f) and not _seen:
        _seen.append(f)
        raise {error}
    return _open(f, *a, **k)
Image.open = open_
"""
READ_ERRORS = ("OSError(errno.EIO, 'injected')", "ValueError('injected')")

if __name__ == "__main__":
    sys.exit(main())

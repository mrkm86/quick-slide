"""絵を描く手を選ぶ（docs/adr/0042）。芯の絵の枠（imagegen）は、ここで決まった手に注文を渡すだけ。

    codex      手元の Codex（ChatGPT のサブスク枠）を呼んで描く。既定
    hand       描かない。注文を資料の `.slide/orders/` に書き、描いた絵を `assets/gen/<ページ>-<枠>.png` に置いてもらう
    <コマンド>  その実行ファイルに注文の JSON（{text, shape, refs, out}）を標準入力で渡し、out に PNG を書かせる

環境変数 SLIDE_PAINTER か、設定の painter で選ぶ。どちらも無く、Codex の中で動いているときは hand になる
（Codex の中から別の Codex を起こさない。その場で絵を描ける道具で描いて、置けばよい）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import codex_run as X
from . import oscompat as OS
from . import places as PL
from .oserrors import describe

CODEX, HAND = "codex", "hand"


def inside_codex() -> bool:
    return any(os.environ.get(k) for k in ("CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_SANDBOX"))


def chosen(cfg: dict) -> str:
    return (os.environ.get("SLIDE_PAINTER") or str(cfg.get("painter") or "")).strip() or (HAND if inside_codex() else CODEX)


def order(root: Path, slot: dict, text: str, refs: list[Path], to: Path) -> Path:
    """描く注文を 1 枚の文書にする。資料から見た置き先を書く。"""
    f = PL.work(root) / "orders" / f"{slot['page']}-{slot['slot']}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    rel = to.relative_to(root).as_posix() if to.is_relative_to(root) else str(to)
    lines = [f"# {slot['page']} の {slot['slot']} の絵", "", f"- 形: {slot['shape']}", f"- 置く先: `{rel}`（PNG）",
             *(f"- 添える画像 {i}: `{p}`" for i, p in enumerate(refs, 1)), "", "## 描く指示（全文をそのまま渡す）", "", text, ""]
    f.write_text("\n".join(lines), encoding="utf-8")
    return f


def command(exe: str, text: str, refs: list[Path], to: Path, *, shape: str, timeout: int, should_stop=lambda: False) -> dict:
    """描くコマンドを 1 回呼ぶ。描けなければ CodexError（やり直しと後始末は、Codex のときと同じ道）。"""
    found = shutil.which(exe)
    if not found:
        raise X.CodexError("auth", f"絵を描くコマンドが見つからない: {exe}")
    started = time.monotonic()
    ask = json.dumps({"text": text, "shape": shape, "refs": [str(p) for p in refs], "out": str(to)}, ensure_ascii=False)
    with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as err:
        inp.write(ask.encode("utf-8"))
        inp.seek(0)
        try:
            p = OS.popen_group([found], stdin=inp, stdout=subprocess.DEVNULL, stderr=err)
        except OSError as e:
            raise X.CodexError("gen", describe(e, "起動できない", found, command=True))
        done = False
        try:
            while p.poll() is None:
                if should_stop():
                    raise X.CodexError("stopped", "止めた")
                if time.monotonic() - started > timeout:
                    raise X.CodexError("timeout", f"{timeout} 秒で終わらない")
                time.sleep(0.2)
            done = True
        finally:
            _, stuck = OS.stop_reported(p, done=done)
        if stuck:
            raise X.CodexError("gen", stuck)
        err.seek(0)
        said = err.read().decode("utf-8", "replace").strip().splitlines()
    if p.returncode or not to.is_file() or to.is_symlink():
        raise X.CodexError("gen", (said or ["絵のファイルができていない"])[-1][:200])
    X._verify_image(to)
    return {"seconds": round(time.monotonic() - started, 1)}

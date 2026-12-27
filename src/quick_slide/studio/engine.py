"""共通の芯への口。読む・直すは同じプロセスの中で、描く・検査するは子プロセスで（Chrome の待ちと進みの文を受けるため）。"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from ..childenv import child_env
from ..worker.proc import run_process

REPO = Path(__file__).resolve().parents[3]
CLI = REPO / "skills" / "quick-slide" / "scripts" / "slide.py"
sys.path.insert(0, str(REPO / "core"))

from slidecore import deckio, edit, layers, memos, modes, oscompat, painter, places, progress, tastes  # noqa: E402

__all__ = ["deckio", "edit", "layers", "memos", "modes", "oscompat", "painter", "places", "tastes", "Engine", "EngineFailed", "REPO"]
TIMEOUT = 1800


class EngineFailed(Exception):
    """描けなかった・検査できなかった。文は画面にそのまま出す。"""


class Engine:
    def __init__(self, say: Callable[[str], None], stop: threading.Event, hand: str) -> None:
        self.say, self.stop, self.hand = say, stop, hand
        self.drew: tuple = ()                              # 最後に描いた回: (資料, 出力の印, そのとき読んだ元のファイル)

    def env(self) -> dict[str, str]:
        return child_env(home=places.home(), extra={"SLIDE_PAINTER": self.hand})

    def run(self, *args: str) -> tuple[int, str]:
        """CLI を 1 回。(rc, 言い分)。進みの文は、出たそばから say へ。"""
        def line(t: str) -> None:
            if t.startswith(progress.MARK):
                self.say(t[len(progress.MARK):])

        r = run_process([sys.executable, str(CLI), *args], cwd=REPO, env=self.env(), timeout=TIMEOUT, stop=self.stop, on_line=line)
        if r.stopped:
            raise EngineFailed("止めた")
        if r.timed_out or r.launch_error or r.rc is None:
            raise EngineFailed("描く処理が終わらなかった")
        return r.rc, "\n".join(t for t in r.stderr_tail if not t.startswith(progress.MARK))

    def build(self, root: Path, *more: str) -> dict:
        """変わったページだけを描いて検査する。{errors, warnings, pages, drawn}。資料が読めない・道具が無いときは EngineFailed。"""
        before, read = stamp(root), sources(root)          # 描いている間に外で変わった分は、読んでいないものとして残す
        rc, said = self.run("build", str(root), "--here", "--progress", "--no-fill", *(more or ("--changed",)))
        if rc == 4 or stamp(root) in (0, before):          # 全部を描く回は、前の検査の結果を先に消す。無ければ、描けていない
            raise EngineFailed(next((t for t in said.splitlines() if t.startswith("NG:")), said.strip()[-200:] or "描けなかった").removeprefix("NG:").strip())
        self.drew = (root, stamp(root), read)
        return report(root)

    def fresh(self, root: Path) -> bool:
        """いまの出力と検査が、いまの元のファイルのものか。"""
        rows = sources(root)
        if self.drew[:2] == (root, stamp(root)):
            return self.drew[2] == rows
        return report(root)["began"] >= newest(rows)       # ほかの人が描いた回（描き始めたあとに変わった分は、読んでいないかもしれない）


def out_of(root: Path) -> Path:
    return places.here(root)[0]


def building(root: Path) -> bool:
    """いま、どこかの書き出し（画面や会話）がこの資料を描いているか。描く側が持つロックを、待たずに確かめる。"""
    try:
        fd = os.open(out_of(root) / ".build.lock", os.O_RDWR | getattr(os, "O_BINARY", 0))
    except OSError:
        return False
    try:
        if not oscompat.lock_nowait(fd):
            return True
        oscompat.unlock(fd)
        return False
    finally:
        os.close(fd)


def stamp(root: Path) -> int:
    f = out_of(root) / "deck-info.json"
    return f.stat().st_mtime_ns if f.is_file() else 0


def report(root: Path) -> dict:
    try:
        rep = json.loads((out_of(root) / "inspect.json").read_text(encoding="utf-8"))
        info = json.loads((out_of(root) / "deck-info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"pages": [], "errors": 0, "warnings": 0, "drawn": [], "scenes": [], "outputs": {}, "began": 0}
    return {**rep, "drawn": info.get("drawn", []), "scenes": info.get("scenes", []), "outputs": info.get("outputs", {}), "failed": info.get("failed", []), "began": info.get("began", 0)}


def sources(root: Path) -> tuple:
    """資料のもとのファイルの印（deck.json・pages・assets）。替わったら描き直す。"""
    rows = []
    for base, _dirs, files in os.walk(root):
        rel = Path(base).relative_to(root)
        _dirs[:] = sorted(d for d in _dirs if not d.startswith(".") and not (rel == Path(".") and d == "out"))
        for f in sorted(files):
            if f.startswith(".") or f.endswith(".tmp"):
                continue
            try:
                st = (Path(base) / f).stat()
            except OSError:
                continue
            rows.append(((rel / f).as_posix(), st.st_size, st.st_mtime_ns))
    return tuple(rows)


def newest(rows: tuple) -> int:
    return max((r[2] for r in rows), default=0)

"""試験が起こした Chrome が残らないことを確かめる道具（mac・Linux）。

数えるのも止めるのも、ここで起こした子の子孫と、この回だけの一時フォルダのパスをコマンドラインに含むプロセスだけ。
ほかの Chrome には触らない。
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

# この名前の始まりを持つ物は、Chrome のプロファイル（か、それを中に持つ作業フォルダ）
PROFILES = ("puppeteer_dev_", "quick-slide-chrome-", "qs-open-slide-export-")


def _table() -> list[dict]:
    out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,ppid=,stat=,command="], capture_output=True,
                         encoding="utf-8", errors="replace", timeout=30).stdout
    rows = (line.split(None, 3) for line in out.splitlines())
    return [{"pid": int(f[0]), "ppid": int(f[1]), "stat": f[2], "cmd": f[3]} for f in rows if len(f) == 4]


def process_table() -> list[tuple[int, int]]:
    """(PID, 親の PID) の並び（mac・Linux）。"""
    return [(r["pid"], r["ppid"]) for r in _table()]


def descendants(root: int, pairs: list[tuple[int, int]] | None = None) -> set[int]:
    """root の子と孫の PID（root は含まない。Windows は空）。"""
    if os.name == "nt":
        return set()
    pairs = process_table() if pairs is None else pairs
    found, todo = set(), [root]
    while todo:
        parent = todo.pop()
        for pid, ppid in pairs:
            if ppid == parent and pid not in found:
                found.add(pid)
                todo.append(pid)
    return found


def profiles_under(folder: Path) -> list[str]:
    """folder の下（入れ子も）に残っている Chrome のプロファイル。"""
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*")
                  if p.name.startswith(PROFILES) or p.name == "Local State"
                  or p.parent.name == "open-slide-check-profiles")


class Run:
    """1 回の実行。`root` はこの回だけの一時フォルダ（`t` が TMPDIR、`h` が QUICK_SLIDE_HOME）。"""

    def __init__(self, root: Path) -> None:
        self.root, self.proc, self.seen, self.chrome_seen = root, None, {}, False
        self._done = threading.Event()
        self._lock = threading.Lock()

    def env(self, base: dict | None = None, **extra: str) -> dict:
        env = dict(os.environ if base is None else base)
        # 置き場はこの回の root の下。子が試験の共通部品を読むので、その確かめ（core/tests/isolated.py）の形にそろえる
        env.update(TMPDIR=str(self.root / "t"), QUICK_SLIDE_HOME=str(self.root / "h"), SLIDE_CACHE=str(self.root / "c"),
                   IMAGE_SLIDE_CACHE=str(self.root / "i"), QUICK_SLIDE_TEST_ROOT=str(self.root),
                   PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", **extra)
        return env

    def alive(self) -> list[dict]:
        """いま生きている、この回のプロセス（ゾンビは除く）。"""
        rows = _table()
        with self._lock:
            ids = {pid for pid, cmd in self.seen.items() if any(r["pid"] == pid and r["cmd"] == cmd for r in rows)}
            if self.proc is not None and self.proc.poll() is None:
                ids.add(self.proc.pid)
            pairs = [(r["pid"], r["ppid"]) for r in rows]
            for pid in list(ids):
                ids |= descendants(pid, pairs)
            found = [r for r in rows if (r["pid"] in ids or str(self.root) in r["cmd"]) and not r["stat"].startswith("Z")]
            for r in found:
                self.seen[r["pid"]] = r["cmd"]
                self.chrome_seen = self.chrome_seen or self._is_chrome(r["cmd"])
        return found

    def _is_chrome(self, cmd: str) -> bool:
        """この回のプロファイルで起きている Chrome か。"""
        return "--user-data-dir=" in cmd and str(self.root) in cmd

    def _watch(self) -> None:
        while not self._done.wait(0.05):
            self.alive()

    def start(self, argv: list[str], env: dict) -> None:
        def defaults() -> None:          # 試験が裏で流されると信号の無視を引き継ぐので、戻して起こす
            for name in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
                signal.signal(name, signal.SIG_DFL)

        with open(self.root / "out.log", "wb") as log:
            self.proc = subprocess.Popen([str(a) for a in argv], env=env, stdin=subprocess.DEVNULL, stdout=log,
                                         stderr=subprocess.STDOUT, start_new_session=True, preexec_fn=defaults)
        threading.Thread(target=self._watch, daemon=True).start()

    def said(self) -> str:
        return (self.root / "out.log").read_text(encoding="utf-8", errors="replace")[-3000:]

    def until(self, what: str, probe, seconds: float = 60.0) -> None:
        deadline = time.monotonic() + seconds
        while not probe():
            if self.proc.poll() is not None or time.monotonic() > deadline:
                raise AssertionError(f"{what}にならない（rc={self.proc.poll()}）\n{self.said()}")
            time.sleep(0.05)

    def chrome_up(self) -> bool:
        return any(self._is_chrome(r["cmd"]) for r in self.alive())

    def finish(self, seconds: float = 120.0, settle: float = 15.0, *, chrome: bool = True,
               left_ok: tuple[str, ...] = ()) -> int:
        """子が終わるのを待ち、何も残らないことを確かめて、終了コードを返す。

        chrome=True は、この回の Chrome が起きたことも確かめる。TMPDIR は空であること（left_ok に始まりを挙げた物は除く）。
        QUICK_SLIDE_HOME の下は、プロファイルが無いこと。
        """
        rc = self.proc.wait(timeout=seconds)
        deadline = time.monotonic() + settle
        while (left := self.alive()) and time.monotonic() < deadline:
            time.sleep(0.1)
        if chrome and not self.chrome_seen:
            raise AssertionError(f"Chrome が起きていない（rc={rc}）\n{self.said()}")
        if left:
            raise AssertionError("プロセスが残った:\n" + "\n".join(r["cmd"][:200] for r in left) + f"\n{self.said()}")
        folders = [f"t/{p.name}" for p in (self.root / "t").iterdir() if not p.name.startswith(left_ok or ("\0",))]
        folders += [f"h/{p}" for p in profiles_under(self.root / "h")]
        if folders:
            raise AssertionError(f"一時フォルダが残った: {folders}\n{self.said()}")
        return rc

    def _sweep(self) -> None:
        """後始末。この回のパスを持つものだけを止める。"""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            rows = [r for r in _table() if str(self.root) in r["cmd"] and not r["stat"].startswith("Z")]
            if not rows:
                break
            for r in rows:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(r["pid"], signal.SIGKILL)
            time.sleep(0.2)


@contextlib.contextmanager
def run():
    root = Path(tempfile.mkdtemp(prefix="q", dir="/tmp")).resolve()
    for name in ("t", "h", "c", "i"):
        (root / name).mkdir()
    (root / ".quick-slide-test-root").write_text("", encoding="utf-8")
    r = Run(root)
    try:
        yield r
    finally:
        r._done.set()
        if r.proc is not None and r.proc.poll() is None:
            r.proc.kill()                      # この回に起こした子
            r.proc.wait()
        r._sweep()
        shutil.rmtree(root, ignore_errors=True)

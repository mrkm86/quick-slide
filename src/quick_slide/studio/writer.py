"""文を書く手。`claude`・`codex`（どちらもサブスクのログインだけ。道具は持たせない）か、差し替えたコマンド。

コマンドは、標準入力で指示文を受け、標準出力に JSON を 1 つ返す実行ファイル。`none` なら書かせず、画面のボタンと、戻す・書き出すなどの操作だけを受ける。
"""

from __future__ import annotations

import shutil
import tempfile
import threading
from pathlib import Path

from ..childenv import child_env
from ..worker.proc import run_process
from ..writer import backends as B
from .engine import places

TIMEOUT = 420
TRIES = 2


class WriterFailed(Exception):
    """書けなかった。文は画面にそのまま出す。stops なら、ほかのページを頼んでも同じ（ログイン・利用枠・止めた・道具が無い）。"""

    def __init__(self, message: str, stops: bool = True) -> None:
        super().__init__(message)
        self.stops = stops


class Writer:
    def __init__(self, choice: str, stop: threading.Event) -> None:
        self.choice, self.stop = choice or "auto", stop

    def env(self) -> dict[str, str]:
        return child_env(home=places.home())

    def name(self) -> str:
        """画面に出す名前。使えなければ空。"""
        try:
            kind, exe = self._pick()
        except WriterFailed:
            return ""
        return {"claude": "Claude Code", "codex": "Codex"}.get(kind, Path(exe).name)

    def _pick(self) -> tuple[str, str]:
        if self.choice == "none":
            raise WriterFailed("文を考える手（claude か codex）を使わない設定になっている。画面の「文字を書き換える」か、会話しているエージェントに頼む")
        path = self.env().get("PATH")
        if self.choice not in ("auto", *B.BACKENDS):
            exe = shutil.which(self.choice, path=path)
            if not exe:
                raise WriterFailed(f"文を書くコマンドが見つからない: {self.choice}")
            return "command", exe
        have = {n: shutil.which(n, path=path) for n in B.BACKENDS}
        try:
            kind, _ = B.choose_backend(self.choice, None, have)
        except B.WriterFailed as e:
            raise WriterFailed(e.message) from None
        return kind, str(have[kind])

    def ask(self, prompt: str) -> dict:
        """1 回書かせて、JSON のオブジェクトを返す。形が崩れていたら、もう 1 度だけ頼む。"""
        kind, exe = self._pick()
        for n in range(TRIES):
            with tempfile.TemporaryDirectory(prefix="slide-writer-", ignore_cleanup_errors=True) as d:
                try:
                    if kind == "command":
                        r = run_process([exe], cwd=Path(d), env=self.env(), timeout=TIMEOUT, stop=self.stop, stdin_text=prompt)
                        if r.stopped:
                            raise B.WriterFailed("stopped", "止めた")
                        if not r.ok:
                            raise B.WriterFailed("failed", f"文を書くコマンドが失敗した: {(r.stderr_tail or ['理由なし'])[-1][:200]}")
                        return B.extract_json(r.stdout)
                    return B.ask(kind, exe, prompt, job_dir=Path(d) / "job", env=self.env(), timeout=TIMEOUT, stop=self.stop, no_tools=True)
                except B.WriterFailed as e:
                    if e.kind != "format" or n + 1 == TRIES:
                        raise WriterFailed(e.message, e.kind in ("auth", "rate", "missing", "stopped")) from None
        raise AssertionError

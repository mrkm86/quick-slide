"""OS の差（mac・Linux と Windows）を吸収する 1 か所。標準ライブラリだけで書く。

正本はこの 1 つ。画面（`src/quick_slide/oscompat.py`）と 3 つの描き方は、みなこれを読む（ADR 0040）。

| やること | mac・Linux | Windows |
|---|---|---|
| 二重起動のロック | `fcntl.flock` | `msvcrt.locking`（先頭の 1 バイト） |
| PID が生きているか | `os.kill(pid, 0)` | `OpenProcess` ＋ `GetExitCodeProcess`（`os.kill(pid, 0)` は CTRL_C_EVENT になる） |
| 子を自分の組で起こす | `start_new_session=True` | `CREATE_NEW_PROCESS_GROUP`・`CREATE_NO_WINDOW` |
| 後から同じプロセスかを確かめて組を止める | 開始時刻（`/proc`・`ps`）と組の番号 | 調べられないので止めない |
| 子を孫ごと止める | 組に SIGTERM → 待つ → SIGKILL | 起こした直後に入れた Job Object を止める（入れられなければ `taskkill /T /F`） |
| 組が空になるまで止める（`stop_group`） | 組を見て SIGTERM → SIGKILL | Job Object を止める |
| フォルダへのリンク（`link_entry`） | symlink | junction（ファイルは写し） |
| 終わった子の後始末 | 何もしない | Job Object を閉じる（`end_group`） |
| 待ち受けの口を自分だけにする | `SO_REUSEADDR`（TIME_WAIT の口を使い直すだけ） | `SO_REUSEADDR` を使わず `SO_EXCLUSIVEADDRUSE` |
| 日本語の字体ファイル | 游ゴシックは PowerPoint for Mac 同梱、ほかはヒラギノ | `%WINDIR%\\Fonts` の游ゴシック・メイリオ・BIZ UDゴシック |
| 台本のパスが URL か | スキーム（`https:` など）で始まるか | 同じ。ただしドライブ文字（`C:\\`・`C:/`）は URL でない |
| ファイルを置き換える | `os.replace` | `os.replace`。ほかのプロセスが一瞬つかんでいて断られたら、少し待って再試行する |

Windows で孫ごと止めるのに Job Object を使うのは、`codex.cmd` のような包みが cmd.exe → node → codex.exe と
段を重ねるため。`taskkill /T` は親子の記録をたどるので、cmd.exe が先に終わると下の段にたどり着けない。
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from . import oserrors

WINDOWS = os.name == "nt"

if WINDOWS:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    _k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _k32.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                                               ctypes.POINTER(wintypes.DWORD))

    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _STILL_ACTIVE = 259
    _ERROR_ACCESS_DENIED = 5
    _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000

    class _BasicAccounting(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                    ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                    ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

    class _BasicLimit(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimit), ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
else:
    import fcntl


# --- 二重起動のロック ------------------------------------------------------------------

def lock_nowait(fd: int) -> bool:
    """開いたファイルに排他ロックを掛ける。ほかが持っていれば待たずに False。プロセスが終われば OS が外す。"""
    try:
        if WINDOWS:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def unlock(fd: int) -> None:
    if WINDOWS:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


# --- ファイルを置き換える ------------------------------------------------------------------------

# Windows でほかのプロセスが一瞬つかんでいて断られたときの待ち（秒）。合わせて 3 秒ほど
_REPLACE_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.5)


def replace(src: "str | os.PathLike[str]", dst: "str | os.PathLike[str]") -> None:
    """`os.replace` と同じ（同じボリュームの中で、置き換えは一度に起きる）。

    Windows では、できたばかりのファイルをウイルス対策や検索の索引づけが一瞬開いていると、`PermissionError`
    （WinError 5・32）で断られる。そのときは少し待って試し直す（C2）。mac・Linux は 1 回だけ呼ぶ。
    """
    for wait in (_REPLACE_WAITS if WINDOWS else ()):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(src, dst)


class RenameUnsupported(OSError):
    """置き換えない rename が、この OS かファイルシステムで使えない。"""


def rename_new(src: "str | os.PathLike[str]", dst: "str | os.PathLike[str]") -> None:
    """dst が無いときだけ名前を付け替える（空のフォルダも置き換えない）。あれば FileExistsError。
    使えなければ RenameUnsupported（置き換えうる普通の rename には落とさない）。

    mac は `renamex_np` の RENAME_EXCL、Linux は `renameat2` の RENAME_NOREPLACE。Windows の `os.rename` は
    もともと置き換えない（一瞬つかまれて断られたら、dst が無い間は待って試し直す）。
    """
    if WINDOWS:
        for wait in _REPLACE_WAITS:
            try:
                os.rename(src, dst)
                return
            except PermissionError:
                if os.path.lexists(dst):
                    break
                time.sleep(wait)
        os.rename(src, dst)
        return
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    a, b = os.fsencode(src), os.fsencode(dst)
    try:
        if sys.platform == "darwin":
            call = libc.renamex_np
            call.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
            args: tuple = (a, b, 0x00000004)                  # RENAME_EXCL（<sys/stdio.h>）
        else:
            call = libc.renameat2
            call.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
            args = (-100, a, -100, b, 1)                      # AT_FDCWD・RENAME_NOREPLACE
    except AttributeError:
        raise RenameUnsupported(errno.ENOSYS, "置き換えない rename がありません")
    if call(*args) == 0:
        return
    code = ctypes.get_errno()
    if code in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP):
        raise RenameUnsupported(code, os.strerror(code))
    raise OSError(code, os.strerror(code), os.fspath(dst))


def unlink(path: "str | os.PathLike[str]") -> None:
    """あれば消す。Windows では、読まれている最中のファイルは消せない（WinError 32）ので、`replace` と同じだけ待って試し直す。
    画面は、描き直しの間も前の検査の結果を読んでいる。"""
    for wait in (_REPLACE_WAITS if WINDOWS else ()):
        try:
            os.unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            time.sleep(wait)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)


# --- 台本のパスが URL か ----------------------------------------------------------------------

def looks_like_url(text: str) -> bool:
    """`https:`・`data:`・`file:` などのスキームで始まるか。スキームは 2 文字以上に限る（1 文字だと Windows の
    ドライブ文字の `C:\\…`・`C:/…` も URL と読み、台本の絶対パスを断ってしまう。N21）。"""
    return re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]+:", text) is not None


# --- 日本語の字体ファイル ------------------------------------------------------------------------

_MAC_YU_GOTHIC = Path("/Applications/Microsoft PowerPoint.app/Contents/Resources/DFonts")
_MAC_FONTS = Path("/System/Library/Fonts")


def _windows_fonts() -> Path:
    return Path(os.environ.get("WINDIR") or r"C:\Windows") / "Fonts"


def yu_gothic_files() -> dict[str, str]:
    """游ゴシックの regular・bold（プレゼンが文字の幅を測る字体）。mac は PowerPoint for Mac 同梱、Windows は OS の字体。"""
    base = _windows_fonts() if WINDOWS else _MAC_YU_GOTHIC
    return {"regular": str(base / "YuGothR.ttc"), "bold": str(base / "YuGothB.ttc")}


def japanese_fonts(weight: str) -> tuple[str, ...]:
    """日本語を描ける字体ファイルの候補。先頭から、あるものを使う。`weight` は "bold" か "regular"。"""
    first = yu_gothic_files()[weight]
    if WINDOWS:
        names = ("meiryob.ttc", "BIZ-UDGothicB.ttc") if weight == "bold" else ("meiryo.ttc", "BIZ-UDGothicR.ttc")
        return (first, *(str(_windows_fonts() / n) for n in names))
    names = ("ヒラギノ角ゴシック W6.ttc", "Hiragino Sans GB.ttc") if weight == "bold" else ("ヒラギノ角ゴシック W3.ttc",)
    return (first, *(str(_MAC_FONTS / n) for n in names))


# --- 待ち受けの口 ------------------------------------------------------------------------------

# `socketserver` の `allow_reuse_address` に渡す値。mac・Linux の SO_REUSEADDR は TIME_WAIT の口を使い直すだけで、
# ほかが待ち受けている口は取れない。Windows の SO_REUSEADDR は待ち受け中の口も横取りできてしまうので使わない
REUSE_ADDRESS = not WINDOWS


def bind_exclusively(sock: socket.socket) -> None:
    """bind の前に呼ぶ。Windows では SO_EXCLUSIVEADDRUSE を付け、ほかが使っている口への bind を失敗させる
    （付けないと、ほかのアプリが待ち受けている口に重ねて bind できてしまう）。mac・Linux は何もしない。"""
    if WINDOWS:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)


# --- PID ---------------------------------------------------------------------------------

def pid_alive(pid: int) -> bool:
    """その PID のプロセスがまだ終わっていないか。ほかの利用者のプロセスで調べられなければ、生きているとみなす。"""
    if pid <= 0:
        return False
    if WINDOWS:
        handle = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
        try:
            code = wintypes.DWORD()
            if not _k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == _STILL_ACTIVE
        finally:
            _k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# --- 後から（別の命令から）同じプロセスかを確かめて止める --------------------------------------------

def process_start(pid: int) -> str | None:
    """OS が持つそのプロセスの開始時刻（同じ PID の別のプロセスと見分ける）。分からなければ None。
    Windows は調べない（止めない側に倒す）。"""
    if pid <= 0 or WINDOWS:
        return None
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
        return f"{boot}:{stat.rsplit(')', 1)[1].split()[19]}"
    except (OSError, IndexError):
        if Path("/proc/self/stat").exists():
            return None
    try:
        r = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(pid)], stdin=subprocess.DEVNULL, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=10, env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    except (OSError, subprocess.SubprocessError):
        return None
    text = " ".join(r.stdout.split())
    return text if r.returncode == 0 and text else None


def process_group(pid: int) -> int | None:
    """そのプロセスの組の番号。分からなければ（Windows も）None。"""
    if pid <= 0 or WINDOWS:
        return None
    try:
        return os.getpgid(pid)
    except OSError:
        return None


def group_alive(pgid: int) -> bool:
    """組にプロセスが残っているか。Windows は組で調べられないので False。"""
    if pgid <= 1 or WINDOWS:
        return False
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def group_members(pgid: int) -> list[tuple[int, str]] | None:
    """組に残っている（終わっていない）プロセスの (PID, コマンドライン)。調べられなければ（Windows も）None。"""
    if pgid <= 1 or WINDOWS:
        return None
    found: list[tuple[int, str]] = []
    if Path("/proc/self/stat").exists():
        for entry in Path("/proc").glob("[0-9]*"):
            try:
                fields = (entry / "stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()
                if fields[0] == "Z" or int(fields[2]) != pgid:
                    continue
                cmd = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except (OSError, IndexError, ValueError):
                continue
            found.append((int(entry.name), cmd))
        return found
    try:       # mac の ps は、UTF-8 でないロケールだと日本語のパスを別の字にして出す
        r = subprocess.run(["/bin/ps", "-A", "-ww", "-o", "pid=,pgid=,stat=,command="], stdin=subprocess.DEVNULL,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=10,
                           env={**os.environ, "LC_ALL": "en_US.UTF-8"})
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    for line in r.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[1] == str(pgid) and not parts[2].startswith("Z"):
            found.append((int(parts[0]), parts[3]))
    return found


def signal_group(pgid: int, *, force: bool = False) -> None:
    """記録してある組に、終了を頼む（force は強制）。自分の組と 1 以下には送らない。Windows は何もしない。"""
    if WINDOWS or pgid <= 1 or pgid == os.getpgrp():
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL if force else signal.SIGTERM)


# --- 子を組で起こし、孫ごと止める ------------------------------------------------------------

def group_kwargs() -> dict[str, Any]:
    """`subprocess.Popen` に足す引数: 子を自分の組で起こす（端末の Ctrl+C を受けない・Windows では窓を出さない）。

    常駐のサーバのように、起こした側が終わっても生き残らせる子はこれだけで起こす（`popen_group` は使わない）。
    """
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def popen_group(cmd: list[str], **kwargs: Any) -> subprocess.Popen:
    """子を自分の組で起こし、あとで `kill_group` で孫ごと止められるようにする。

    Windows では起こした直後に Job Object へ入れる（その後に子が起こす孫も同じ Job に入る）。Job は閉じると中を
    全部止める作りにしてあるので、起こした側が落ちても孫が残らない。
    """
    proc = subprocess.Popen(cmd, **kwargs, **group_kwargs())
    if WINDOWS:
        proc._oscompat_job = _job_for(proc)  # type: ignore[attr-defined]
    return proc


def kill_group(proc: subprocess.Popen, *, grace: float = 5.0) -> None:
    """子を孫ごと止める。mac・Linux は組に SIGTERM を送って `grace` 秒待ち、残っていれば SIGKILL。子が先に
    終わっていても、組に残った孫（出力の口を握ったままのもの）を止める。

    Windows は Job の中が全部終わるまで待つ（`TerminateJobObject` は止めるのを頼むだけで、終わりを待たない）。
    子の `.cmd` の包み（cmd.exe）が終わっても、孫がまだファイルを握っていると、すぐあとのフォルダの削除が通らない。
    """
    if WINDOWS:
        job = getattr(proc, "_oscompat_job", None)
        if job:
            _k32.TerminateJobObject(job, 1)
            deadline = time.monotonic() + grace
            while _job_active(job) and time.monotonic() < deadline:
                time.sleep(0.05)
            end_group(proc)
        else:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **group_kwargs())
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            proc.kill()
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(timeout=grace)
            return
        except subprocess.TimeoutExpired:
            continue


def end_group(proc: subprocess.Popen) -> None:
    """子が終わったあとの後始末。Windows は Job Object を閉じる（残っていた孫も止まる）。mac・Linux は何もしない。

    `popen_group` で起こした子は、終わったら必ず呼ぶ（呼ばないと、常駐のサーバで Job の握りが溜まる）。
    """
    job = getattr(proc, "_oscompat_job", None)
    if job:
        proc._oscompat_job = None  # type: ignore[attr-defined]
        _k32.CloseHandle(job)


def stop_group(proc: subprocess.Popen, *, grace: float = 5.0) -> bool:
    """子の組が空になるまで見て止める。止められたら True。`popen_group` で起こした子に使う。

    `kill_group` は子が先に終わると戻るので、SIGTERM を無視する孫が組に残る。こちらは組そのものを見る。
    空と分かったあとは、シグナルを送らない（番号が使い回されうる）。Windows は `kill_group`（Job ごと止める）。
    組に残りがある間、その番号は新しいプロセスの PID にならない。だから、子を回収した後に同じ番号のプロセスが居れば、
    自分の組はもう空で、いまの組は別物。合図を送る前に毎回確かめる（残る限界は docs/adr/0068）。
    """
    if WINDOWS:
        kill_group(proc, grace=grace)
        end_group(proc)
        return proc.poll() is not None

    def alive() -> bool:
        proc.poll()                       # 終わった子を回収する（ゾンビは組に数えられる）
        if not group_alive(proc.pid):     # mac がゾンビだけの組に返す PermissionError は「居る」。回収を待って見直す
            return False
        if proc.returncode is None:       # 回収していない間は、番号は自分の子のもの
            return True
        try:
            os.kill(proc.pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        return False                      # 回収した番号を、別のプロセスが使っている

    for force in (False, True):
        if not alive():
            return True
        signal_group(proc.pid, force=force)
        end = time.monotonic() + grace
        while time.monotonic() < end:
            if not alive():
                return True
            time.sleep(0.05)
    return not alive()


class StopFailed(RuntimeError):
    """起こした子の組を止められなかった。"""


STOPPED, FAILED, UNVERIFIED = "stopped", "failed", "unverified"


def stop_own(proc: subprocess.Popen, *, grace: float = 5.0) -> tuple[str, str]:
    """`stop_group` して後始末する。(状態, 理由) を返す。

    - `STOPPED`: 止まった（理由は ""）
    - `FAILED`: `stop_group` が False か例外
    - `UNVERIFIED`: Windows で Job を作れておらず、子が終わっている。残った孫があるか分からないが、何も送らない
      （`taskkill` は PID で止めるので、使い回された番号の、ほかのプロセスに当たりうる）

    Job は閉じると中を全部止めるので、持っていた Job を閉じた後は `STOPPED`。
    """
    try:
        if WINDOWS:
            if getattr(proc, "_oscompat_job", None):
                proc._oscompat_had_job = True          # type: ignore[attr-defined]  # stop_group は中で Job を閉じる
            elif proc.poll() is not None:
                if getattr(proc, "_oscompat_had_job", False):
                    return STOPPED, ""
                return UNVERIFIED, f"起こした子の組が止まったか確認できない（PID {proc.pid}・Job を作れていない）"
        if stop_group(proc, grace=grace):
            return STOPPED, ""
        return FAILED, f"起こした子の組を止められなかった（PID {proc.pid}）"
    except Exception as e:          # noqa: BLE001 - 失敗は呼び側が伝える
        # OS の英語の文と番号は出さない（oserrors）。ほかの例外は、入口（cli）と同じく型と文
        why = oserrors.reason(e) if isinstance(e, OSError) else f"{type(e).__name__}: {e}"
        return FAILED, f"起こした子の組を止められなかった（PID {proc.pid}）: {why}"
    finally:
        end_group(proc)


@contextlib.contextmanager
def hold_signals() -> Iterator[None]:
    """停止中は合図を保留する。停止の途中で例外になると、残りの後始末が飛ぶ（docs/adr/0068）。

    この中で届いた SIGINT・SIGTERM・SIGHUP は記録だけして、抜けるときに扱いを戻してから 1 つ送り直す（SIGTERM・SIGHUP を
    SIGINT より先に）。無視している合図と、Python の外で差された処理（`getsignal` が None）には触らない。メインスレッドで
    なければ何もしない（合図の例外はメインスレッドにしか出ない）。
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    order = [s for s in (getattr(signal, n, None) for n in ("SIGTERM", "SIGHUP", "SIGINT")) if s is not None]
    got: list[int] = []
    old: dict[int, Any] = {}

    def note(signum: int, frame: Any) -> None:
        got.append(signum)

    try:
        for sig in reversed(order):          # Ctrl+C から先に保留する
            handler = signal.getsignal(sig)
            if handler is not None and handler != signal.SIG_IGN:
                old[sig] = handler
                signal.signal(sig, note)
        yield
    finally:
        rest, error = list(old.items()), None
        while rest:
            try:
                signal.signal(*rest[0])
                rest.pop(0)
            except BaseException as e:          # signal.signal は、差し替える前に、届いていた合図の処理を走らせる
                error = error or e              # 全部戻して、保留した合図を送り直してから出す
        try:
            for sig in order:
                if sig in got:
                    signal.raise_signal(sig)     # Windows の os.kill(自分) は強制終了になる
                    break
        except KeyboardInterrupt:
            if isinstance(error, SystemExit):     # 終了の指示を、Ctrl+C で上書きしない
                raise error
            raise
        if error:
            raise error


def stop_reported(proc: subprocess.Popen, *, done: bool, grace: float = 5.0) -> tuple[bool, str]:
    """合図を保留して `stop_own` し、止まったと扱えなければ stderr に書く。(止まったと扱えるか, 失敗の理由) を返す。

    子を起こした側の後始末はこれを通す。子が正常に終わっていても呼ぶ（組に孫が残りうる）。done は子が正常に終わったか。
    「確認できない」は、done なら止まったと扱う。理由は `FAILED` のときだけ入る。呼び側は、進行中の例外が無ければ
    自分の形の例外にする（`with` を抜けた後に送り出せば、進行中の例外があるときはそれが残る）。
    """
    with hold_signals():
        state, why = stop_own(proc, grace=grace)
        ok = state == STOPPED or (state == UNVERIFIED and done)
        if not ok:
            with contextlib.suppress(OSError, ValueError):     # 書けなくても、進行中の例外を上書きしない
                print(f"NG: {why}", file=sys.stderr, flush=True)
    return ok, why if state == FAILED else ""


def run_group(cmd: list[str], *, timeout: float | None = None, grace: float = 5.0, **kwargs: Any) -> subprocess.CompletedProcess:
    """`subprocess.run` と同じ。ただし子を自分の組で起こし、時間切れ・例外（中断・停止）では SIGKILL の前に組へ
    SIGTERM を送って `grace` 秒待つ（子の node が、起こした Chrome を閉じる暇を作る・docs/adr/0068）。

    組を分けた子には端末の合図が届かない。呼ぶ側が SIGTERM・SIGHUP で黙って落ちないようにする（`exit_on_stop`）。
    戻る前に組を空にする（子が外から止められて、孫だけが残ったときも。空の組には合図を送らない）。
    空にできなければ `StopFailed`。時間切れや中断の例外が出ているときは、その例外を残して stderr に書くだけにする。
    止まったか確認できない（`stop_own`）ときは、正常に終わっていれば成功、例外が出ていれば stderr に書く。
    stdin は省けば閉じる（Windows では、どれか 1 つを指定しないと出力の口が子に渡らない）。
    """
    if kwargs.pop("capture_output", False):
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    try:
        proc = popen_group(cmd, **kwargs)          # with にしない。生きている子が残ると、抜ける所の wait() で固まる
    except OSError as e:
        e.launch = True                            # 起こせなかった失敗だけ。文は入口の describe が作る
        raise
    done = False
    try:
        out, err = proc.communicate(timeout=timeout)
        done = True
    finally:
        with hold_signals():        # 口を閉じ終わるまで保留する
            # 正常に終わった子の「確認できない」は成功（Job を作れない Windows で、毎回失敗にしない）
            ok, failed = stop_reported(proc, done=done, grace=grace)
            if ok:
                with proc:          # 口を閉じて回収する。止まっていないかもしれないときは、読み取り中の口で固まりうる
                    pass
    if failed:
        raise StopFailed(failed)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def exit_on_stop(*, always: tuple[str, ...] = ()) -> Callable[[], None]:
    """SIGTERM・SIGHUP（端末を閉じた）を SystemExit にして、finally（起こした子の組を止める）を通す。戻り値で元に戻す。

    差すのは、扱いが既定のとき（と `always` に挙げた合図）だけ。nohup の無視や、呼ぶ側の処理は変えない。
    2 度目の合図は、後片付けに割り込ませない。メインスレッドでなければ何もしない。
    """
    if threading.current_thread() is not threading.main_thread():
        return lambda: None
    fired: list[int] = []

    def stop(signum: int, frame: Any) -> None:
        if not fired:
            fired.append(signum)
            sys.exit(128 + signum)

    old = {}
    for name in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, name, None)          # Windows に SIGHUP は無い
        if sig is None:
            continue
        handler = signal.getsignal(sig)          # None は Python の外で差された処理。戻せないので上書きしない
        if handler is not None and (name in always or handler == signal.SIG_DFL):
            old[sig] = signal.signal(sig, stop)

    def restore() -> None:
        for sig, handler in old.items():
            signal.signal(sig, handler)

    return restore


def link_entry(src: Path, dst: Path) -> None:
    """src を指すリンクを dst に作る。Windows は、フォルダは junction（権限が要らない）、ファイルは写し。"""
    if not WINDOWS:
        os.symlink(src, dst)
    elif src.is_dir():
        import _winapi
        _winapi.CreateJunction(str(src), str(dst))
    else:
        shutil.copyfile(src, dst)


def _job_active(job: int) -> int:
    """Job の中でまだ動いているプロセスの数（読めなければ 0 として待たない）。"""
    info = _BasicAccounting()
    if not _k32.QueryInformationJobObject(job, _JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION, ctypes.byref(info),
                                          ctypes.sizeof(info), None):
        return 0
    return info.ActiveProcesses


def _job_for(proc: subprocess.Popen) -> int | None:
    """閉じると中を全部止める Job Object を作り、子を入れる。入れられなければ None（止めるときは taskkill に頼る）。"""
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _ExtendedLimit()
    info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = (_k32.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                       ctypes.sizeof(info))
          and _k32.AssignProcessToJobObject(job, int(proc._handle)))  # type: ignore[attr-defined]
    if not ok:
        _k32.CloseHandle(job)
        return None
    return job

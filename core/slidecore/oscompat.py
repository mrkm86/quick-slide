"""OS の差（mac・Linux と Windows）を吸収する 1 か所。標準ライブラリだけで書く。

正本はこの 1 つ。画面（`src/quick_slide/oscompat.py`）と 3 つの描き方は、みなこれを読む（ADR 0040）。

| やること | mac・Linux | Windows |
|---|---|---|
| 二重起動のロック | `fcntl.flock` | `msvcrt.locking`（先頭の 1 バイト） |
| PID が生きているか | `os.kill(pid, 0)` | `OpenProcess` ＋ `GetExitCodeProcess`（`os.kill(pid, 0)` は CTRL_C_EVENT になる） |
| 子を自分の組で起こす | `start_new_session=True` | `CREATE_NEW_PROCESS_GROUP`・`CREATE_NO_WINDOW` |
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
import os
import re
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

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
    """
    if WINDOWS:
        kill_group(proc, grace=grace)
        end_group(proc)
        return proc.poll() is not None

    def alive() -> bool:
        proc.poll()                       # 終わった子を回収する（ゾンビは組に数えられる）
        try:
            os.killpg(proc.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:           # mac は、ゾンビだけの組にこれを返すことがある。回収されるのを待って見直す
            return True
        return True

    for sig in (signal.SIGTERM, signal.SIGKILL):
        if not alive():
            return True
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, sig)
        end = time.monotonic() + grace
        while time.monotonic() < end:
            if not alive():
                return True
            time.sleep(0.05)
    return not alive()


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

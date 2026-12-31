"""OS の失敗（OSError）を、利用者に見せる日本語の 1 行にする。OS の英語の文と番号は出さない。

分類は `_classify` の 1 か所。OSError には通信や時間切れの例外も入る（番号が OS の errno と別の体系のものもある）
ので、errno の表を引くより先に、例外の型で分ける。
"""

from __future__ import annotations

import contextlib
import errno
import os
import select
import shutil
import socket
import sys
import urllib.error
from pathlib import Path

try:
    from ssl import SSLError
except ImportError:                              # ssl の無い Python では、その例外も起きない
    SSLError = ()


def _codes(*names: str) -> frozenset:
    return frozenset(getattr(errno, n) for n in names if hasattr(errno, n))


_PERMISSION = ("権限がない", "フォルダとファイルの権限を直してから、もう一度実行してください")
_FULL = ("空き容量が足りない", "空きを作ってから、もう一度実行してください")
_NETWORK = ("通信できない", "通信の状態を確かめて、もう一度実行してください")
_TIMEOUT = ("時間切れ", "しばらく待ってから、もう一度実行してください")
_REASONS = {
    errno.EACCES: _PERMISSION,
    errno.EPERM: _PERMISSION,
    errno.EROFS: ("読み取り専用の場所", "書き込める場所を指してください"),
    errno.ENOSPC: _FULL,
    getattr(errno, "EDQUOT", errno.ENOSPC): _FULL,
    errno.ENOENT: ("ファイルかフォルダが無い", "場所を確かめて、もう一度実行してください"),
    errno.EEXIST: ("同じ名前のものがある", "場所を確かめて、もう一度実行してください"),
    errno.ENOTDIR: ("フォルダのはずの所がフォルダでない", "場所を確かめて、もう一度実行してください"),
    errno.EISDIR: ("ファイルのはずの所がフォルダ", "場所を確かめて、もう一度実行してください"),
    errno.EXDEV: ("元と先が別のディスク（ファイルシステム）にある", "元と先が同じディスクになる場所を指してください"),
}
_NETWORK_CODES = _codes("ENETDOWN", "ENETUNREACH", "ENETRESET", "EHOSTDOWN", "EHOSTUNREACH", "EADDRNOTAVAIL")
_PERMISSION_CODES = _codes("EACCES", "EPERM", "EROFS")
# ハードリンクそのものに対応していない、と言い切ってよい番号（EXDEV は、別のディスクをまたいだという意味で、非対応ではない）
_NO_LINK_CODES = _codes("ENOTSUP", "EOPNOTSUPP", "ENOSYS")


def _classify(e: BaseException, unknown: str) -> tuple[str, str, bool]:
    """(理由, 次の手, ファイルの失敗か)。ファイルの失敗でなければ、場所は出さない。"""
    if isinstance(e, shutil.Error):              # copytree がまとめた失敗。中の文は英語
        return "読み書きできないものがある", "権限と空き容量を確かめてから、もう一度実行してください", True
    if isinstance(e, urllib.error.URLError):
        inner = e.reason
        slow = isinstance(inner, (TimeoutError, socket.timeout))
        return (*(_TIMEOUT if slow else _NETWORK), False)
    if isinstance(e, (TimeoutError, socket.timeout)):
        return (*_TIMEOUT, False)
    # gaierror・herror・SSLError の番号は errno と別の体系なので、表を引かない
    # BrokenPipeError は ConnectionError の子だが、子プロセスへのパイプが切れただけでも起きるので、通信とは言わない
    connection = isinstance(e, ConnectionError) and not isinstance(e, BrokenPipeError)
    if connection or isinstance(e, (socket.gaierror, socket.herror)) or (SSLError and isinstance(e, SSLError)):
        return (*_NETWORK, False)
    code = getattr(e, "errno", None)
    if code in _NETWORK_CODES:
        return (*_NETWORK, False)
    if code is None:
        return unknown, "ファイルを確かめて、もう一度実行してください", True
    return (*_REASONS.get(code, ("操作に失敗した", "場所と状態を確かめて、もう一度実行してください")), True)


def _place(path, code) -> str:
    text = str(path)
    bare = not os.path.dirname(text)             # フォルダを含まない名前は、親をたどらず名前のまま出す
    path = Path(text)
    if path.name.endswith(".tmp") and not bare:  # 一時ファイルの名前ではなく、書こうとしたフォルダを言う
        path = path.parent
    if code in _PERMISSION_CODES and not bare:
        # 作れなかった物ではなく、権限を直す先（実在するいちばん近い所）を言う。os.path.exists は権限の失敗でも投げない
        while not os.path.exists(path) and path.parent != path:
            path = path.parent
    return str(path)


def is_network_or_timeout(e: BaseException) -> bool:
    """通信か時間切れの失敗か。errno の無いものもあるので、errno で分ける前に見る。"""
    return not _classify(e, "")[2]


def reason(e: OSError, unknown: str = "原因を特定できない") -> str:
    """理由の語だけ（何がどこで、を外側の文がもう言っているとき）。"""
    return _classify(e, unknown)[0]


def describe(e: BaseException, what: str, path=None, unknown: str = "原因を特定できない", command: bool = False) -> str:
    """「何が（理由: どこ）。次の手」の 1 行。

    path を省くと、e が持つファイル名を使う。元と先の 2 つを持つ失敗は、どちらが原因か分からないので両方を出す。
    unknown は errno の無い失敗の理由（画像を読む所は「画像として読めない」）。command は、命令を起こせなかった所
    （例外をそのまま上へ投げる所は、例外に `launch = True` を付けても同じ）。
    """
    command = command or getattr(e, "launch", False)
    why, then, about_file = _classify(e, unknown)
    if not about_file:
        return f"{what}（{why}）。{then}"
    code = getattr(e, "errno", None)
    first, second = getattr(e, "filename", None), getattr(e, "filename2", None)
    if isinstance(e, shutil.Error) and e.args and isinstance(e.args[0], list) and e.args[0]:
        first, second = e.args[0][0][0], e.args[0][0][1]
    if first is not None and second is not None:
        if code == errno.ENOENT:
            why = "元か先が無い"
        source, dest = _place(first, code), _place(second, code)
        why = f"{why}: {source}" if source == dest else f"{why}: 元 {source}、先 {dest}"
    else:
        path = path or first
        if path:
            why = f"{why}: {_place(path, code)}"
            if command and not os.path.dirname(str(path)) and code in _PERMISSION_CODES | {errno.ENOENT}:
                then = "PATH と実行の権限を確かめてから、もう一度実行してください"
    return f"{what}（{why}）。{then}"


def describe_link(e: OSError, path) -> str:
    """ハードリンクで置けなかったときの 1 行。非対応と言い切るのは、番号がそう示すときだけ。"""
    if e.errno in _NO_LINK_CODES:
        return f"この場所はハードリンクを使えないので、安全に置けない（{path}）。ハードリンクを使える場所を指してください"
    if e.errno == errno.EXDEV:
        return (f"元と先が別のディスク（ファイルシステム）にあるので、ハードリンクを作れず、安全に置けない（{path}）。"
                "元と先が同じディスクになる場所を指してください")
    if e.errno == errno.EPERM:                   # Linux では、非対応のファイルシステムでも EPERM が返る
        return (f"この場所はハードリンクを使えないか、権限がないので、安全に置けない（{path}）。"
                "フォルダの権限を直すか、ハードリンクを使える場所を指してください")
    if e.errno == errno.EINVAL:                  # Windows の非対応はここに来ることがあるが、確かめていない
        return (f"ハードリンクで置けないので、安全に置けない（{path}）。"
                "ハードリンクを使えない場所のこともあるので、場所を確かめてください")
    return describe(e, "安全に置けない", path)


STOPPED_MARK = "video_stopped"      # 動画の書き出し中に止められた例外に付ける印（motion-slide の video.py）


def _writable_now() -> bool:
    """stderr へ、待たずに書けるか。読み手が止まって満杯のパイプに書くと、止められたのに終われない。

    口は非ブロッキングにしない（ほかのプロセスと共有している口の性質を変えない）。Windows は見ない（select がパイプに使えない）。
    """
    if os.name == "nt":
        return True
    try:
        return bool(select.select([], [sys.stderr], [], 0)[1])
    except (OSError, ValueError, TypeError):     # 調べられない口（番号が無い・閉じている）は、今までどおり書く
        return True


def _say_stopped() -> None:
    if not _writable_now():                     # 言わずに、同じ例外・同じ終了コードで終わる
        return
    with contextlib.suppress(OSError):          # 端末が閉じていても、終了コードは変えない
        print("動画の書き出しを中断しました。", file=sys.stderr, flush=True)


def say_stopped(run, *args):
    """入口の外側で呼ぶ。動画の書き出し中の SIGTERM（SystemExit は excepthook を通らない）を 1 行で言い、同じ例外を投げ直す。"""
    try:
        return run(*args)
    except SystemExit as e:
        if getattr(e, STOPPED_MARK, False):
            _say_stopped()
        raise


def close_uncaught() -> None:
    """入口（`__main__`）で 1 回呼ぶ。どこにも受けられず最上位まで抜けた OSError を、日本語の 1 行にする。

    例外の扱いと後始末は変わらず、終了コードは Python の既定の 1 のまま。BrokenPipeError とほかの例外は今までどおり。
    動画の書き出し中の Ctrl+C（印付きの KeyboardInterrupt）も 1 行にする。
    """
    previous = sys.excepthook

    def hook(kind, e, trace) -> None:
        if isinstance(e, KeyboardInterrupt) and getattr(e, STOPPED_MARK, False):
            _say_stopped()                    # traceback は出さない。終了の仕方は Python の既定のまま
        elif isinstance(e, OSError) and not isinstance(e, BrokenPipeError):
            print(f"NG: {describe(e, '処理に失敗した')}", file=sys.stderr, flush=True)
        else:
            previous(kind, e, trace)

    sys.excepthook = hook

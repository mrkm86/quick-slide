"""OS の失敗を日本語の 1 行にする（`slidecore/oserrors.py`）。例外と期待する文の表と、呼び出し箇所への注入。"""
import argparse
import contextlib
import errno
import io
import os
import random
import re
import shutil
import socket
import ssl
import subprocess
import sys
import types
import urllib.error
from pathlib import Path

from common import EXAMPLE, ROOT, check, tmp
import isolated
from slidecore import codex_run as X
from slidecore import open_slide_check as C
from slidecore import open_slide_workspace as W
from slidecore import painter as PT
from slidecore.oserrors import describe, describe_link, reason

NETWORK = "何をした（通信できない）。通信の状態を確かめて、もう一度実行してください"
TIMEOUT = "何をした（時間切れ）。しばらく待ってから、もう一度実行してください"
ENGLISH = ("Errno", "denied", "No such", "timed out", "refused", "Name or service", "cannot identify", "quota")


def clean(line: str) -> None:
    check("\n" not in line and not any(w in line for w in ENGLISH), line)


def t_network_and_timeout():
    """通信と時間切れは型で分け、ファイルの確認を案内しない。番号が errno と重なっても表を引かない"""
    table = (
        (urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused")), NETWORK),
        (urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, "Name or service not known")), NETWORK),
        (urllib.error.URLError(TimeoutError("timed out")), TIMEOUT),
        (urllib.error.URLError("unknown url type"), NETWORK),
        (urllib.error.HTTPError("http://example.invalid/x", 404, "Not Found", None, None), NETWORK),
        (socket.gaierror(errno.EACCES, "Name or service not known"), NETWORK),
        (socket.herror(errno.ENOENT, "Unknown host"), NETWORK),
        (ssl.SSLError(errno.EPERM, "bad handshake"), NETWORK),
        (ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"), NETWORK),
        (ConnectionResetError("reset"), NETWORK),
        (OSError(errno.ENETUNREACH, "Network is unreachable"), NETWORK),
        (TimeoutError("timed out"), TIMEOUT),
        (socket.timeout("timed out"), TIMEOUT),
        (OSError(errno.ETIMEDOUT, "Operation timed out"), TIMEOUT),
        (BrokenPipeError(errno.EPIPE, "Broken pipe"), "何をした（操作に失敗した: /somewhere/file）。場所と状態を確かめて、もう一度実行してください"),
    )
    for e, want in table:
        line = describe(e, "何をした", "/somewhere/file")
        check(line == want, f"{e!r}: {line}")
        check(reason(e) in want, f"{e!r}: {reason(e)}")


def t_source_and_destination():
    """元と先を持つ失敗は両方を出し、どちらが無いかを言い切らない。元が .tmp ならフォルダで言う"""
    d = tmp()
    src, dst, temp = d / "source", d / "destination", d / ".qs-1.tmp"
    then = "。場所を確かめて、もう一度実行してください"
    full = "。空きを作ってから、もう一度実行してください"
    table = (
        (FileNotFoundError(errno.ENOENT, "No such file", str(src), None, str(dst)),
         f"何をした（元か先が無い: 元 {src}、先 {dst}）{then}"),
        (OSError(errno.ENOSPC, "No space", str(temp), None, str(dst)), f"何をした（空き容量が足りない: 元 {d}、先 {dst}）{full}"),
        (shutil.Error([(str(src), str(dst), "[Errno 13] Permission denied")]),
         f"何をした（読み書きできないものがある: 元 {src}、先 {dst}）。権限と空き容量を確かめてから、もう一度実行してください"),
    )
    for e, want in table:
        line = describe(e, "何をした", dst)
        check(line == want, f"{e!r}: {line}")
        clean(line)


def t_bare_command_names():
    """フォルダを含まない名前は親をたどらない。命令を起こせなかった所は PATH を案内する"""
    path_then = "。PATH と実行の権限を確かめてから、もう一度実行してください"
    for code, why in ((errno.EACCES, "権限がない"), (errno.ENOENT, "ファイルかフォルダが無い")):
        e = OSError(code, "x", "codex")
        line = describe(e, "何をした", "codex", command=True)
        check(line == f"何をした（{why}: codex）{path_then}", line)
        line = describe(e, "何をした")
        check(line.startswith(f"何をした（{why}: codex）。") and "PATH" not in line, line)


def t_launch_sites():
    """codex と描き手の起動の失敗"""
    def refuse(*a, **k):
        raise PermissionError(errno.EACCES, "Permission denied", "codex")

    real = subprocess.run, PT.shutil.which, PT.OS.popen_group
    try:
        subprocess.run = refuse
        PT.shutil.which, PT.OS.popen_group = (lambda name: "codex"), refuse
        for call in (lambda: X._run_auth_cmd(["codex", "login", "status"], 1, "ログインの確認"),
                     lambda: PT.command("codex", "t", [], tmp() / "a.png", shape="1:1", timeout=1)):
            try:
                call()
            except X.CodexError as e:
                check("権限がない: codex）。PATH と実行の権限" in e.detail, e.detail)
                clean(e.detail)
            else:
                check(False, "失敗していない")
    finally:
        subprocess.run, PT.shutil.which, PT.OS.popen_group = real


def t_launch_in_generate_and_check_and_server():
    """絵を描く codex・検査の node・画面のサーバの起動の失敗も、名前のまま PATH を案内する。例外の扱いは変えない"""
    def refuse(*a, **k):
        raise PermissionError(errno.EACCES, "Permission denied", "tool")

    want = "権限がない: tool）。PATH と実行の権限"
    d = tmp()
    real = X.OS.popen_group, W.subprocess.Popen
    try:
        X.OS.popen_group = refuse                 # oscompat は 1 つ。検査の _events も同じ所を呼ぶ
        try:
            X.generate("tool", b"{}", "t", [], d / "slide.png", d / "logs", timeout=1)
        except X.CodexError as e:
            check(e.kind == "gen" and want in e.detail, f"{e.kind}: {e.detail}")
            clean(e.detail)
        else:
            check(False, "失敗していない")
        try:
            list(C._events({}, {}, "tool", []))
        except PermissionError as e:
            line = C._one_line(e)
            check(want in line, line)
            clean(line)
        else:
            check(False, "失敗していない")
        W.subprocess.Popen = refuse
        W.PL.open_slide_root(d).mkdir(parents=True)
        real_server = W.identify_server, W._write_record
        W.identify_server, W._write_record = (lambda *a: None), (lambda *a: None)
        try:
            W.start_server(d, d, "tool", 1)
        except PermissionError as e:
            line = describe(e, "画面の操作に失敗した")
            check(want in line, line)
            clean(line)
        else:
            check(False, "失敗していない")
        finally:
            W.identify_server, W._write_record = real_server
    finally:
        X.OS.popen_group, W.subprocess.Popen = real


def t_returned_picture():
    """返った絵の検査: 壊れた絵と読めない絵は捨てて描き直す。上限・メモリ・Pillow なしは残して止める。消せなくても描き直す"""
    from PIL import Image, UnidentifiedImageError
    d = tmp()
    path = d / "slide.tmp"
    kept = f"（残した絵: {path}）"
    broken = "返った絵が壊れている（画像として読めない）"
    denied = f"返った絵を読めない（権限がない: {d}）。フォルダとファイルの権限を直してから、もう一度実行してください"
    io_error = f"返った絵を読めない（操作に失敗した: {d}）。場所と状態を確かめて、もう一度実行してください"
    table = (                                                     # (読むときの例外, 言うこと, 絵を残すか)
        (UnidentifiedImageError("cannot identify image file 'x'"), broken, False),
        (OSError("image file is truncated"), broken, False),
        (SyntaxError("broken PNG file"), "返った絵が壊れている: broken PNG file", False),
        (RuntimeError("library failed"), "返った絵が壊れている: library failed", False),
        (ValueError("Decompressed data too large"), "返った絵を検査できない（大きすぎて読み切れない）", False),
        (MemoryError(), "返った絵を検査できない（大きすぎて読み切れない）" + kept, True),
        (Image.DecompressionBombError("too large"), "返った絵を検査できない（大きすぎて読み切れない）" + kept, True),
        (ModuleNotFoundError("No module named 'PIL'", name="PIL"), "返った絵を検査できない（Pillow が無い）" + kept, True),
        (ImportError("cannot import name 'x'"), "返った絵を検査できない（Pillow を読み込めない）" + kept, True),
        (PermissionError(errno.EACCES, "Permission denied"), denied, False),
        (OSError(errno.EIO, "I/O error"), io_error, False),
        (TimeoutError("timed out"), "返った絵を読めない（時間切れ）。しばらく待ってから、もう一度実行してください", False),
        (urllib.error.URLError("unreachable"), "返った絵を読めない（通信できない）。通信の状態を確かめて、もう一度実行してください", False),
    )
    real_open, real_unlink, real_replace = Image.open, Path.unlink, X.OS.replace
    for raised, want, keep_file in table:
        def fail(*a, _e=raised, **k):
            raise _e

        path.write_bytes(b"x")
        Image.open = fail
        try:
            X._verify_image(path)
        except X.CodexError as e:
            check(e.kind == "gen" and e.detail == want and e.keep == keep_file and path.exists() == keep_file, f"{e.kind}: {e.detail}")
        else:
            check(False, "失敗していない")
        finally:
            Image.open = real_open

    def stuck(*a, **k):
        raise PermissionError(errno.EACCES, "Permission denied")

    def broken_open(*a, **k):
        raise OSError("image file is truncated")

    aside = d / "slide.tmp.broken"
    for replace, left in ((real_replace, aside), (stuck, path)):   # 消せなければ退ける。退けられなければ、残った場所を言う
        path.write_bytes(b"x")
        Image.open, Path.unlink, X.OS.replace = broken_open, stuck, replace
        try:
            X._verify_image(path)
        except X.CodexError as e:
            check(e.kind == "gen" and not e.keep and e.detail == f"{broken}（消せなかったので残った: {left}）" and left.exists(), e.detail)
        else:
            check(False, "失敗していない")
        finally:
            Image.open, Path.unlink, X.OS.replace = real_open, real_unlink, real_replace


def t_really_broken_pictures():
    """本物の Pillow に、途中で切った画像と画像でないファイルを読ませる（途中切れは、専用の型でない OSError で来る）"""
    from PIL import Image
    d = tmp()
    whole = io.BytesIO()
    Image.effect_noise((200, 200), 50).convert("RGB").save(whole, "PNG")
    for data in (whole.getvalue()[:len(whole.getvalue()) // 2], b"not a picture"):
        path = d / "slide.tmp"
        path.write_bytes(data)
        try:
            X._verify_image(path)
        except X.CodexError as e:
            check(e.kind == "gen" and e.detail == "返った絵が壊れている（画像として読めない）" and not path.exists(), e.detail)
        else:
            check(False, "壊れた絵が通った")


def t_picture_inspection():
    """画像の検査の分類: 切れた絵は壊れ。上限・メモリ・I/O は検査できなかった。ファイルは丸ごと読まない"""
    import builtins

    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    from slidecore import image_validation as IV

    d = tmp()
    # JPEG は毎回同じ中身の絵にする。PNG は、読む量を測れる大きさにする
    Image.linear_gradient("L").resize((800, 450)).convert("RGB").save(d / "a.jpg", quality=85)
    Image.effect_noise((800, 450), 60).convert("RGB").save(d / "a.png")
    jpg, png = (d / "a.jpg").read_bytes(), (d / "a.png").read_bytes()
    for data, want in ((jpg, IV.OK), (jpg + b"x" * 5000, IV.OK), (png, IV.OK), (jpg[:-2], IV.BROKEN), (jpg[:len(jpg) // 2], IV.BROKEN),
                       (jpg[:100], IV.BROKEN), (png[:len(png) // 2], IV.BROKEN), (png[:-6], IV.BROKEN), (b"not a picture", IV.BROKEN)):
        (d / "x").write_bytes(data)
        got = IV.inspect(d / "x")
        check(got[0] == want, f"{len(data)} バイト: {got}")

    text = PngInfo()
    text.add_text("k", "a" * (2 * 1024 * 1024), zip=True)
    Image.new("RGB", (4, 4)).save(d / "text.png", pnginfo=text)
    check(IV.inspect(d / "text.png")[0] == IV.UNCHECKED, "PNG の文字の量の上限を壊れと言った")
    limit, real_open = Image.MAX_IMAGE_PIXELS, Image.open
    try:
        Image.MAX_IMAGE_PIXELS = 100
        check(IV.inspect(d / "a.png")[0] == IV.UNCHECKED, "画素数の上限を壊れと言った")
        Image.MAX_IMAGE_PIXELS = limit
        for raised in (ImportError("cannot import name 'x'"), MemoryError(), OSError(errno.EIO, "I/O error"), PermissionError(errno.EACCES, "denied"), TimeoutError("timed out")):
            def fail(*a, _e=raised, **k):
                raise _e
            Image.open = fail
            check(IV.inspect(d / "a.png")[0] == IV.UNCHECKED, repr(raised))
    finally:
        Image.MAX_IMAGE_PIXELS, Image.open = limit, real_open

    big = io.BytesIO()
    Image.frombytes("RGB", (800, 450), random.Random(0).randbytes(800 * 450 * 3)).save(big, "JPEG", quality=95)
    (d / "big.jpg").write_bytes(big.getvalue())
    opened = builtins.open
    for target in (str(d / "a.png"), str(d / "big.jpg")):
        sizes, length = [], os.path.getsize(target)

        class Watched(io.BufferedReader):
            def read(self, n=-1):
                sizes.append(n)
                return super().read(n)

        def watch(file, *a, _t=target, _w=Watched, **k):
            return _w(io.FileIO(file)) if str(file) == _t else opened(file, *a, **k)

        builtins.open = watch
        try:
            check(IV.inspect(target)[0] == IV.OK, "読めない")
        finally:
            builtins.open = opened
        check(sizes and all(n is not None and 0 <= n < length // 2 for n in sizes), f"丸ごと読んだ: {sorted(sizes)[-3:]} / {length}")


def t_jpeg_without_end():
    """終わりの印だけ欠けた JPEG は壊れ。EXIF のサムネイルの印には騙されず、印の後ろの余分は通す"""
    from PIL import Image

    from slidecore import image_validation as IV

    d = tmp()
    path = d / "a.jpg"

    def jpeg(image, **options) -> bytes:
        out = io.BytesIO()
        image.save(out, "JPEG", **options)
        return out.getvalue()

    def noise(w, h, seed):
        return Image.frombytes("RGB", (w, h), random.Random(seed).randbytes(w * h * 3))

    # load() が通ってしまう条件の絵（大きさ・品質・種）
    for w, h, quality, seed in ((300, 200, 60, 2), (800, 450, 85, 42), (1000, 1000, 95, 12)):
        data = jpeg(noise(w, h, seed), quality=quality)
        for bytes_, want in ((data, IV.OK), (data[:-2], IV.BROKEN), (data[:-1], IV.BROKEN)):
            path.write_bytes(bytes_)
            got = IV.inspect(path)
            check(got[0] == want, f"{w}x{h} q{quality} {len(data) - len(bytes_)} バイト欠け: {got}")

    plain = jpeg(Image.linear_gradient("L").resize((320, 200)).convert("RGB"))
    thumb = b"Exif\x00\x00" + jpeg(noise(32, 20, 0))                      # 中にも FF D9 がある
    app1 = b"\xff\xe1" + (len(thumb) + 2).to_bytes(2, "big") + thumb
    with_thumb = plain[:2] + app1 + plain[2:]
    whole = [plain, plain + b"x" * 5000, with_thumb, jpeg(noise(64, 64, 1), progressive=True),
             jpeg(noise(64, 64, 1), restart_marker_blocks=1), jpeg(noise(64, 64, 1).convert("L")), jpeg(noise(64, 64, 1).convert("CMYK")),
             plain[:2] + b"\xff\xff\x00junk" + plain[2:]]                  # 詰め物とごみ
    cut = [plain[:-1], plain[:-2], plain[:-2] + b"x" * 5000, with_thumb[:-2], jpeg(noise(64, 64, 1), progressive=True)[:-2]]
    chunk = IV._CHUNK
    try:
        for size in (chunk, 1, 2, 3, 7):                                    # 小さい塊で、印が境目をまたぐ
            IV._CHUNK = size
            for want, list_ in ((True, whole), (False, cut)):
                for i, bytes_ in enumerate(list_):
                    path.write_bytes(bytes_)
                    check(IV._jpeg_ends(path) is want, f"塊 {size}: {want} の {i} 番目")
    finally:
        IV._CHUNK = chunk
    for i, bytes_ in enumerate(whole[:-1]):
        path.write_bytes(bytes_)
        check(IV.inspect(path)[0] == IV.OK, f"欠けていない {i} 番目を止めた: {IV.inspect(path)}")


def t_candidates_are_not_material():
    """残した候補は、資料の素材の印に数えない（絵の置き場を資料の中にしても、変わったことにしない）"""
    from slidecore import partial as P

    d = tmp()
    for folder in (d / "pictures", d / "taste"):
        folder.mkdir()
        (folder / "gen-a.png").write_bytes(b"picture")
    before = P._material(d, None), P._files(d / "taste")
    for folder in (d / "pictures", d / "taste"):
        try:
            with X.attempt_path(folder / "gen-a.png") as candidate:
                candidate.write_bytes(b"candidate")
                raise X.CodexError("gen", "kept", keep=True)
        except X.CodexError:
            pass
        check(candidate.is_file(), "候補が残っていない")
    check((P._material(d, None), P._files(d / "taste")) == before, "残した候補を素材に数えた")


def t_user_try_folders_are_material():
    """利用者の .try- で始まるフォルダや、試行フォルダと同じ名前の通常ファイルは、素材に数える。除くのはアプリが作る形のフォルダだけ"""
    from slidecore import partial as P

    d = tmp()
    hex32 = "0123456789abcdef" * 2
    names = [".try-moodboard", ".try-" + hex32[:-1], ".try-" + hex32 + "0", ".try-" + hex32[:-1] + "g",
             ".try-" + hex32.upper(), "x.try-" + hex32]
    pictures = [d / name / "photo.png" for name in names] + [d / "plain" / f".try-{hex32}"]
    for path in pictures:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"before")
    for path in pictures:
        before = P._material(d, None), P._files(d)
        path.write_bytes(b"after, longer")
        if path.suffix == ".png":                              # 素材の印は、拡張子が素材のものだけを数える
            check(P._material(d, None) != before[0], f"素材の印が変わらない: {path.relative_to(d)}")
        check(P._files(d) != before[1], f"ファイルの印が変わらない: {path.relative_to(d)}")

    made = set()
    for _ in range(50):
        with X.attempt_path(d / "a.png") as candidate:
            check(candidate.parent.is_dir() and X.is_attempt_dir(candidate.parent.name), candidate.parent.name)
            made.add(candidate.parent.name)
    check(len(made) == 50 and not any(map(X.is_attempt_dir, names)), "試行フォルダの名前の判定が違う")


def t_check_catch_all():
    """open-slide-check の包括の捕捉は、通信と時間切れをファイルの失敗にしない。終了コードは 0 のまま"""
    table = (
        (urllib.error.URLError(socket.gaierror(socket.EAI_NONAME, "Name or service not known")), "通信できない"),
        (TimeoutError("timed out"), "時間切れ"),
        (ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"), "通信できない"),
    )
    real = C._run
    try:
        for raised, why in table:
            def fail(*a, _e=raised, **k):
                raise _e

            C._run = fail
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc = C.main(["deck"])
            line = out.getvalue().strip()
            check(rc == 0 and line.startswith(f"測れなかった: 処理に失敗した（{why}）。") and "ファイル" not in line, line)
            clean(line)
    finally:
        C._run = real


def t_hard_link_reasons():
    """非対応と言い切るのは番号がそう示すときだけ。EPERM は両方を言い、ほかは共通の分類"""
    d = tmp()
    to = d / "a.png"
    unsupported = f"この場所はハードリンクを使えないので、安全に置けない（{to}）。ハードリンクを使える場所を指してください"
    both = (f"この場所はハードリンクを使えないか、権限がないので、安全に置けない（{to}）。"
            "フォルダの権限を直すか、ハードリンクを使える場所を指してください")
    unsure = f"ハードリンクで置けないので、安全に置けない（{to}）。ハードリンクを使えない場所のこともあるので、場所を確かめてください"
    table = [(errno.ENOTSUP, unsupported), (errno.EOPNOTSUPP, unsupported),
             (errno.ENOSYS, unsupported), (errno.EPERM, both), (errno.EINVAL, unsure)]
    table.append((errno.EXDEV, f"元と先が別のディスク（ファイルシステム）にあるので、ハードリンクを作れず、安全に置けない（{to}）。"
                               "元と先が同じディスクになる場所を指してください"))
    line = describe(OSError(errno.EXDEV, "Invalid cross-device link", str(d / "a"), None, str(d / "b")), "何をした")
    check(line == f"何をした（元と先が別のディスク（ファイルシステム）にある: 元 {d / 'a'}、先 {d / 'b'}）。元と先が同じディスクになる場所を指してください", line)
    for code, want in table:
        line = describe_link(OSError(code, "x"), to)
        check(line == want, f"{errno.errorcode[code]}: {line}")
    for code, why in ((errno.EACCES, "権限がない"), (errno.EDQUOT, "空き容量が足りない"), (errno.ENOSPC, "空き容量が足りない"),
                      (errno.ENOENT, "ファイルかフォルダが無い"), (errno.EIO, "操作に失敗した"), (errno.EROFS, "読み取り専用の場所")):
        line = describe_link(OSError(code, "x"), to)
        check(line.startswith(f"安全に置けない（{why}: ") and "ハードリンク" not in line, f"{errno.errorcode[code]}: {line}")


# --- 入口から起こす --------------------------------------------------------------------

def _start(d: Path, script: str, args: list, **env) -> subprocess.CompletedProcess:
    """入口を本物のプロセスで起こす。置き場と一時フォルダは使い捨て。"""
    (d / "scratch").mkdir(exist_ok=True)
    return subprocess.run([sys.executable, "-B", str(ROOT / "skills" / script), *map(str, args)], capture_output=True,
                          encoding="utf-8", timeout=120, stdin=subprocess.DEVNULL,
                          env={**os.environ, "TMPDIR": str(d / "scratch"), "QUICK_SLIDE_HOME": str(d / "home"),
                               "SLIDE_CACHE": str(d / "cache"), "PYTHONIOENCODING": "utf-8", **env})


def _refused(done: subprocess.CompletedProcess, want: str, d: Path) -> None:
    said = done.stdout + done.stderr
    check(done.returncode == 1, f"rc={done.returncode}: {said}")
    ng = [line for line in done.stderr.splitlines() if line.startswith("NG:")]
    check(len(ng) == 1 and want in ng[0], said)
    for english in ("Traceback", "Errno", "Permission denied"):
        check(english not in said, said)
    left = list((d / "scratch").iterdir())
    check(not left, f"一時フォルダが残った: {left}")


def _tools(d: Path) -> dict:
    """道具がそろって見える使い捨ての場所。node は実行の権限が無い。"""
    node, chrome, modules = d / "node", d / "chrome", d / "modules"
    node.write_text("", encoding="utf-8")
    node.chmod(0o644)
    chrome.write_text("", encoding="utf-8")
    (modules / "puppeteer-core").mkdir(parents=True)
    return {"HTML_SLIDE_NODE": str(node), "HTML_SLIDE_CHROME": str(chrome), "HTML_SLIDE_NODE_MODULES": str(modules)}


def t_every_entry_closes_uncaught():
    """利用者が起こす入口の __main__ は、どれも受け口を入れる（足した入口の入れ忘れを見つける）"""
    entries = [p for p in [*ROOT.glob("skills/*/scripts/*.py"), *ROOT.glob("core/slidecore/*.py")]
               if '\nif __name__ == "__main__":' in p.read_text(encoding="utf-8")]
    check(len(entries) == 8, str(entries))
    for p in entries:
        main = p.read_text(encoding="utf-8").split('\nif __name__ == "__main__":')[1]
        check("close_uncaught()" in main, str(p))


def t_entries_say_node_could_not_start():
    """html・image・motion・quick-slide の入口で node を起こせないと、日本語 1 行・rc=1・一時フォルダは残らない"""
    if os.name == "nt" or os.geteuid() == 0:
        isolated.skip("実行の権限を外せない（Windows・管理者）")   # 外し方が違う・管理者は権限を無視する
    for script, command in (("html-slide/scripts/html_slide.py", "check"), ("image-slide/scripts/image_slide.py", "check"),
                            ("motion-slide/scripts/motion_slide.py", "check"), ("quick-slide/scripts/slide.py", "check"),
                            ("quick-slide/scripts/slide.py", "video")):
        d = tmp()
        env = _tools(d)
        if command == "video":
            (d / "deck.html").write_text("<html></html>", encoding="utf-8")
            args = ["video", d / "deck.html", "--times"]
        else:
            shutil.copytree(EXAMPLE, d / "deck")
            args = ["check", d / "deck"]
        _refused(_start(d, script, args, **env), f"権限がない: {Path(env['HTML_SLIDE_NODE'])}）", d)


def t_entries_say_ffmpeg_could_not_start():
    """動画の音を重ねる ffmpeg を起こせないときも同じ（motion と quick-slide の入口）"""
    if os.name == "nt" or os.geteuid() == 0:
        isolated.skip("実行の権限を外せない（Windows・管理者）")
    for script in ("motion-slide/scripts/motion_slide.py", "quick-slide/scripts/slide.py"):
        d = tmp()
        env = _tools(d)
        node = d / "node"                       # 撮った物を置くだけの偽物
        node.write_text(f"#!{sys.executable}\nimport json, sys\nfrom pathlib import Path\n"
                        "job = json.loads(Path(sys.argv[2]).read_text())\n"
                        "Path(job['video']).write_bytes(b'v'); Path(job['wav']).write_bytes(b'a')\n"
                        "Path(sys.argv[3]).write_text(json.dumps({'seconds': 1, 'start': 0, 'sounds': 1}))\n", encoding="utf-8")
        node.chmod(0o755)
        (d / "bin").mkdir()
        (d / "noexec").write_text("", encoding="utf-8")
        (d / "bin" / "ffmpeg").write_text(f"#!{d / 'noexec'}\n", encoding="utf-8")   # 見つかるが、起こせない
        (d / "bin" / "ffmpeg").chmod(0o755)
        (d / "deck.html").write_text("<html></html>", encoding="utf-8")
        done = _start(d, script, ["video", d / "deck.html", "--out", d / "out.mp4"], PATH=str(d / "bin"), **env)
        _refused(done, "権限がない: ffmpeg）。PATH と実行の権限", d)
        check(not (d / "out.mp4").exists(), "出力が残った")


def t_video_marks_only_launch_failures():
    """動画: 起動失敗の印は、node を起こす所の失敗にだけ付ける（起こした後の失敗には付けない）"""
    sys.path.insert(0, str(ROOT / "skills" / "motion-slide" / "scripts"))
    import video as V
    from slidecore import oscompat as OS

    def refuse(*a, **k):
        raise PermissionError(errno.EACCES, "Permission denied", "node")

    def after_launch(cmd, **kw):
        proc = real[1]([sys.executable, "-c", "pass"], **kw)
        proc.communicate = refuse
        return proc

    real = V.B.node, OS.popen_group
    a = argparse.Namespace(fps=30, crf=18, seconds=None, no_sound=False, times=False)
    start = re.fullmatch(r"(\d+)(?:\.(\d+))?", "1.0")
    try:
        V.B.node = lambda cfg: (sys.executable, None)
        for popen, launched in ((refuse, True), (after_launch, False)):
            OS.popen_group = popen
            try:
                V._record(a, start, tmp() / "deck.html", tmp() / "out.mp4")
            except PermissionError as e:
                check(getattr(e, "launch", False) is launched, f"起動失敗の印が違う: {launched}")
            else:
                check(False, "失敗していない")
    finally:
        V.B.node, OS.popen_group = real


def t_stop_failure_reason():
    """子を止められない理由に、OS の英語の文と番号を出さない。ほかの例外は型と文"""
    from slidecore import oscompat as OS
    real = OS.stop_group
    try:
        for error, want in ((PermissionError(errno.EPERM, "Operation not permitted"), "権限がない"),
                            (ProcessLookupError(errno.ESRCH, "No such process"), "操作に失敗した"),
                            (RuntimeError("boom"), "RuntimeError: boom")):
            def fail(proc, *, grace=5.0, error=error):
                raise error
            OS.stop_group = fail
            state, why = OS.stop_own(types.SimpleNamespace(pid=4242, poll=lambda: None))
            check(state == OS.FAILED and why.endswith(f"（PID 4242）: {want}"), why)
            clean(why)
            check("not permitted" not in why and "[" not in why, why)
    finally:
        OS.stop_group = real

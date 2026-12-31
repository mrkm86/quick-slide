"""自動再生を動画（mp4）にする。`build --format mp4`（既定の設定で全部）と、`motion_slide.py video`（途中から・コマ数・時刻表）の中身。

    python3 motion_slide.py video <build した deck.html（か資料のフォルダ）> [--out <mp4>] [--fps 30] [--from 3.1] [--seconds N] [--no-sound] [--overwrite] [--times]

- 長さは、`--from` の段から終わりまで（`<section>` の data-times。無ければ語りの字数）＋ 1.5 秒
- `--from 3.1` は 3 枚目の 1 段目（最初の画面が 0。画面の #3.1 と同じ数え方）
- 効果音は deck.json の player.sound、曲は player.bgm に従う。どちらも `--no-sound` で外せる
- `--out` の先に同じ名前のファイルがあれば止まる（`--overwrite` で置き換える）。`--out` を省いたときの video.mp4 は、毎回作り直す
- `--times` は、撮らずに時刻表だけを出す（曲の山を段に合わせるとき）
終了コード: 0=成功 / 1=撮れなかった / 2=引数の誤り / 4=ffmpeg・Chrome が無い
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import html
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from slidecore import browser as B
from slidecore import cli
from slidecore import deckio as D
from slidecore import modes as M
from slidecore import oscompat as OS
from slidecore import oserrors
from slidecore import places as PL
from slidecore import render as R

HERE = Path(__file__).resolve().parent
PROGRESS = b"@qs-progress "      # record.mjs が進みの行の頭に付ける
READ_WAIT = 10                    # 子が終わったあと、stderr の残りを待つ秒数


@contextlib.contextmanager
def _noting_stops():
    """このプロセスが SIGINT・SIGTERM で止められたことを控え、元の扱いが投げた例外に印を付ける（文は入口が出す・oserrors）。

    差し替えるのは、呼べる扱いのときだけ（無視・既定・Python の外で差されたものは、そのまま）。
    """
    got: list[int] = []
    old = {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            handler = signal.getsignal(sig)
            if not callable(handler):
                continue

            def note(signum, frame, handler=handler):
                try:
                    handler(signum, frame)
                except BaseException as e:
                    got.append(signum)
                    setattr(e, oserrors.STOPPED_MARK, True)
                    raise

            old[sig] = signal.signal(sig, note)
    try:
        yield got
    finally:
        for sig, handler in old.items():
            signal.signal(sig, handler)


@contextlib.contextmanager
def _held_stderr(stopped):
    """子の stderr の口を渡す。進みの行はすぐ出し、ほかは溜めて、抜けるときに返す。止められた回（stopped）は捨てる。

    別の組に移った孫が口を握ったままだと、読み終わりが来ない。READ_WAIT 秒で締め切り、そこまでに届いた分を出す。
    締め切った後も読み手（daemon）は読んで捨てる。読み取りの口は読み手だけが閉じる（待っている口を別の所から閉じない）。
    """
    r, w = os.pipe()
    held = tempfile.TemporaryFile()
    lock = threading.Lock()              # 下の 3 つと held、読み手からの stderr への書き込みを守る
    part = bytearray()                   # まだ改行の来ていない分
    closed = ended = False

    def take(line: bytes) -> None:
        if line.startswith(PROGRESS):
            _pass_on(line[len(PROGRESS):])
        else:
            held.write(line)

    def pump() -> None:
        nonlocal ended
        with os.fdopen(r, "rb", buffering=0) as pipe:
            while chunk := pipe.read(65536):
                with lock:
                    if closed:
                        continue
                    *lines, rest = (part + chunk).split(b"\n")
                    part[:] = rest
                    for line in lines:
                        take(line + b"\n")
        with lock:
            ended = True
            if not closed and part:
                take(bytes(part))

    reader = threading.Thread(target=pump, daemon=True)      # 口が詰まらないように、子が動いている間も読む
    reader.start()
    try:
        yield w
    finally:
        os.close(w)
        try:
            reader.join(timeout=READ_WAIT)
        finally:                             # 待っている間に止められても、締め切ってから閉じる
            with lock:
                closed = True                # これより後、読み手は held にも stderr にも触らない
                cut = not ended
            if not stopped:
                held.seek(0)
                _pass_on(held.read())
                if cut:
                    _pass_on(bytes(part) + (b"\n" if part else b""))
                    _pass_on("子の出力を最後まで読めませんでした。\n".encode("utf-8"))
            held.close()


def _pass_on(data: bytes) -> None:
    """子が書いたバイトを、そのまま stderr へ。端末が閉じていても、呼ぶ側の例外と終了コードは変えない。"""
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.flush()
        while data:
            data = data[os.write(2, data):]


def err(s: str) -> None:
    print(s, file=sys.stderr)


def source(arg: str) -> Path:
    p = Path(arg).expanduser().resolve()
    if p.is_file() and p.suffix == ".html":
        return p
    root = D.deck_file(arg).parent
    made = [f for f in (PL.here(root)[0] / "deck.html", PL.default_out("slide", PL.load_config("slide"), root) / "deck.html") if f.is_file()]      # --here の出力と、既定の置き場
    if not made:
        raise D.DeckError(f"まだ書き出していない: {root}。先に build を流すか、書き出した deck.html を渡す")
    if len(made) > 1:
        raise D.DeckError(f"書き出したものが 2 か所にある。どちらかの deck.html を渡す: {'／'.join(map(str, made))}")
    return made[0]


def main(argv: list[str], locked: bool = False) -> int:
    """locked は、呼ぶ側（build）が出力の順番を取っているとき。"""
    ap = argparse.ArgumentParser(prog="motion_slide.py video", description="自動再生を動画（mp4）にする")
    ap.add_argument("deck", help="build した deck.html か、資料のフォルダ")
    ap.add_argument("--out")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--from", dest="start", default="1.0")
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--no-sound", action="store_true")
    ap.add_argument("--times", action="store_true")
    a = ap.parse_args(argv)
    m = re.fullmatch(r"(\d+)(?:\.(\d+))?", a.start)
    if not m or int(m[1]) < 1 or not 1 <= a.fps <= 60 or (a.seconds is not None and a.seconds <= 0):
        err("NG: --from は 枚.段（例 3.1）、--fps は 1〜60、--seconds は正の数で書く")
        return 2
    try:
        src = source(a.deck)
    except D.DeckError as e:
        err(f"NG: {e}")
        return 2
    out = Path(a.out).expanduser().resolve() if a.out else src.with_name("video.mp4")
    if out.suffix.lower() != ".mp4":
        err(f"NG: --out は .mp4 で終わる名前にする: {out.name}")
        return 2
    lack = R.lacking() or ("" if a.times or shutil.which("ffmpeg") else "ffmpeg が無い")
    if lack:
        err(f"NG: {lack}")
        return 4
    if a.out and out.exists() and not a.overwrite and not a.times:
        err(f"NG: 同じ名前のファイルがある: {out.name}（置き換えるなら --overwrite）")
        return 2
    # build の出力を撮るときは、同じ順番待ちに並ぶ（撮っている間に、描き直しが deck.html を書き換えない・同じ mp4 を 2 つで書かない）
    mine = not locked and not a.times and (src.parent / "deck-info.json").is_file()
    restore = OS.exit_on_stop()      # 止められても、録画の node の組を止めて終わる（build の中では、cli が差してある）
    try:
        with _noting_stops() as stopped, cli.alone(src.parent) if mine else contextlib.nullcontext():
            return _record(a, m, src, out, stopped)
    except (R.RenderError, OS.StopFailed) as e:
        err(f"NG: {e}")
        return 1
    finally:
        restore()


def _record(a, m, src: Path, out: Path, stopped=()) -> int:
    node, _ = B.node(B.core_cfg())
    with tempfile.TemporaryDirectory(prefix="slide-video-") as tmp:
        t = Path(tmp)
        job = {"html": str(src), "video": str(t / "v.mp4"), "wav": str(t / "s.wav"), "fps": a.fps, "crf": a.crf, "page": int(m[1]) - 1, "stop": int(m[2] or 0),
               "seconds": a.seconds, "sound": False if a.no_sound else None, "times": a.times}
        (t / "job.json").write_text(json.dumps(job), encoding="utf-8")
        with _held_stderr(stopped) as said:
            r = OS.run_group([node, str(HERE / "record.mjs"), str(t / "job.json"), str(t / "result.json")], env=B.child_env(B.core_cfg()), stderr=said)
        if r.returncode or not (t / "result.json").is_file():
            err("NG: 動画にできなかった")
            return 1
        got = json.loads((t / "result.json").read_text(encoding="utf-8"))
        if got.get("error"):
            err(f"NG: {got['error']}")
            return 2
        if a.times:
            at = 0
            for i, p in enumerate(got["times"], 1):
                for k, ms in enumerate(p["times"]):
                    print(f"{at / 1000:7.1f}  {i}.{k}  {p['title'] if k == 0 else ''}".rstrip())
                    at += ms
            print(f"{at / 1000:7.1f}  終わり")
            return 0
        inputs, mix = [], []
        if (t / "s.wav").is_file():
            inputs += ["-i", str(t / "s.wav")]
            mix.append("volume=1")
        conf = re.search(r'data-player="([^"]*)"', src.read_text(encoding="utf-8"))
        conf = json.loads(html.unescape(conf[1])) if conf else {}
        if conf.get("bgm") and not a.no_sound:
            head, data = conf["bgm"].split(",", 1)
            f = t / ("bgm" + next(s for s, mime in M.MUSIC.items() if mime in head))
            f.write_bytes(base64.b64decode(data))
            inputs += ["-ss", f"{got['start']:.3f}", "-i", str(f)]
            mix.append(f"volume={float(conf.get('bgm_volume', 0.55))}")
        out.parent.mkdir(parents=True, exist_ok=True)
        if not inputs:
            shutil.move(t / "v.mp4", out)
        else:
            chain = ";".join(f"[{i}:a]aresample=44100,{v}[a{i}]" for i, v in enumerate(mix, 1))
            fc = f"{chain};{''.join(f'[a{i}]' for i in range(1, len(mix) + 1))}amix=inputs={len(mix)}:normalize=0:duration=longest,apad,alimiter=limit=0.95[out]"
            with _held_stderr(stopped) as said:
                try:
                    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(t / "v.mp4"), *inputs, "-filter_complex", fc, "-map", "0:v", "-map", "[out]", "-c:v", "copy", "-c:a", "aac",
                                        "-b:a", "160k", "-t", f"{got['seconds']:.3f}", str(t / "o.mp4")], stderr=said)
                except OSError as e:
                    e.launch = True
                    raise
            if r.returncode:
                err("NG: 音を重ねられなかった")
                return 1
            shutil.move(t / "o.mp4", out)
    print(f"{out}  {got['seconds']:.1f} 秒・{a.fps}fps・効果音 {got['sounds']}・曲 {'あり' if conf.get('bgm') and not a.no_sound else 'なし'}")
    return 0

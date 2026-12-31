"""動画を途中で止めたときの stderr（1 行の知らせ・traceback と子の長い出力を出さない）。mac・Linux だけ。

入口は本物を起こす。録画の node（record.mjs の回だけ）と ffmpeg は、長い出力を出す偽物。合図を送るのは、ここで起こした組だけ。
"""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from common import ROOT, check, tmp
import isolated

SAID = "動画の書き出しを中断しました。"
NOISE = "子の長い出力"

# 2000 行（200KB 超）の長い出力
COMMON = f"""#!{sys.executable}
import json, os, signal, subprocess, sys, time
mode, mark = os.environ["FAKE_MODE"], os.environ["FAKE_MARK"]
def say(text):
    sys.stderr.write(text + "\\n")
    sys.stderr.flush()
def noise(who):
    for i in range(2000):
        say(f"{NOISE} {{who}} {{i}} " + "x" * 80)
def stopped(*a):
    noise("TargetCloseError")
    sys.exit(1)
def progress(text):
    sys.stdout.write(text + "\\n")
    sys.stdout.flush()
def leak():
    # 別のセッションの孫に stderr を握らせる（組ごとの後始末では止まらない）。
    # PID は孫が自分で書き、書けるまで待つ。試験が止め損ねても、孫は 40 秒で自分で終わる
    path = os.environ["FAKE_LEAK"]
    code = "import os,sys,time; open(sys.argv[1]+'.new','w').write(str(os.getpid())); os.rename(sys.argv[1]+'.new',sys.argv[1]); time.sleep(40)"
    subprocess.Popen([sys.executable, "-c", code, path], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    while not os.path.exists(path):
        time.sleep(0.02)
"""
NODE = COMMON + """
if not sys.argv[1].endswith("record.mjs"):
    os.execv(os.environ["REAL_NODE"], [os.environ["REAL_NODE"], *sys.argv[1:]])
job = json.load(open(sys.argv[2], encoding="utf-8"))
if mode == "node-leak":
    leak()
    say("TimeoutError: 録画の本当の失敗")
    sys.stderr.write("改行の無い最後の行")
    sys.exit(1)
if mode == "node-big":                           # 改行の無い大きな出力
    sys.stderr.write("y" * 4_000_000 + "末尾の理由")
    sys.exit(1)
if mode == "node-fail":
    say("TimeoutError: 録画の本当の失敗")
    sys.exit(1)
if mode.startswith("mix"):                       # 撮り終えて、音を重ねる所へ進む
    open(job["video"], "wb").close()
    open(job["wav"], "wb").close()
    json.dump({"start": 0, "seconds": 1, "sounds": 1, "frames": 1}, open(sys.argv[3], "w"))
    sys.exit(0)
signal.signal(signal.SIGTERM, stopped)
if mode == "hang-leak":
    leak()
progress("  30 / 60 秒")
noise("node")
child = subprocess.Popen(["ffmpeg"])
time.sleep(90)
"""
FFMPEG = COMMON + """
if mode == "mix-leak":
    leak()
if mode in ("mix-fail", "mix-leak"):
    say("ffmpeg の本当の失敗")
    sys.exit(1)
signal.signal(signal.SIGTERM, stopped)
signal.signal(signal.SIGINT, stopped)
noise("ffmpeg")
open(mark, "w").close()
time.sleep(90)
"""
# 止められなかったことにする（実際には止める）
STOP_FAILS = """import runpy, sys
sys.path.insert(0, sys.argv[1])
from slidecore import oscompat
real = oscompat.stop_group
def refuse(proc, **kw):
    real(proc, **kw)
    return False
oscompat.stop_group = refuse
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class Box:
    def __init__(self, mode: str, *, real_tools: bool = False) -> None:
        if os.name == "nt":
            isolated.skip("Windows は未確認")
        self.root = tmp()
        node, ffmpeg = self.root / "bin" / "node", self.root / "bin" / "ffmpeg"
        node.parent.mkdir()
        for path, body in ((node, NODE), (ffmpeg, FFMPEG)):
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        self.mark = self.root / "mark"
        self.env = {**os.environ, "PATH": f"{node.parent}{os.pathsep}{os.environ['PATH']}", "HTML_SLIDE_NODE": str(node),
                    "FAKE_MODE": mode, "FAKE_MARK": str(self.mark), "FAKE_LEAK": str(self.root / "leak.pid"), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        if real_tools:                                     # build は、組み立てを本物の node と Chrome で通す
            from slidecore import browser as B
            if B.chrome(B.core_cfg())[0] is None:
                isolated.skip("Chrome が無い")
            self.env = B.child_env(B.core_cfg(), self.env)
            self.env["REAL_NODE"] = shutil.which(os.environ.get("HTML_SLIDE_NODE") or "node")
        else:                                              # video は、道具がそろって見えればよい
            (self.root / "modules" / "puppeteer-core").mkdir(parents=True)
            (self.root / "chrome").write_text("", encoding="utf-8")
            self.env.update(HTML_SLIDE_CHROME=str(self.root / "chrome"), HTML_SLIDE_NODE_MODULES=str(self.root / "modules"))
        (self.root / "deck.html").write_text("<html></html>", encoding="utf-8")
        self.out = self.root / "out.mp4"
        self.log = self.root / "stderr.log"
        self.stdout = self.root / "stdout.log"

    def video(self, skill: str = "motion-slide/scripts/motion_slide.py") -> list:
        return [ROOT / "skills" / skill, "video", self.root / "deck.html", "--out", self.out, "--overwrite"]

    def run(self, argv: list, how: str = "", ready: str = "") -> tuple[int, str]:
        """argv を起こし、how（group-INT・py-TERM）があれば、偽物が出そろった所で止める。(終了コード, stderr の全部)。"""
        def defaults() -> None:
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, signal.SIG_DFL)

        with open(self.log, "wb") as log, open(self.stdout, "wb") as out:
            p = subprocess.Popen([sys.executable, "-B", *map(str, argv)], env=self.env, stdin=subprocess.DEVNULL,
                                 stdout=out, stderr=log, start_new_session=True, preexec_fn=defaults)
        try:
            if how:
                end = time.monotonic() + 200
                while not (self.mark.exists() and ready in self._said()):
                    check(p.poll() is None and time.monotonic() < end, f"止める所まで進まない（rc={p.poll()}）\n{self._said()[-3000:]}")
                    time.sleep(0.05)
                who, name = how.split("-")
                (os.kill if who == "py" else os.killpg)(p.pid, getattr(signal, "SIG" + name))
            return p.wait(timeout=200), self._said()
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)          # この試験が起こした組
                p.wait()

    def _said(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")


HOWS = (("group-INT", -signal.SIGINT), ("py-TERM", 128 + signal.SIGTERM))


def quiet(rc: int, want: int, said: str) -> None:
    check(rc == want, f"rc={rc}（{want} のはず）\n{said[-3000:]}")
    check(said.count(SAID) == 1, said[-3000:])
    for word in ("Traceback", "TargetCloseError", NOISE, "KeyboardInterrupt"):
        check(word not in said, f"{word} が出た\n{said[-3000:]}")


def t_video_interrupt_stderr():
    """動画（video）: 録画中・音を重ねる間に止めると 1 行だけ。進みは止める前に出る。終了コードと出力の扱いは変わらない"""
    for skill in ("motion-slide/scripts/motion_slide.py", "quick-slide/scripts/slide.py"):
        for mode, ready in (("hang", "30 / 60 秒"), ("mix", "")):
            for how, want in HOWS:
                box = Box(mode)
                box.out.write_bytes(b"before")
                rc, said = box.run(box.video(skill), how, ready)
                quiet(rc, want, said)
                check(box.out.read_bytes() == b"before", "前の出力に触った")
                check(("30 / 60 秒" in said) is (mode == "hang") and "30 / 60" not in box.stdout.read_text(encoding="utf-8"), "進みの出し先が違う")


def t_build_video_interrupt_stderr():
    """動画（build の mp4）: どの入口でも、止めると 1 行だけ。それまでの進みは残る"""
    for skill in ("motion-slide/scripts/motion_slide.py", "quick-slide/scripts/slide.py",
                  "html-slide/scripts/html_slide.py", "image-slide/scripts/image_slide.py"):
        for how, want in HOWS:
            box = Box("hang", real_tools=True)
            out = box.root / "out"
            rc, said = box.run([ROOT / "skills" / skill, "build", ROOT / "samples" / "decks" / "steps", "--out", out,
                                "--format", "mp4", "--progress"], how, "30 / 60 秒")
            quiet(rc, want, said)
            check("動画を撮っている" in said, said[-3000:])
            check((out / "deck.html").is_file() and not (out / "deck.mp4").exists(), "出力の扱いが変わった")


def t_video_stop_failure_survives():
    """動画: 止められなかった理由は、中断の 1 行と一緒に残る"""
    for how, want in HOWS:
        box = Box("hang")
        code = box.root / "stop_fails.py"
        code.write_text(STOP_FAILS, encoding="utf-8")
        rc, said = box.run([code, ROOT / "core", *box.video()], how, "30 / 60 秒")
        quiet(rc, want, said)
        check("NG: 起こした子の組を止められなかった" in said, said[-3000:])


def t_video_real_errors_survive():
    """動画: 止めていない失敗（録画の時間切れ・ffmpeg の失敗）は、子が書いた理由を残し、中断と言わない"""
    for mode, why, ng in (("node-fail", "TimeoutError: 録画の本当の失敗", "NG: 動画にできなかった"),
                          ("mix-fail", "ffmpeg の本当の失敗", "NG: 音を重ねられなかった")):
        box = Box(mode)
        rc, said = box.run(box.video())
        check(rc == 1 and why in said and ng in said and SAID not in said, f"rc={rc}\n{said[-3000:]}")


def held_open(box: Box, how: str = "", ready: str = "") -> tuple[int, str]:
    """stderr を握り続ける孫がいる回を流し、(終了コード, stderr)。孫が残ったままプロセスが終わったことも確かめる。"""
    pid_file = box.root / "leak.pid"
    try:
        rc, said = box.run(box.video(), how, ready)
        os.kill(int(pid_file.read_text(encoding="utf-8")), 0)          # まだ居る = 孫の終わりを待たずに終わった
        return rc, said
    finally:
        if pid_file.is_file():
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGKILL)      # この試験が起こした孫


def t_video_reason_survives_a_held_pipe():
    """動画: 子が終わっても stderr を握る孫がいても、待たずに、子が書いた分（改行の無い行も）を出す"""
    for mode, whys, ng in (("node-leak", ("TimeoutError: 録画の本当の失敗", "改行の無い最後の行"), "NG: 動画にできなかった"),
                           ("mix-leak", ("ffmpeg の本当の失敗",), "NG: 音を重ねられなかった")):
        rc, said = held_open(Box(mode))
        check(rc == 1 and all(w in said for w in whys) and ng in said and SAID not in said, f"{mode}: rc={rc}\n{said[-3000:]}")


def t_video_interrupt_with_a_held_pipe():
    """動画: 止めた回に stderr を握る孫がいても、中断の 1 行だけで終わる"""
    for how, want in HOWS:
        rc, said = held_open(Box("hang-leak"), how, "30 / 60 秒")
        quiet(rc, want, said)


def t_video_long_output_without_newline():
    """動画: 改行の無い大きな出力も、末尾まで欠けずに出る"""
    box = Box("node-big")
    rc, said = box.run(box.video())
    check(rc == 1 and said.count("y") >= 4_000_000 and "y末尾の理由" in said and "NG: 動画にできなかった" in said, f"rc={rc} {len(said)}\n{said[-500:]}")


def t_stopped_with_a_full_stderr():
    """読み手が止まって stderr が満杯でも、中断の 1 行で待たずに、同じ終了コードで終わる（SIGTERM と SIGINT の経路）"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    code = ("import sys\nsys.path.insert(0, sys.argv[1])\nfrom slidecore import oserrors\noserrors.close_uncaught()\n"
            "def stop():\n    e = SystemExit(143) if sys.argv[2] == 'exit' else KeyboardInterrupt()\n"
            "    setattr(e, oserrors.STOPPED_MARK, True)\n    raise e\n"
            "oserrors.say_stopped(stop)\n")
    for kind, want in (("exit", 143), ("int", -signal.SIGINT)):
        r, w = os.pipe()
        try:
            os.set_blocking(w, False)
            for size in (65536, 1):                  # 1 バイトも入らなくなるまで詰める
                with contextlib.suppress(BlockingIOError):
                    while True:
                        os.write(w, b"z" * size)
            os.set_blocking(w, True)
            try:
                rc = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT / "core"), kind], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=w, timeout=20).returncode
            except subprocess.TimeoutExpired:        # run は、時間切れで子を止めてから投げる
                rc = "終わらない"
            check(rc == want, f"{kind}: rc={rc}")
        finally:
            os.close(r)
            os.close(w)


def t_stopped_mark_only():
    """印の無い Ctrl+C と SystemExit は、今までどおり（traceback・何も言わない）"""
    code = ("import sys\nsys.path.insert(0, sys.argv[1])\nfrom slidecore import oserrors\noserrors.close_uncaught()\n"
            "def stop():\n    e = SystemExit(143) if sys.argv[2] == 'exit' else KeyboardInterrupt()\n"
            "    if sys.argv[3] == 'mark':\n        setattr(e, oserrors.STOPPED_MARK, True)\n    raise e\n"
            "oserrors.say_stopped(stop)\n")
    for kind in ("exit", "int"):
        for mark in ("mark", "plain"):
            r = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT / "core"), kind, mark], capture_output=True,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=60)
            said = r.stderr.decode("utf-8", "replace")
            check((SAID in said) is (mark == "mark"), f"{kind} {mark}: {said}")
            check(("Traceback" in said) is (kind == "int" and mark == "plain"), f"{kind} {mark}: {said}")
            check(kind != "exit" or r.returncode == 143, str(r.returncode))

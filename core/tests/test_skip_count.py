"""ランナーが skip を、成功にも失敗にも数えないこと（isolated.run_case）。"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import ROOT, check, tmp
import isolated

# 名前 → 本体。通る・skip・失敗、と、skip や成功に化けてはいけない SystemExit
CASES = {"ok": "pass", "skipped": "isolated.skip('試験の理由')", "bad": "assert False",
         "exit_zero": "sys.exit(0)", "exit_skip": "sys.exit(77)"}
BODIES = "".join(f"\ndef t_{name}():\n    {body}\n" for name, body in CASES.items())


def _run(argv: list, **env) -> tuple[int, str]:
    r = subprocess.run([str(a) for a in argv], capture_output=True, env={**os.environ, **env}, timeout=300)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def _copy(root: Path, *names: str) -> None:
    for name in names:
        src, to = ROOT / name, root / name
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, to, ignore=shutil.ignore_patterns("__pycache__")) if src.is_dir() else shutil.copyfile(src, to)


def t_skip_accounting():
    """core のランナー: pass・skip・fail を別に数え、skip の理由を出す。skip だけなら成功"""
    root = tmp()
    _copy(root, "core/tests/isolated.py", "core/tests/run_tests.py")
    head = "import sys\nimport isolated\nisolated.require(run='x')\n"
    for name in ("core/tests/test_demo.py", "skills/demo/tests/test_demo.py", "tests/test_demo.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(head + BODIES, encoding="utf-8")
    runner = [sys.executable, "-B", root / "core" / "tests" / "run_tests.py"]
    rc, out = _run(runner)
    check(rc == 1 and "pass: 1 / skip: 1 / fail: 3" in out and "skip: 試験の理由" in out, out)
    rc, out = _run([*runner, "t_skipped"])
    check(rc == 0 and "pass: 0 / skip: 1 / fail: 0" in out, out)
    rc, out = _run([*runner, "no_such_test"])
    check(rc == 1, out)


def t_partial_checks_are_not_lost():
    """分けた試験: ffmpeg の無い機械でも前半は流れ、後半だけが skip に数えられる"""
    if os.name == "nt":
        isolated.skip("Windows は未確認")
    bin_dir = tmp()
    (bin_dir / "node").symlink_to(shutil.which("node"))          # node だけが見つかる PATH
    rc, out = _run([sys.executable, "-B", ROOT / "core" / "tests" / "run_tests.py", "test_motion.t_motion_mp4"], PATH=str(bin_dir))
    check(rc == 0 and "pass: 1 / skip: 1 / fail: 0" in out and "skip: ffmpeg が無い" in out, out)


def t_image_skip_accounting():
    """image-slide: 2 つの入口が終了コードで skip を伝え、run.sh が別に数える（写しに小さな試験を足して流す）"""
    bash = shutil.which("bash")          # 名前で呼ぶと、Windows は WSL の bash に当たる
    if not bash:
        isolated.skip("bash が無い")
    root = tmp()
    _copy(root, "core/slidecore", "core/tests/isolated.py", "skills/image-slide/scripts")
    tests = root / "skills" / "image-slide" / "tests"
    tests.mkdir()
    for name in ("core/tests/test_demo.py", "tests/test_demo.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("import isolated\nisolated.require(run='x')\n", encoding="utf-8")
    (tests / "fake_codex.py").write_text("", encoding="utf-8")
    real = ROOT / "skills" / "image-slide" / "tests"
    for file, before in (("test_logic.py", "\nTESTS = {"), ("test_open_slide.py", '\nif __name__ == "__main__":')):
        source = (real / file).read_text(encoding="utf-8")
        check(source.count(before) == 1, f"{file}: 足す場所が分からない")
        (tests / file).write_text(source.replace(before, BODIES + before), encoding="utf-8")
    script = (real / "run.sh").read_text(encoding="utf-8")
    head, rest = script.split('echo "=== image-slide tests ==="', 1)
    lines = [f'run "{file} {name}" {name} {file}' for file in ("test_logic.py", "test_open_slide.py") for name in CASES]
    tail = rest[rest.index('echo "=== pass'):]
    (tests / "run.sh").write_text("\n".join([head, *lines, tail]), encoding="utf-8", newline="\n")
    rc, out = _run([bash, tests / "run.sh"])
    check(rc == 1 and "=== pass 2 / skip 2 / fail 6 ===" in out and out.count("skip: 試験の理由") == 2, out)
    for file in ("test_logic.py", "test_open_slide.py"):          # 失敗の無い回は 0
        lines = [f'run "{name}" {name} {file}' for name in ("ok", "skipped")]
        (tests / "run.sh").write_text("\n".join([head, *lines, tail]), encoding="utf-8", newline="\n")
        rc, out = _run([bash, tests / "run.sh"])
        check(rc == 0 and "=== pass 1 / skip 1 / fail 0 ===" in out, out)

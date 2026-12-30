"""試験の置き場の確かめ（isolated.py）。空の使い捨て HOME だけを使い、別のプロセスに環境を一から作って渡す。"""
import os
import subprocess
import sys
from pathlib import Path

from common import ROOT, check, tmp
import isolated

TESTS = ROOT / "core" / "tests"
REQUIRE = "import sys; sys.path.insert(0, sys.argv[1]); import isolated; isolated.require(run='run.sh'); print('passed')"
# 試験の共通部品ごとの (置き場, import する名前)
LOADERS = ((ROOT / "tests", "helpers"), (TESTS, "common"), (ROOT / "skills" / "image-slide" / "tests", "test_logic"))


def _start(env: dict, code: str = REQUIRE, where: Path = TESTS) -> subprocess.CompletedProcess:
    base = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
    return subprocess.run([sys.executable, "-B", "-c", code, str(where)], env={**base, "PYTHONIOENCODING": "utf-8", **env},
                          capture_output=True, encoding="utf-8", timeout=60)


def _layout() -> tuple[Path, dict]:
    """(空の使い捨て HOME, run.sh が作る形の環境)。run.sh の使い捨てのフォルダは HOME の外に置く。"""
    base = tmp()
    home, scratch = base / "home", base / "scratch"
    home.mkdir()
    (scratch / "tmp").mkdir(parents=True)
    (scratch / isolated.MARK).write_text("", encoding="utf-8")
    env = {"HOME": str(home), "USERPROFILE": str(home), isolated.ROOT_VAR: str(scratch), "TMPDIR": str(scratch / "tmp"),
           "QUICK_SLIDE_HOME": str(scratch / "home"), "SLIDE_CACHE": str(scratch / "cache"),
           "IMAGE_SLIDE_CACHE": str(scratch / "image-cache")}
    return home, env


def _refused(done, home: Path, why: str) -> None:
    said = done.stdout + done.stderr
    check(done.returncode == 2 and len(said.strip().splitlines()) == 1 and "使い捨てになっていない" in said, f"{why}: {done.returncode} {said}")
    check(not list(home.iterdir()), f"{why}: HOME に何かできた")


def t_shapes_of_run_sh_and_children_pass():
    """run.sh の形と、parallel.py の子の形（さらに下の一時フォルダ）は通る。設定の変数は空でも通る"""
    _, env = _layout()
    child = Path(env["TMPDIR"]) / "qs-test-process-x"
    nested = {**env, "TMPDIR": str(child / "tmp"), "QUICK_SLIDE_HOME": str(child / "home"),
              "SLIDE_CACHE": str(child / "slide-cache"), "IMAGE_SLIDE_CACHE": str(child / "image-cache")}
    for given in (env, nested, {**env, **{n: "" for n in isolated.CONFIGS}}):
        done = _start(given)
        check(done.returncode == 0 and done.stdout.strip() == "passed", done.stdout + done.stderr)


def t_real_looking_places_are_refused():
    """目印が無い・外を指す置き場がある・外の設定があると、1 行で止まって何も書かない"""
    home, env = _layout()
    at_home = {"HOME": str(home), "USERPROFILE": str(home), "TMPDIR": str(home / "tmp"), "QUICK_SLIDE_HOME": str(home / ".quick-slide"),
               "SLIDE_CACHE": str(home / ".cache"), "IMAGE_SLIDE_CACHE": str(home / ".image-cache")}
    scratch = Path(env[isolated.ROOT_VAR])
    cases = {"変数なし": {"HOME": str(home), "USERPROFILE": str(home)},
             "全部が HOME の直下": at_home,
             "目印のファイルが無い": {**at_home, isolated.ROOT_VAR: str(home)},
             "目印の隣の、頭が同じ名前のフォルダ": {**env, "QUICK_SLIDE_HOME": str(scratch) + "-real"}}
    for name in isolated.PLACES:
        cases[f"{name} が外"] = {**env, name: str(home / "outside")}
        cases[f"{name} が無い"] = {k: v for k, v in env.items() if k != name}
    for name in isolated.CONFIGS:
        cases[f"{name} がある"] = {**env, name: str(home / "config.yaml")}
    if os.name != "nt":                         # Windows はリンクを作るのに権限が要る
        (scratch / "link").symlink_to(home)
        cases["中から外を指すリンク"] = {**env, "QUICK_SLIDE_HOME": str(scratch / "link" / ".quick-slide")}
    for why, given in cases.items():
        _refused(_start(given), home, why)


def t_every_loader_checks_the_data_place():
    """試験の共通部品は、どれもデータの置き場まで見る"""
    for where, module in LOADERS:
        home, env = _layout()
        code = f"import sys; sys.path.insert(0, sys.argv[1]); import {module}; print('passed')"
        done = _start(env, code, where)
        check(done.returncode == 0 and done.stdout.strip() == "passed", f"{module}: {done.stdout}{done.stderr}")
        _refused(_start({**env, "QUICK_SLIDE_HOME": str(home / ".quick-slide")}, code, where), home, module)

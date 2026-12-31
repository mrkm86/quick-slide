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
    for why, given in cases.items():
        _refused(_start(given), home, why)


def t_link_to_outside_is_refused():
    """使い捨ての中から外を指すリンクの置き場は、外とみなして止める"""
    if os.name == "nt":
        isolated.skip("Windows はリンクを作るのに権限が要る")
    home, env = _layout()
    scratch = Path(env[isolated.ROOT_VAR])
    (scratch / "link").symlink_to(home)
    _refused(_start({**env, "QUICK_SLIDE_HOME": str(scratch / "link" / ".quick-slide")}), home, "中から外を指すリンク")


def t_every_loader_checks_the_data_place():
    """試験の共通部品は、どれもデータの置き場まで見る"""
    for where, module in LOADERS:
        home, env = _layout()
        code = f"import sys; sys.path.insert(0, sys.argv[1]); import {module}; print('passed')"
        done = _start(env, code, where)
        check(done.returncode == 0 and done.stdout.strip() == "passed", f"{module}: {done.stdout}{done.stderr}")
        _refused(_start({**env, "QUICK_SLIDE_HOME": str(home / ".quick-slide")}, code, where), home, module)


def t_painter_variables_are_removed():
    """描き手の選びに関わる変数は、どの共通部品を読んでも外れる（Codex の端末の中でも同じ結果になる）"""
    for where, module in LOADERS:
        _, env = _layout()
        code = (f"import os, sys; sys.path.insert(0, sys.argv[1]); import {module}, isolated; "
                "print([n for n in isolated.PAINTER_VARS if n in os.environ])")
        done = _start({**env, **{n: "x" for n in isolated.PAINTER_VARS}}, code, where)
        check(done.returncode == 0 and done.stdout.strip() == "[]", f"{module}: {done.stdout}{done.stderr}")


def t_test_files_import_isolation():
    """全部の試験ファイルが、置き場の確かめを読んでいる"""
    bad = isolated.unguarded(ROOT)
    check(not bad, "\n".join(bad))


GUARDED = "import isolated\nisolated.require(run='x')\n"
DIRS = ("core/tests", "skills/demo/tests", "tests")


def _tree(files: dict) -> Path:
    """3 つの置き場に、確かめを読む試験を 1 つずつ置いた root。files で足す・置き換える。"""
    root = tmp()
    for name, body in {**{f"{d}/test_ok.py": GUARDED for d in DIRS}, **files}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(body, encoding="utf-8")
    return root


def t_missing_isolation_import_fails():
    """確かめを読まない試験ファイルを足すと、そのファイルを指して落ちる。入口のスクリプトも 1 で終わる"""
    check(isolated.unguarded(_tree({})) == [], "正しい形を通さない")
    for where in DIRS:
        bad = isolated.unguarded(_tree({f"{where}/test_new.py": "def t_x():\n    pass\n"}))
        check(len(bad) == 1 and bad[0].startswith(f"{where}/test_new.py:"), str(bad))
    check(any(b.startswith("tests:") for b in isolated.unguarded(tmp())), "試験ファイルが無いのに通した")
    root = _tree({"tests/test_new.py": "x = (\n"})
    check("読めない" in isolated.unguarded(root)[0], "構文の誤りを通した")
    (root / "core" / "tests" / "isolated.py").write_bytes((TESTS / "isolated.py").read_bytes())
    done = subprocess.run([sys.executable, "-B", str(root / "core" / "tests" / "isolated.py")], capture_output=True, encoding="utf-8", timeout=60)
    check(done.returncode == 1 and "tests/test_new.py" in done.stderr, f"{done.returncode} {done.stderr}")


def t_comments_and_fake_intermediates_fail():
    """コメント・文字列・条件の中だけの import、require の無い直接の import、正規でない共通部品は認めない"""
    fakes = ("# import isolated\n# isolated.require(run='x')\n",
             '"""\nimport isolated\nisolated.require(run="x")\n"""\n',
             "if True:\n    import isolated\n    isolated.require(run='x')\n",
             "def f():\n    import isolated\n",
             "import isolated\n",
             "from isolated import require\nrequire(run='x')\n",
             "isolated.require(run='x')\nimport isolated\n",
             "import common\n",
             "import helpers\n")
    for body in fakes:
        check(len(isolated.unguarded(_tree({"core/tests/test_new.py": body}))) == 1, f"通した: {body!r}")
    # 共通部品の側が確かめを呼ばなければ、読んでいることにならない。別のフォルダの同じ名前も認めない
    for common_body, where, passed in (("import isolated\n", "core/tests", False), (GUARDED, "core/tests", True), (GUARDED, "tests", False)):
        files = {"core/tests/common.py": common_body, f"{where}/test_new.py": "from common import check\n"}
        check((isolated.unguarded(_tree(files)) == []) is passed, f"{common_body!r} {where}")

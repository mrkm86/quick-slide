"""導入の確かめ（`--doctor`）と入れる（`--setup`）。`skills/quick-slide/scripts/quick_slide_setup.py`。

使い捨ての HOME と、本物の python・node だけの PATH で走らせる（本物の claude・codex は PATH に入れない）。
npm と Chrome を入れる道具（`@puppeteer/browsers`）は偽物にして、ネットワークに出ない。本物を入れる通しは
`test_p5_fresh_machine.py`（任意）。
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import site
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import FAKES, REPO, runnable, temp_dir, windows_base_env

SETUP = REPO / "skills" / "quick-slide" / "scripts" / "quick_slide_setup.py"
FAKE_CODEX = REPO / "skills" / "image-slide" / "tests" / "fake_codex.py"


def tool_dirs(base: Path) -> list[str]:
    """本物の python3・node だけを置いたフォルダ（PATH に入れる。claude・codex は見せない）。

    在りかのフォルダをそのまま入れると、そこにある実物の claude・codex まで見える（Windows の npm は codex.cmd・
    claude.cmd を node.exe と同じフォルダに置く。N17）。Windows は symlink に特権が要るので、`.cmd` の包みにする。
    """
    tools = base / "tools"
    tools.mkdir()
    for name, real in (("python3", sys.executable), ("node", shutil.which("node"))):
        if real is None:
            continue
        if os.name == "nt":
            (tools / f"{name}.cmd").write_text(f'@"{real}" %*\r\n', encoding="oem", newline="")
        else:
            (tools / name).symlink_to(real)
    return [str(tools), "/usr/bin", "/bin"]


class SetupBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = temp_dir(self, "qs-setup-")
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.qs = self.home / ".quick-slide"
        self.fakebin = self.tmp / "bin"
        self.fakebin.mkdir()
        self.tool_dirs = tool_dirs(self.tmp)

    def env(self, **extra: str) -> dict[str, str]:
        env = {**windows_base_env(), "HOME": str(self.home), "USERPROFILE": str(self.home), "PATH": os.pathsep.join([str(self.fakebin), *self.tool_dirs]),
               "LANG": "ja_JP.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(self.tmp),
               "IMAGE_SLIDE_CODEX": runnable(FAKE_CODEX), "FAKE_CODEX_LOG": str(self.tmp / "codex-log"),
               # PATH の外のよくある置き場は探させない（そこにある本物の claude・codex・node を見つけてしまう）
               "QUICK_SLIDE_CLI_DIRS": "",
               # 本物の pip は呼ばせない（no_pip）。HOME・USERPROFILE を差し替えても、この Python の利用者の場所の
               # パッケージは見えるようにする（PYTHONUSERBASE。見えないと診断が「無い」と言い、pip で入れに行く。N19）
               "PYTHONPATH": str(FAKES / "no_pip"),
               "PYTHONUSERBASE": site.getuserbase()}
        env.update(extra)
        return env

    def run_tool(self, *args: str, **extra: str) -> tuple[int, str, dict]:
        r = subprocess.run([sys.executable, str(SETUP), *args], capture_output=True, text=True, env=self.env(**extra),
                           timeout=120, stdin=subprocess.DEVNULL, encoding="utf-8")
        last = json.loads(r.stdout.strip().splitlines()[-1])
        return r.returncode, r.stdout, last

    def checks(self, out: dict) -> dict[str, dict]:
        return {c["id"]: c for c in out["checks"]}


@unittest.skipIf(shutil.which("node") is None, "node が無い")
class DoctorTests(SetupBase):
    def test_doctor_on_a_fresh_home_says_what_is_missing_and_writes_nothing(self) -> None:
        rc, text, out = self.run_tool("--doctor")
        self.assertEqual(rc, 4, text)
        self.assertEqual(out["status"], "doctor")
        c = self.checks(out)
        for key in ("python", "package:python-pptx", "package:lxml", "package:Pillow", "package:PyYAML", "node",
                    "puppeteer-core", "chrome", "codex", "codex_login", "home"):
            self.assertIn(key, c)
        self.assertEqual((c["puppeteer-core"]["level"], c["chrome"]["level"]), ("ng", "ng"))
        self.assertIn(str(self.qs / "engines" / "html-slide"), c["chrome"]["detail"])
        self.assertEqual(c["codex_login"]["level"], "ok", "偽物の codex は ChatGPT でログイン済みと答える")
        self.assertEqual(out["ready"], {"pages": False, "images": False})
        self.assertIn("--setup", out["setup"])
        self.assertIn("足りない", text)
        self.assertFalse(self.qs.exists(), "doctor は何も書かない")
        # 本物の claude・codex の名前の出力（ログインの文）をそのまま出さない
        self.assertNotIn("Logged in", text)

    def test_doctor_sees_tools_given_by_environment(self) -> None:
        nm = self.tmp / "nm" / "node_modules"
        (nm / "puppeteer-core").mkdir(parents=True)
        chrome = self.tmp / "chrome-bin"
        chrome.write_text("", encoding="utf-8")
        rc, text, out = self.run_tool("--doctor", HTML_SLIDE_NODE_MODULES=str(nm), HTML_SLIDE_CHROME=str(chrome))
        c = self.checks(out)
        self.assertEqual((c["puppeteer-core"]["level"], c["puppeteer-core"]["source"]), ("ok", "env"))
        self.assertEqual((c["chrome"]["level"], c["chrome"]["source"]), ("ok", "env"))
        self.assertEqual((rc, out["ready"]), (0, {"pages": True, "images": True}))

    def test_only_pictures_need_the_codex_login(self) -> None:
        nm = self.tmp / "nm" / "node_modules"
        (nm / "puppeteer-core").mkdir(parents=True)
        chrome = self.tmp / "chrome-bin"
        chrome.write_text("", encoding="utf-8")
        rc, text, out = self.run_tool("--doctor", FAKE_CODEX_LOGGEDOUT="1", HTML_SLIDE_NODE_MODULES=str(nm), HTML_SLIDE_CHROME=str(chrome))
        c = self.checks(out)
        self.assertEqual(c["codex_login"]["level"], "ng")
        self.assertIn("codex login", c["codex_login"]["fix"])
        self.assertEqual((rc, out["ready"]), (0, {"pages": True, "images": False}), text)

    def last_line(self, **env: str) -> tuple[str, dict]:
        rc, text, out = self.run_tool("--doctor", **env)
        return next(line for line in text.splitlines() if line.startswith("使えるもの:")), out["ready"]

    def test_last_line_names_what_is_missing(self) -> None:
        nm = self.tmp / "nm" / "node_modules"
        (nm / "puppeteer-core").mkdir(parents=True)
        chrome = self.tmp / "chrome-bin"
        chrome.write_text("", encoding="utf-8")
        ok = {"HTML_SLIDE_NODE_MODULES": str(nm), "HTML_SLIDE_CHROME": str(chrome)}
        no_chrome = {**ok, "HTML_SLIDE_CHROME": str(self.tmp / "none")}
        no_codex = {"IMAGE_SLIDE_CODEX": str(self.tmp / "no-codex")}
        head = "使えるもの: 図解・動きのページ"
        login = "ChatGPT のログイン（codex）"
        cases = [
            (ok, f"{head}（使える）・絵のページ（使える）", (True, True)),
            (no_chrome, f"{head}（まだ: Chrome（headless shell）が必要）・絵のページ（まだ: Chrome（headless shell）が必要）",
             (False, False)),
            ({**ok, **no_codex}, f"{head}（使える）・絵のページ（まだ: codex CLI（絵を描く）が必要。ChatGPT のログインは未確認）",
             (True, False)),
            ({**ok, "FAKE_CODEX_LOGGEDOUT": "1"}, f"{head}（使える）・絵のページ（まだ: {login}が必要）", (True, False)),
            ({**no_chrome, "FAKE_CODEX_LOGGEDOUT": "1"},
             f"{head}（まだ: Chrome（headless shell）が必要）・絵のページ（まだ: Chrome（headless shell）・{login}が必要）",
             (False, False)),
        ]
        for env, line, (pages, images) in cases:
            with self.subTest(line=line):
                self.assertEqual(self.last_line(**env), (line, {"pages": pages, "images": images}))

    def test_inside_codex_it_does_not_tell_to_install_what_may_only_be_hidden(self) -> None:
        """Codex の砂場の中では、入っている codex・claude が見えないことがある。入れる案内の前にターミナルで確かめてもらう。"""
        for marker in ("CODEX_SANDBOX", "CODEX_THREAD_ID"):
            with self.subTest(marker=marker):
                rc, text, out = self.run_tool("--doctor", IMAGE_SLIDE_CODEX="", **{marker: "1"})
                c = self.checks(out)
                self.assertTrue(out["inside_codex"])
                self.assertEqual(c["codex"]["level"], "ng")
                for key in ("codex", "codex_login"):
                    self.assertTrue(c[key]["fix"].startswith("Codex の中からは、入っているものが見えないことがあります"), c[key]["fix"])
                    self.assertIn("--doctor", c[key]["fix"])
                self.assertIn("Codex の中で確かめています", text)
                self.assertIn("Codex の中から見えたものだけでの判断です", text)
        # 外（利用者のターミナル）では、いままでどおり入れ方を言う
        rc, text, out = self.run_tool("--doctor", IMAGE_SLIDE_CODEX="")
        c = self.checks(out)
        self.assertFalse(out["inside_codex"])
        self.assertTrue(c["codex"]["fix"].startswith("`npm install -g @openai/codex`"), c["codex"]["fix"])
        self.assertNotIn("Codex の中で確かめています", text)
        self.assertNotIn("Codex の中から見えたものだけでの判断です", text)

    def test_it_finds_the_clis_outside_path(self) -> None:
        extra = self.tmp / "npm-global"
        extra.mkdir()
        if os.name == "nt":
            (extra / "codex.cmd").write_text("@exit /b 0\r\n", encoding="ascii", newline="")
        else:
            (extra / "codex").write_text("#!/bin/sh\nexit 0\n", encoding="ascii")
            (extra / "codex").chmod(0o755)
        rc, text, out = self.run_tool("--doctor", IMAGE_SLIDE_CODEX="", QUICK_SLIDE_CLI_DIRS=str(extra))
        c = self.checks(out)
        self.assertEqual(c["codex"]["level"], "ok", c["codex"])
        self.assertIn(str(extra), c["codex"]["detail"])


@unittest.skipIf(shutil.which("node") is None, "node が無い")
class SetupTests(SetupBase):
    def fake_npm(self) -> Path:
        """偽物の npm: `install --prefix <P> … puppeteer-core` で <P>/node_modules/puppeteer-core と、Chrome を入れる偽物の
        `.bin/browsers` を作る。呼ばれた引数を書く。"""
        tag_py = textwrap.dedent('''
            import platform, sys
            m = platform.machine().lower()
            if sys.platform == "darwin":
                tag, pre = ("mac-arm64", "mac_arm") if m in ("arm64", "aarch64") else ("mac-x64", "mac")
            elif sys.platform.startswith("win"):
                tag, pre = ("win64", "win64")
            else:
                tag, pre = ("linux64", "linux")
        ''')
        browsers = self.tmp / "browsers.py"
        browsers.write_text("#!" + sys.executable + "\n" + tag_py + textwrap.dedent('''
            import json, os, pathlib
            args = sys.argv[1:]
            pathlib.Path(os.environ["FAKE_NPM_LOG"]).open("a").write(json.dumps(["browsers", *args]) + "\\n")
            assert args[:2] == ["install", "chrome-headless-shell@stable"], args
            root = pathlib.Path(args[args.index("--path") + 1])
            name = "chrome-headless-shell.exe" if sys.platform.startswith("win") else "chrome-headless-shell"
            exe = root / "chrome-headless-shell" / f"{pre}-150.0.1" / f"chrome-headless-shell-{tag}" / name
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text("")
            exe.chmod(0o755)
        '''), encoding="utf-8")
        browsers.chmod(0o755)
        # Windows は shebang のスクリプトを起こせない。本物の npm と同じく .cmd の包みを置く（setup は Windows ではそちらを起こす）
        browsers_cmd = f'@"{sys.executable}" -X utf8 "{browsers}" %*\r\n' if os.name == "nt" else ""
        npm = self.fakebin / "npm"
        npm.write_text("#!" + sys.executable + "\n" + textwrap.dedent(f'''
            import json, os, pathlib, sys
            args = sys.argv[1:]
            pathlib.Path(os.environ["FAKE_NPM_LOG"]).open("a").write(json.dumps(["npm", *args]) + "\\n")
            assert args[0] == "install" and "-g" not in args and "--global" not in args, args
            prefix = pathlib.Path(args[args.index("--prefix") + 1])
            nm = prefix / "node_modules"
            (nm / "puppeteer-core").mkdir(parents=True, exist_ok=True)
            if os.environ.get("FAKE_NPM_FAIL"):
                sys.exit(1)
            (nm / "puppeteer-core" / "package.json").write_text("{{}}")
            (nm / "puppeteer-core" / "index.js").write_text("module.exports = 1")
            (nm / ".bin").mkdir(exist_ok=True)
            link = nm / ".bin" / "browsers"
            link.write_bytes(pathlib.Path({str(browsers)!r}).read_bytes())
            link.chmod(0o755)
            if {bool(browsers_cmd)!r}:
                (nm / ".bin" / "browsers.cmd").write_text({browsers_cmd!r}, encoding="oem", newline="")
        '''), encoding="utf-8")
        npm.chmod(0o755)
        if os.name == "nt":
            (self.fakebin / "npm.cmd").write_text(f'@"{sys.executable}" -X utf8 "{npm}" %*\r\n', encoding="oem", newline="")
        return npm

    def test_setup_without_yes_only_shows_the_plan(self) -> None:
        self.fake_npm()
        rc, text, out = self.run_tool("--setup", FAKE_NPM_LOG=str(self.tmp / "npm-log"))
        self.assertEqual(rc, 4)
        self.assertEqual(out["installed"], [])
        self.assertEqual(out["planned"], ["puppeteer-core", "chrome"])
        self.assertRegex(text, r"(?i)npm(\.cmd)? install --prefix")   # Windows は npm.cmd の包み
        self.assertFalse((self.tmp / "npm-log").exists(), "聞かずに入れない")
        self.assertFalse(self.qs.exists())

    def half_installed(self) -> tuple[Path, dict[str, str]]:
        """途中で終わった導入の形（puppeteer-core の空のフォルダ）と、利用者の別のパッケージ・普通のファイル。"""
        node = self.qs / "engines" / "html-slide" / "node"
        files = {"node_modules/other/index.js": "mine", "mine.txt": "note", "package.json": "{}"}
        for name, text in files.items():
            (node / name).parent.mkdir(parents=True, exist_ok=True)
            (node / name).write_text(text, encoding="utf-8")
        (node / "node_modules" / "puppeteer-core").mkdir()
        return node, files

    def contents(self, folder: Path) -> dict[str, str]:
        return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}

    def test_half_installed_puppeteer_is_detected_and_reinstalled_keeping_the_old_folder(self) -> None:
        self.fake_npm()
        node, files = self.half_installed()
        log = str(self.tmp / "npm-log")
        _, _, out = self.run_tool("--doctor", FAKE_NPM_LOG=log)
        self.assertEqual(self.checks(out)["puppeteer-core"]["level"], "ng")
        rc, text, out = self.run_tool("--setup", "--yes", FAKE_NPM_LOG=log)
        self.assertEqual((rc, self.checks(out)["puppeteer-core"]["level"]), (0, "ok"), text)
        aside, = node.parent.glob("node.before-*")
        self.assertEqual(self.contents(aside), files)
        self.assertTrue((aside / "node_modules" / "puppeteer-core").is_dir())
        self.assertIn(str(aside), text)
        self.assertEqual(list(node.parent.glob("installing-*")), [])

    def test_failed_npm_leaves_the_old_folder_as_it_was(self) -> None:
        self.fake_npm()
        node, files = self.half_installed()
        rc, text, out = self.run_tool("--setup", "--yes", FAKE_NPM_LOG=str(self.tmp / "npm-log"), FAKE_NPM_FAIL="1")
        self.assertEqual(rc, 4, text)
        self.assertEqual(self.contents(node), files)
        self.assertEqual([p.name for p in node.parent.iterdir() if p.name.startswith(("node.", "installing-"))], [])

    def installed_core(self, index: str | None) -> Path:
        """package.json はある puppeteer-core。index は本体（None なら本体が無い）。"""
        node = self.qs / "engines" / "html-slide" / "node"
        core = node / "node_modules" / "puppeteer-core"
        core.mkdir(parents=True)
        (core / "package.json").write_text("{}", encoding="utf-8")
        if index is not None:
            (core / "index.js").write_text(index, encoding="utf-8")
        return node

    def loads(self, node: Path) -> bool:
        core = node / "node_modules" / "puppeteer-core"
        return subprocess.run([shutil.which("node"), "-e", "require(process.argv[1])", str(core)], capture_output=True,
                              timeout=60).returncode == 0

    def test_unloadable_puppeteer_is_reinstalled(self) -> None:
        for what, index in (("本体が無い", None), ("依存が無い", "require('qs-test-missing-dependency')")):
            with self.subTest(what):
                self.fake_npm()
                node = self.installed_core(index)
                log = str(self.tmp / "npm-log")
                _, _, out = self.run_tool("--doctor", FAKE_NPM_LOG=log)
                c = self.checks(out)["puppeteer-core"]
                self.assertEqual(c["level"], "ng")
                self.assertIn("読み込めません", c["detail"])
                rc, text, out = self.run_tool("--setup", "--yes", FAKE_NPM_LOG=log)
                self.assertEqual((rc, self.checks(out)["puppeteer-core"]["level"]), (0, "ok"), text)
                self.assertTrue(self.loads(node))
                aside, = node.parent.glob("node.before-*")
                self.assertTrue((aside / "node_modules" / "puppeteer-core" / "package.json").is_file())
                shutil.rmtree(self.qs)

    def test_loadable_puppeteer_is_left_alone(self) -> None:
        self.installed_core("module.exports = 1")
        _, _, out = self.run_tool("--doctor")
        self.assertEqual(self.checks(out)["puppeteer-core"]["level"], "ok")
        _, _, out = self.run_tool("--setup")             # 聞くだけ（入れる段に puppeteer-core が無い）
        self.assertEqual(out["planned"], ["chrome"])

    def test_without_node_or_with_a_given_folder_the_check_is_as_before(self) -> None:
        node = self.installed_core(None)
        _, _, out = self.run_tool("--doctor", HTML_SLIDE_NODE_MODULES=str(node / "node_modules"))
        self.assertEqual(self.checks(out)["puppeteer-core"]["level"], "ok")
        self.tool_dirs = [d for d in self.tool_dirs if not shutil.which("node", path=d)]
        _, _, out = self.run_tool("--doctor")
        self.assertEqual(self.checks(out)["node"]["level"], "ng")
        self.assertEqual(self.checks(out)["puppeteer-core"]["level"], "ok")

    HANG = "require('fs').writeFileSync(process.env.QS_TEST_PID, String(process.pid)); setInterval(() => {}, 1000)"

    def assert_gone(self, pid_file: Path) -> None:
        sys.path.insert(0, str(REPO / "core"))
        from slidecore import oscompat
        pid = int(pid_file.read_text(encoding="utf-8"))
        end = time.monotonic() + 10
        while oscompat.pid_alive(pid) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertFalse(oscompat.pid_alive(pid), "読み込みの子が残った")

    @unittest.skipIf(os.name == "nt", "Windows は未確認")
    def test_a_load_that_never_returns_is_stopped_at_the_timeout(self) -> None:
        node = self.installed_core(self.HANG)
        sys.path.insert(0, str(SETUP.parent))
        import quick_slide_setup as S
        pid_file = self.tmp / "pid"
        with mock.patch.object(S, "LOAD_TIMEOUT", 3.0), mock.patch.dict(os.environ, {"QS_TEST_PID": str(pid_file)}):
            self.assertFalse(S.unloadable(shutil.which("node"), str(node / "node_modules")))
        self.assert_gone(pid_file)

    @unittest.skipIf(os.name == "nt", "Windows は未確認")
    def test_stopping_the_doctor_leaves_no_child(self) -> None:
        self.installed_core(self.HANG)
        pid_file = self.tmp / "pid"
        p = subprocess.Popen([sys.executable, str(SETUP), "--doctor"], env=self.env(QS_TEST_PID=str(pid_file)),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic() + 60
            while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")) and time.monotonic() < end:
                time.sleep(0.05)
            p.send_signal(signal.SIGTERM)
            self.assertEqual(p.wait(timeout=30), 128 + signal.SIGTERM)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        self.assert_gone(pid_file)

    def test_setup_yes_installs_into_the_quick_slide_home_only(self) -> None:
        self.fake_npm()
        log = self.tmp / "npm-log"
        rc, text, out = self.run_tool("--setup", "--yes", FAKE_NPM_LOG=str(log))
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        engine = self.qs / "engines" / "html-slide"
        self.assertEqual(calls[0][:3], ["npm", "install", "--prefix"])
        self.assertEqual(calls[1][:3], ["browsers", "install", "chrome-headless-shell@stable"])
        # 入れる先は置き場の隣の一時フォルダ。入れたあとで置き場へ移し、一時フォルダは残さない
        for said, name in ((calls[0][3], "node"), (calls[1][-1], "chrome")):
            staged = Path(said)
            self.assertEqual((staged.name, staged.parent.parent), (name, engine.resolve()), said)
            self.assertTrue(staged.parent.name.startswith("installing-"), said)
        self.assertEqual(sorted(p.name for p in engine.iterdir()), ["chrome", "node"])
        self.assertEqual([d["id"] for d in out["installed"]], ["puppeteer-core", "chrome"])
        self.assertTrue(all(d["ok"] for d in out["installed"]), out["installed"])
        c = self.checks(out)
        self.assertEqual((c["puppeteer-core"]["level"], c["puppeteer-core"]["source"]), ("ok", "quick-slide"))
        self.assertEqual((c["chrome"]["level"], c["chrome"]["source"]), ("ok", "quick-slide"))
        self.assertEqual((rc, out["ready"]["pages"]), (0, True))
        # 入れたのは Quick Slide の置き場の中だけ（HOME の直下に .npm・.cache などを作らない＝偽物なので作らない）
        made = sorted(p.name for p in self.home.iterdir())
        self.assertEqual(made, [".quick-slide"])
        # 2 回目は入れるものが無い
        rc2, text2, out2 = self.run_tool("--setup", "--yes", FAKE_NPM_LOG=str(log))
        self.assertEqual(out2["installed"], [])
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 2)

    def test_yes_alone_is_an_input_error(self) -> None:
        rc, _, out = self.run_tool("--yes")
        self.assertEqual((rc, out["code"]), (2, "yes_without_setup"))


if __name__ == "__main__":
    unittest.main()

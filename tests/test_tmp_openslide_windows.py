"""一時の確認（docs/adr/0056）。Windows の CI で結果を見たら、このファイルは消す。

固定した版の `@open-slide/core` が Windows で入り、起動して HTTP で応答するか、`sync:skills` のあとも
別名のスキルが残るか（`.claude/skills` がリンクの場合と写しの場合）を見る。npm の取得にネットワークを使うので、
ふだんは飛ばす。手元で回すときは `QS_TMP_OPENSLIDE=1`。

tests/parallel.py は、成功した組の出力を捨てる。そこで結果はファイルに書き、試験を見つけるだけの親プロセスが、
終わる直前にそのファイルを出す（成功しても失敗しても CI のログに残る）。
"""

from __future__ import annotations

import atexit
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
from slidecore import oscompat as OS  # noqa: E402

VERSION = "2.6.0"
LIMIT = 300  # この試験全体の上限（秒）
RESULT_ENV = "QS_TMP_OPENSLIDE_RESULT"
ENABLED = bool(os.environ.get("QS_TMP_OPENSLIDE")) or (os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true")


def _show(path: str) -> None:
    try:
        said = pathlib.Path(path).read_text(encoding="utf-8")
    except OSError:
        said = "結果のファイルが無い（試験が回らなかった）\n"
    print(f"--- open-slide の一時の確認（{sys.platform}） ---\n{said}--- ここまで ---", flush=True)


if ENABLED and "--worker" not in sys.argv and RESULT_ENV not in os.environ:
    _fd, _path = tempfile.mkstemp(prefix="qs-openslide-", suffix=".txt")
    os.close(_fd)
    os.environ[RESULT_ENV] = _path  # 子の試験プロセスに引き継ぐ
    atexit.register(_show, _path)


def note(line: str) -> None:
    path = os.environ.get(RESULT_ENV)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fetch(url: str) -> tuple[int, str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=10) as r:
        return r.status, r.read().decode("utf-8", "replace")


@unittest.skipUnless(ENABLED, "Windows の CI だけで回す一時の確認")
class OpenSlideOnWindows(unittest.TestCase):
    def setUp(self):
        self.deadline = time.monotonic() + LIMIT
        folder = tempfile.TemporaryDirectory(prefix="qs-openslide-", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.tmp = pathlib.Path(folder.name).resolve()
        home = self.tmp / "home"
        home.mkdir()
        self.env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), npm_config_cache=str(self.tmp / "npm-cache"),
                        npm_config_userconfig=str(home / ".npmrc"), npm_config_update_notifier="false")
        self.logs = 0

    def left(self, most: float) -> float:
        rest = self.deadline - time.monotonic()
        if rest <= 0:
            self.fail(f"全体の上限 {LIMIT} 秒を超えた")
        return min(most, rest)

    def run_tree(self, cmd: list[str], cwd: pathlib.Path, most: float) -> str:
        """子を孫ごと止められる形で起こし、出力（ファイル）を返す。失敗・時間切れは試験の失敗。"""
        self.logs += 1
        log = self.tmp / f"log-{self.logs}.txt"
        with open(log, "wb") as out:
            proc = OS.popen_group(cmd, cwd=cwd, env=self.env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
            try:
                rc = proc.wait(timeout=self.left(most))
            except subprocess.TimeoutExpired:
                rc = None
            finally:
                if proc.poll() is None:
                    OS.kill_group(proc)
                OS.end_group(proc)
        said = log.read_text(encoding="utf-8", errors="replace")
        if rc != 0:
            note(f"NG: {pathlib.Path(cmd[0]).name} の終了コード {rc}\n{said[-2000:]}")
            self.fail(f"{cmd[:3]} が失敗した（{rc}）")
        return said

    def test_install_start_and_sync(self):
        note(f"上限 {LIMIT} 秒 / Python {sys.version.split()[0]}")
        try:
            self.check()
        except BaseException as e:
            note(f"NG: {type(e).__name__}: {e}")
            raise
        note("OK: 全部通った")

    def check(self):
        node, npm = shutil.which("node"), shutil.which("npm")
        self.assertTrue(node and npm, "node と npm が要る")
        note("node " + self.run_tree([node, "--version"], self.tmp, 30).strip())
        work = self.tmp / "work"
        work.mkdir()
        (work / "package.json").write_text('{"name":"w","private":true}\n', encoding="utf-8")
        started = time.monotonic()
        self.run_tree([npm, "install", "--save-exact", "--no-audit", "--no-fund", f"@open-slide/core@{VERSION}"], work, 180)
        core = work / "node_modules" / "@open-slide" / "core"
        self.assertTrue((core / "bin.js").is_file())
        note(f"導入: @open-slide/core {VERSION} を {time.monotonic() - started:.0f} 秒で入れた")
        self.check_server(node, core, work)
        self.check_sync(node, core / "bin.js")

    def check_server(self, node: str, core: pathlib.Path, work: pathlib.Path):
        port = free_port()
        slide = work / "slides" / "qs-mark"
        slide.mkdir(parents=True)
        (slide / "index.tsx").write_text(
            "import type { Page } from '@open-slide/core';\n"
            "const One: Page = () => <div>qs-mark</div>;\n"
            "export default [One] satisfies Page[];\n", encoding="utf-8")
        (work / "open-slide.config.ts").write_text(f"export default {{ port: {port} }};\n", encoding="utf-8")
        log = self.tmp / "dev.txt"
        with open(log, "wb") as out:
            proc = OS.popen_group([node, str(core / "bin.js"), "dev", "-p", str(port)], cwd=work, env=self.env,
                                  stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
            started = time.monotonic()
            got, last = {}, ""
            try:
                end = started + self.left(90)
                while time.monotonic() < end and proc.poll() is None and not got:
                    for host in ("127.0.0.1", "localhost"):
                        try:
                            status, body = fetch(f"http://{host}:{port}/")
                            # 自分の作業場所のサーバかは、置いたスライドを答えるかで見る
                            mine, layout = fetch(f"http://{host}:{port}/__notes?slideId=qs-mark")
                            got[host] = (status, "open-slide" in body, mine, "layout" in layout)
                        except (urllib.error.URLError, OSError) as e:
                            last = f"{host}: {e}"
                    time.sleep(0.5)
            finally:
                OS.kill_group(proc)
                OS.end_group(proc)
        said = log.read_text(encoding="utf-8", errors="replace")
        if not got:
            note(f"NG: {time.monotonic() - started:.0f} 秒待っても HTTP の応答が無い。{last}\n{said[-2000:]}")
            self.fail("open-slide dev が応答しない")
        for host, (status, named, mine, layout) in got.items():
            note(f"起動: http://{host} が {status}（題に open-slide: {named}）/ 置いたスライド {mine}（{layout}）")
            self.assertEqual((status, named, mine, layout), (200, True, 200, True))
        note(f"起動: {time.monotonic() - started:.1f} 秒で応答。応答したのは {'・'.join(got)}")

    def check_sync(self, node: str, cli: pathlib.Path):
        skill = "---\nname: qs-image\ndescription: 見本\n---\n"
        for kind in ("link", "copy"):
            ws = self.tmp / f"skills-{kind}"
            src = ws / ".agents" / "skills" / "qs-image"
            src.mkdir(parents=True)
            (src / "SKILL.md").write_text(skill, encoding="utf-8")
            at = ws / ".claude" / "skills" / "qs-image"
            at.parent.mkdir(parents=True)
            if kind == "link":
                try:
                    os.symlink(os.path.join("..", "..", ".agents", "skills", "qs-image"), at, target_is_directory=True)
                except OSError as e:
                    note(f"sync（link）: リンクが張れない: {e}")
                    continue
            else:
                shutil.copytree(src, at)
            for turn in (1, 2):
                self.run_tree([node, str(cli), "sync:skills"], ws, 60)
                kept = (src / "SKILL.md").is_file() and (at / "SKILL.md").is_file()
                builtin = ws / ".claude" / "skills" / "create-slide"
                note(f"sync（{kind}・{turn} 回目）: qs-image は{'残った' if kept else '消えた'}"
                     f"（.claude 側は{'リンク' if at.is_symlink() else '実フォルダ'}）。"
                     f"組み込みの .claude/skills は{'リンク' if builtin.is_symlink() else '写し'}")
                self.assertTrue(kept)
                self.assertEqual((at / "SKILL.md").read_text(encoding="utf-8"), skill)
                self.assertEqual(at.is_symlink(), kind == "link")
                self.assertTrue((builtin / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()

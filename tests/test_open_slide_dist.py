"""`open-slide/`（上流の core の取り込み）の dist と配布ファイル（tools/open_slide_dist.py）。

速い試験はネットワークも npm も使わず、記録との照合と、作り直しの手順（偽物のコマンド）を見る。
`QUICK_SLIDE_OPEN_SLIDE_E2E=1` のときは、本物で作り直して dist とバイトで比べ、`npm pack` した tarball を
空の作業場所に入れて `open-slide dev` が 200 を返すところまで通す（ネットワークと Node が要る）。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from helpers import temp_dir

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("open_slide_dist", ROOT / "tools" / "open_slide_dist.py")
od = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = od
spec.loader.exec_module(od)  # type: ignore[union-attr]


# 上流の根の LICENSE（改行は .gitattributes で LF）。許諾の本文・条件・免責の基準にするので、中身を固定する
LICENSE_SHA256 = "c9d162644eab18fee59327c901e0b94dcc34f5bdc68c513b92c6d938aa96052f"
# 第三者の表示（open-slide/LICENSE.third-party.md）の節と、その節に無くてはならない著作権の行
NOTICE_SECTIONS = {"shadcn/ui": "Copyright (c) 2023 shadcn", "svgl": "Copyright (c) 2022 Pablo Hdez"}
# 上流から切り出した木（2.6.0）。取り込みを更新したら、docs/UPSTREAM.md の値とそろえて直す
UPSTREAM_TREE = "89a5e1aef2304059f08a1c9e02296b5e4b0fc73d"
# このリポで足したファイルと、直したファイル（docs/adr/0066）。dist は src から作り直す物なので別に見る
ADDED = {"LICENSE", "LICENSE.third-party.md"}
CHANGED = {f"src/{name}" for name in (
    "app/index.html", "app/lib/use-document-title.ts", "app/favicon.svg", "app/favicon.ico", "app/assets/open-slide.svg",
    "locale/en.ts", "locale/ja.ts", "locale/es.ts", "locale/zh-cn.ts", "locale/zh-tw.ts",
    "app/components/sidebar/sidebar-footer.tsx", "app/components/command/command-menu.tsx", "app/app.tsx",
    "vite/api-plugin.ts", "app/lib/sdk.ts", "app/routes/home.tsx")}


def mit_terms(text: str) -> str:
    """MIT の `Permission is hereby granted` から末尾まで。空白と改行は 1 つの空白にそろえる。"""
    return " ".join(text[text.index("Permission is hereby granted"):].split())


def notice_problems(notices: str) -> list[str]:
    """節ごとに、著作権の行と許諾の全文があるかを見る（どちらの原典も、本文は open-slide/LICENSE と同じ）。"""
    terms = mit_terms((od.PACKAGE / "LICENSE").read_text(encoding="utf-8"))
    sections = {part.splitlines()[0]: part for part in notices.replace("\r\n", "\n").split("\n## ")[1:]}
    problems = []
    for name, copyright_line in NOTICE_SECTIONS.items():
        section = sections.get(name, "")
        if copyright_line not in section.splitlines():
            problems.append(f"{name}: 著作権の行が無い")
        if terms not in " ".join(section.split()):
            problems.append(f"{name}: 許諾の全文が無い")
    return problems


class FastTests(unittest.TestCase):
    def copy(self) -> tuple[Path, Path]:
        tmp = temp_dir(self)
        package, record = tmp / "open-slide", tmp / "record.json"
        shutil.copytree(od.PACKAGE, package, ignore=shutil.ignore_patterns("node_modules"))
        shutil.copy(od.RECORD, record)
        return package, record

    def test_third_party_notices_travel_with_the_package(self) -> None:
        self.assertEqual(hashlib.sha256((od.PACKAGE / "LICENSE").read_bytes()).hexdigest(), LICENSE_SHA256)
        self.assertEqual(notice_problems((od.PACKAGE / "LICENSE.third-party.md").read_text(encoding="utf-8")), [])

    def test_a_cut_in_either_notice_is_reported(self) -> None:
        text = (od.PACKAGE / "LICENSE.third-party.md").read_text(encoding="utf-8")
        head, *sections = text.split("\n## ")
        self.assertEqual([part.splitlines()[0] for part in sections], list(NOTICE_SECTIONS))
        for i, name in enumerate(NOTICE_SECTIONS):
            for start in ("Permission is hereby granted", "The above copyright notice", 'THE SOFTWARE IS PROVIDED "AS IS"'):
                paragraphs = sections[i].split("\n\n")
                kept = [p for p in paragraphs if not p.startswith(start)]
                self.assertEqual(len(kept), len(paragraphs) - 1, f"{name}: {start}")
                cut = [*sections[:i], "\n\n".join(kept), *sections[i + 1:]]
                self.assertEqual(notice_problems("\n## ".join([head, *cut])), [f"{name}: 許諾の全文が無い"], start)

    def test_only_the_listed_upstream_files_are_changed(self) -> None:
        def git(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8")

        if not (ROOT / ".git").exists() or git("cat-file", "-e", f"{UPSTREAM_TREE}^{{tree}}").returncode:
            self.skipTest("上流の切り出した木が無い（配った写し・浅い clone）")
        upstream = {line.split("\t")[1]: line.split()[2] for line in git("ls-tree", "-r", UPSTREAM_TREE).stdout.splitlines()}
        here = {line.split("\t")[1].removeprefix("open-slide/"): line.split()[1]
                for line in git("ls-files", "-s", "open-slide").stdout.splitlines()}
        upstream, here = ({k: v for k, v in files.items() if not k.startswith("dist/")} for files in (upstream, here))
        self.assertEqual(sorted(upstream.keys() - here.keys()), [], "消したファイル")
        self.assertEqual(here.keys() - upstream.keys(), ADDED, "足したファイル")
        self.assertEqual({k for k in upstream.keys() & here.keys() if upstream[k] != here[k]}, CHANGED, "直したファイル")

    def test_no_screen_text_in_the_locales_has_the_upstream_name(self) -> None:
        """画面の試験で出せない状態（失敗時・条件付き表示）の文も、言語ファイルの全部の行で確かめる。"""
        files = sorted((od.PACKAGE / "src" / "locale").glob("*.ts")) + sorted((od.PACKAGE / "dist").glob("zh-tw-*.js"))   # 文の実体はこの chunk
        self.assertGreaterEqual(len(files), 6)
        self.assertIn("appTitle", files[-1].read_text(encoding="utf-8"))
        found = [f"{f.name}: {line.strip()}" for f in files for line in f.read_text(encoding="utf-8").splitlines()
                 if re.search(r"open[ -]?slide", line, re.I) and not line.lstrip().startswith(("import", "export", "//"))]
        self.assertEqual(found, [])

    def test_dist_matches_the_record(self) -> None:
        self.assertEqual(od.check(), [])

    def test_a_change_in_source_or_dist_is_reported(self) -> None:
        package, record = self.copy()
        with (package / "src" / "index.ts").open("a", encoding="utf-8") as f:
            f.write("// 手を入れた\n")
        self.assertIn("入力", " ".join(od.check(package, record)))

        package, record = self.copy()
        with (package / "dist" / "index.js").open("a", encoding="utf-8") as f:
            f.write("// 手を入れた\n")
        (package / "dist" / "extra.js").write_text("", encoding="utf-8")
        (package / "dist" / "index.d.ts").unlink()
        self.assertEqual(od.check(package, record),
                         ["dist: 無い index.d.ts", "dist: 記録に無い extra.js", "dist: 中身が違う index.js"])

    def test_dist_is_tracked(self) -> None:
        if not (ROOT / ".git").exists():
            self.skipTest("git の作業コピーではない（配った写し）")
        out = subprocess.run(["git", "ls-files", "open-slide/dist"], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout
        self.assertEqual(sorted(out.split()), sorted(f"open-slide/dist/{name}" for name in od.hashes(od.PACKAGE / "dist")))

    def test_build_pins_the_tools_in_a_copy_only(self) -> None:
        tmp = temp_dir(self)
        before = (od.PACKAGE / "package.json").read_bytes()
        calls = []
        with mock.patch.object(od, "run", lambda cmd, cwd, timeout: calls.append((cmd, cwd))), \
                mock.patch.object(od.shutil, "which", lambda name: f"/fake/{name}"):
            made = od.build(tmp)
        self.assertEqual(made, tmp / "package" / "dist")
        self.assertEqual([cmd[:2] for cmd, _ in calls],
                         [["/fake/npm", "install"], ["/fake/node", str(tmp / "package" / "node_modules" / "tsdown" / "dist" / "run.mjs")]])
        self.assertIn("--ignore-scripts", calls[0][0])
        self.assertEqual({cwd for _, cwd in calls}, {tmp / "package"})
        manifest = json.loads((tmp / "package" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual({k: manifest["devDependencies"][k] for k in od.TOOLS}, od.TOOLS)
        self.assertEqual(manifest["overrides"], od.TOOLS)
        self.assertEqual((od.PACKAGE / "package.json").read_bytes(), before)
        self.assertFalse((tmp / "package" / "dist").exists())

    def test_verify_fails_when_the_rebuilt_dist_differs(self) -> None:
        def fake_build(work: Path) -> Path:
            shutil.copytree(od.PACKAGE / "dist", work / "dist")
            (work / "dist" / "index.js").write_text("違う\n", encoding="utf-8")
            return work / "dist"

        with mock.patch.object(od, "build", fake_build), mock.patch("sys.stderr") as err:
            self.assertEqual(od.main(["verify"]), 1)
        self.assertIn("中身が違う index.js", "".join(c.args[0] for c in err.write.call_args_list))

    def test_run_reports_failure_and_timeout(self) -> None:
        tmp = temp_dir(self)
        with self.assertRaisesRegex(SystemExit, "失敗（3）"):
            od.run([sys.executable, "-c", "raise SystemExit(3)"], tmp, 30)
        with self.assertRaisesRegex(SystemExit, "時間切れ"):
            od.run([sys.executable, "-c", "import time; time.sleep(60)"], tmp, 0.5)


@unittest.skipUnless(os.environ.get("QUICK_SLIDE_OPEN_SLIDE_E2E") == "1", "QUICK_SLIDE_OPEN_SLIDE_E2E=1 のときだけ（ネットワークと Node を使う）")
class RealTests(unittest.TestCase):
    def test_rebuild_pack_install_and_serve(self) -> None:
        tmp = temp_dir(self, "qs-open-slide-")
        home, ws, packed = tmp / "home", tmp / "ws", tmp / "packed"
        for d in (home, ws, packed):
            d.mkdir()
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "npm_config_cache": str(tmp / "npm-cache")}

        def sh(cmd: list[str], cwd: Path) -> str:
            r = subprocess.run([shutil.which(cmd[0]), *cmd[1:]], cwd=cwd, env=env, capture_output=True, encoding="utf-8",
                               errors="replace", timeout=900, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, f"{cmd}: {r.stdout[-2000:]} {r.stderr[-2000:]}")
            return r.stdout

        # 1. src から作り直した dist が、追跡している dist とバイトで一致する
        sh([sys.executable, str(ROOT / "tools" / "open_slide_dist.py"), "verify"], ROOT)
        # 2. 追跡している dist のまま tarball にする（出力は一時フォルダへ）
        sh(["npm", "pack", "--ignore-scripts", "--pack-destination", str(packed), str(od.PACKAGE)], tmp)
        [tarball] = packed.glob("*.tgz")
        with tarfile.open(tarball) as tar:
            names = tar.getnames()
            for name in ("LICENSE", "LICENSE.third-party.md"):
                self.assertEqual(tar.extractfile(f"package/{name}").read(), (od.PACKAGE / name).read_bytes(), name)
            notices = tar.extractfile("package/LICENSE.third-party.md").read().decode("utf-8")
        self.assertEqual(notice_problems(notices), [])
        self.assertEqual(sorted(n.removeprefix("package/dist/") for n in names if n.startswith("package/dist/")),
                         sorted(od.hashes(od.PACKAGE / "dist")))
        # 3. 空の作業場所に入れて、画面が開く
        (ws / "package.json").write_text('{"private": true}\n', encoding="utf-8")
        sh(["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", str(tarball)], ws)
        lock = json.loads((ws / "package-lock.json").read_text(encoding="utf-8"))
        resolved = lock["packages"]["node_modules/@open-slide/core"]["resolved"]
        self.assertTrue(resolved.startswith("file:"), resolved)   # 公開の registry の版ではない
        self.assertEqual(self.serve(ws, env, tmp / "dev.log"), 200)
        sys.stderr.write(f"\nOPEN-SLIDE-E2E tarball={tarball.name} bytes={tarball.stat().st_size} files={len(names)} http=200\n")

    def serve(self, ws: Path, env: dict, log: Path) -> int:
        """`open-slide dev` を起こして `/` の状態を返す。自分で起こしたプロセスだけを止める。"""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        with log.open("wb") as out:
            proc = od.OS.popen_group([shutil.which("node"), "node_modules/@open-slide/core/bin.js", "dev", "--port", str(port), "--no-skills-check"],
                                     cwd=str(ws), env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline and proc.poll() is None:
                    try:
                        with urllib.request.urlopen(f"http://localhost:{port}/", timeout=20) as r:
                            return r.status
                    except OSError:
                        time.sleep(0.3)
            finally:
                od.OS.kill_group(proc)
                od.OS.end_group(proc)
        self.fail(f"dev が開かない: {log.read_text(encoding='utf-8', errors='replace')[-2000:]}")


if __name__ == "__main__":
    unittest.main()

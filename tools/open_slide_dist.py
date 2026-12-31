#!/usr/bin/env python3
"""`open-slide/dist` を作り直し、追跡しているものと照らす（標準ライブラリだけ）。

    python3 tools/open_slide_dist.py check    # 記録（tools/open_slide_dist.json）とハッシュを照らす。ネットワークは使わない
    python3 tools/open_slide_dist.py verify   # src から作り直して、dist とバイトで比べる（ネットワークと Node が要る）
    python3 tools/open_slide_dist.py update   # 作り直して dist と記録を書き換える（上流を取り込んだあとに使う）

ビルドは `open-slide/` の写し（一時フォルダ）の中で行い、道具の版は写しの package.json だけに固定する。
`open-slide/` の中には node_modules も tarball も残さない。決まりは docs/adr/0062-open-slide-in-this-repo.md。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
from slidecore import oscompat as OS  # noqa: E402

PACKAGE = ROOT / "open-slide"
RECORD = ROOT / "tools" / "open_slide_dist.json"
# 2.6.0 の公開物と dist がバイトで一致する組（上流の pnpm-lock の版）
TOOLS = {"tsdown": "0.22.14", "rolldown": "1.2.5", "typescript": "7.0.2"}
# dist を作るときに読む入力
INPUTS = ("src", "tsdown.config.ts", "tsconfig.json", "package.json")


def hashes(base: Path, names: tuple[str, ...] = ("",)) -> dict[str, str]:
    """`base` の下の `names`（ファイルかフォルダ）の、相対パス → SHA-256。"""
    out = {}
    for name in names:
        top = base / name
        for path in [top] if top.is_file() else sorted(top.rglob("*")):
            if path.is_file() and path.name != ".DS_Store":
                out[path.relative_to(base).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def digest(files: dict[str, str]) -> str:
    """ファイルの集まり全体で 1 つの SHA-256（名前と中身のどちらが変わっても変わる）。"""
    return hashlib.sha256("".join(f"{name}\0{files[name]}\n" for name in sorted(files)).encode("utf-8")).hexdigest()


def differences(want: dict[str, str], got: dict[str, str], what: str) -> list[str]:
    return ([f"{what}: 無い {name}" for name in sorted(want.keys() - got.keys())]
            + [f"{what}: 記録に無い {name}" for name in sorted(got.keys() - want.keys())]
            + [f"{what}: 中身が違う {name}" for name in sorted(want.keys() & got.keys()) if want[name] != got[name]])


def check(package: Path = PACKAGE, record: Path = RECORD) -> list[str]:
    saved = json.loads(record.read_text(encoding="utf-8"))
    return (([] if saved["tools"] == TOOLS else ["道具の版が記録と違う"])
            + ([] if saved["inputs"] == digest(hashes(package, INPUTS)) else ["入力（src・設定・package.json）が記録と違う。update で作り直す"])
            + differences(saved["dist"], hashes(package / "dist"), "dist"))


def run(cmd: list[str], cwd: Path, timeout: float) -> None:
    """子を自分の組で起こして待つ。落ちたら・時間が切れたら、出力を付けて失敗にする。"""
    try:
        r = OS.run_group(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"時間切れ（{timeout:.0f} 秒）: {' '.join(cmd)}")
    except OS.StopFailed as e:
        raise SystemExit(str(e))
    if r.returncode:
        raise SystemExit(f"失敗（{r.returncode}）: {' '.join(cmd)}\n{r.stdout.decode('utf-8', 'replace')[-3000:]}")


def pinned(manifest: dict) -> dict:
    """写しの package.json に、道具の版を固定する（`open-slide/` の本物は変えない）。"""
    dev = {**manifest.get("devDependencies", {}), **TOOLS}
    dev.pop("@playwright/test", None)   # 試験の道具。ビルドには要らない
    return {**manifest, "devDependencies": dev, "overrides": {**manifest.get("overrides", {}), **TOOLS}}


def build(work: Path, package: Path = PACKAGE) -> Path:
    """`work` に写して作り直し、できた dist の場所を返す。"""
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        raise SystemExit("node と npm が要ります")
    copy = work / "package"
    shutil.copytree(package, copy, ignore=shutil.ignore_patterns("node_modules", "dist"))
    manifest = copy / "package.json"
    manifest.write_text(json.dumps(pinned(json.loads(manifest.read_text(encoding="utf-8"))), indent=2) + "\n",
                        encoding="utf-8", newline="\n")
    run([npm, "install", "--ignore-scripts", "--no-audit", "--no-fund"], copy, 600)
    run([node, str(copy / "node_modules" / "tsdown" / "dist" / "run.mjs")], copy, 300)
    return copy / "dist"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=("check", "verify", "update"))
    cmd = p.parse_args(argv).cmd
    restore = OS.exit_on_stop()      # 止められても、ビルドの子の組を止めて、一時フォルダを消して終わる
    try:
        return _main(cmd)
    finally:
        restore()


def _main(cmd: str) -> int:
    if cmd == "check":
        problems = check()
    else:
        with tempfile.TemporaryDirectory(prefix="open-slide-dist-", ignore_cleanup_errors=True) as tmp:
            made = build(Path(tmp))
            if cmd == "verify":
                problems = differences(hashes(made), hashes(PACKAGE / "dist"), "dist")
            else:
                shutil.rmtree(PACKAGE / "dist", ignore_errors=True)
                shutil.copytree(made, PACKAGE / "dist")
                record = {"tools": TOOLS, "inputs": digest(hashes(PACKAGE, INPUTS)), "dist": hashes(PACKAGE / "dist")}
                RECORD.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
                problems = []
    for line in problems:
        print(line, file=sys.stderr)
    if not problems:
        print(f"{cmd}: ok（ファイル {len(hashes(PACKAGE / 'dist'))} 個）")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

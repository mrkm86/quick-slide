#!/usr/bin/env python3
"""段ごとの状態のデータ（JSON）から、open-slide のページの `:has()` の CSS を作る。標準ライブラリだけで書く。

    python3 steps_css.py states.json     # `-` は標準入力。CSS は標準出力

入力の形と、ページへの貼り方は ../references/open-slide.md。値は作者が書いたものを信じて出す（CSS の文法は確かめない）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
PROPERTY = re.compile(r"[a-z-]+")
TIME = re.compile(r"0|(\d+(\.\d+)?|\.\d+)m?s")
# 宣言や規則の外へ出る字と、貼り先のテンプレート文字列を壊す字
FORBIDDEN = (";", "{", "}", "\n", "\r", "`", "\\", "${", "/*")


class StepsCssError(ValueError):
    pass


def _fail(where: str, why: str):
    raise StepsCssError(f"{where}: {why}")


def _name(value: object, where: str) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        _fail(where, f"class 名は英字か _ で始まる英数字・_・- だけ: {value!r}")
    return value


def _mapping(value: object, where: str) -> dict:
    if not isinstance(value, dict) or not value:
        _fail(where, "空でないオブジェクトで書く")
    return value


def _value(prop: str, value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(where, f"値は空でない文字列で書く: {value!r}")
    if any(c in value for c in FORBIDDEN):
        _fail(where, f"値に使えない字がある（; {{ }} 改行 ` \\ ${{ /*）: {value!r}")
    if prop in ("transition-duration", "transition-delay") and not TIME.fullmatch(value):
        _fail(where, f"時間は 0 か、300ms・0.3s の形: {value!r}")
    if prop == "opacity":
        try:
            ok = 0 <= float(value) <= 1
        except ValueError:
            ok = False
        if not ok:
            _fail(where, f"opacity は 0〜1 の数: {value!r}")
    return value


def generate(data: dict) -> str:
    """CSS を返す。段の小さい順に並べる（詳細度が同じなので、後の段の規則が前の段を上書きする）。"""
    if not isinstance(data, dict) or set(data) != {"root", "markers", "elements"}:
        _fail("入力", "キーは root・markers・elements の 3 つ")
    root = _name(data["root"], "root")
    markers = data["markers"]
    if not isinstance(markers, list) or not markers:
        _fail("markers", "空でない配列で書く")
    for i, marker in enumerate(markers):
        _name(marker, f"markers[{i}]")
    if len(set(markers)) != len(markers):
        _fail("markers", "同じ名前が 2 回ある")

    rules: list[tuple[int, str]] = []
    for element, states in _mapping(data["elements"], "elements").items():
        where = f"elements.{element}"
        _name(element, where)
        if element == root or element in markers:
            _fail(where, "部品の class 名は、root・段の印と別にする")
        seen: set[int] = set()
        for key, declarations in _mapping(states, where).items():
            at = f"{where}.{key}"
            if not re.fullmatch(r"[1-9][0-9]*", str(key)) or not int(key) <= len(markers):
                _fail(at, f"段番号は 1〜{len(markers)}")
            step = int(key)
            if step in seen:
                _fail(at, "同じ段が 2 回ある")
            seen.add(step)
            lines = []
            for prop, value in _mapping(declarations, at).items():
                if not isinstance(prop, str) or not PROPERTY.fullmatch(prop):
                    _fail(at, f"プロパティ名は英小文字と - だけ: {prop!r}")
                lines.append(f"  {prop}: {_value(prop, value, f'{at}.{prop}')};\n")
            selector = f'.{root}:has([data-osd-step="revealed"] > .{markers[step - 1]}) .{element}'
            rules.append((step, f"{selector} {{\n{''.join(lines)}}}\n"))
    return "".join(rule for _, rule in sorted(rules, key=lambda r: r[0]))      # 安定な並べ替え: 同じ段は入力順


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    keys = [k for k, _ in pairs]
    again = next((k for k in keys if keys.count(k) > 1), None)
    if again is not None:
        _fail("入力", f"同じキーが 2 回ある: {again!r}")
    return dict(pairs)


def main(argv: list[str] | None = None) -> int:
    sys.stdin.reconfigure(encoding="utf-8")
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(encoding="utf-8", newline="\n")
    ap = argparse.ArgumentParser(description="段ごとの状態の JSON から、open-slide のページの CSS を作る")
    ap.add_argument("file", help="JSON のファイル（- は標準入力）")
    args = ap.parse_args(argv)
    name = "標準入力" if args.file == "-" else args.file
    try:
        if args.file == "-":
            text = sys.stdin.read()
        else:
            with open(args.file, encoding="utf-8-sig") as f:
                text = f.read()
        css = generate(json.loads(text, object_pairs_hook=_no_duplicates))
    except StepsCssError as e:       # 下の 3 つは ValueError の仲間なので、ValueError より先に分ける
        why = str(e)
    except json.JSONDecodeError as e:
        why = f"JSON として読めません（{e.lineno} 行目の {e.colno} 文字目。途中で切れていないか確かめてください）"
    except UnicodeDecodeError:
        why = "UTF-8 の文字ではありません。UTF-8 で保存し直してください"
    except ValueError:
        why = "JSON の値を読めません。入力を確かめてください"
    except OSError as e:
        if isinstance(e, FileNotFoundError):
            why = "ファイルがありません（パスを確かめてください）"
        # Windows はフォルダを開くと PermissionError になるので、権限より先に見る
        elif isinstance(e, IsADirectoryError) or (args.file != "-" and os.path.isdir(args.file)):
            why = "フォルダです。JSON のファイルを渡してください"
        elif isinstance(e, PermissionError):
            why = "読めません（権限）"
        else:
            why = f"読めません（{' '.join(str(e).splitlines())}）"
    else:
        sys.stdout.write(css)
        return 0
    print(f"NG: {name}: {why}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.dont_write_bytecode = True     # 置いた場所（配る物の中）に __pycache__ を残さない
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "core"))
    from slidecore import oserrors     # generate だけを使う側は、芯を読まない
    oserrors.close_uncaught()
    sys.exit(main())

#!/usr/bin/env python3
"""監査（機械で見る分）: 付表（core/MATRIX.md）が、いまのコードと食い違っていないか。

    python3 core/audit/audit.py            見るだけ。食い違いがあれば 1 行ずつ出して rc=2、無ければ 0
    python3 core/audit/audit.py --write    付表（core/MATRIX.md）を作り直してから見る

付表の中身の正本は viewpoints.json（18 観点 × 3 つの描き方＋芯）。件数の {名前} は、ここで毎回コードから数える。
これより大きくしない（core/PRINCIPLES.md「いちばん上の方針」）。中身が芯に置くべきものか・芯の決まりを弱めていないかは、機械では決められない。読む手順は READING.md。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
WAYS = {"html": "html-slide", "image": "image-slide", "motion": "motion-slide"}
STATES = {"core": ("🟦", "共通の芯を使う"), "own": ("🟨", "枠は同じで、中身は自前"), "off": ("🟥", "そろっていない"), "nature": ("⬜", "そろわない（描き方の性質）")}


def read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def chapters(root: Path, rel: str) -> list[str]:
    return re.findall(r"^\| ([A-Z]-\d+) \|", read(root, rel), re.M)


def counts(root: Path) -> dict:
    """付表に出す件数。どれもコードか置き場から数える。"""
    sys.path[:0] = [str(root / "core"), str(root / "skills" / "image-slide" / "scripts")]
    from slidecore import checks, cli, edit, imagegen, layers, modes, outputs, palette, tastes
    import styles
    motion, player = read(root, "core/web/motion.js"), read(root, "skills/motion-slide/player/player.js")
    says = read(root, "core/references/checks.md")
    named = lambda h: {n for ln in says.split(f"## {h}\n", 1)[1].split("\n## ", 1)[0].splitlines() if ln.startswith("| `") for n in re.findall(r"`([a-z-]+)`", ln.split("|")[1])}
    err = named("誤り") & set(checks.RULES)
    warn = (named("警告") & set(checks.RULES)) - err
    types, core = json.loads(read(root, "skills/image-slide/dictionary/types.json"))["items"], list((root / "core/dictionary").glob("*.html"))
    lines = lambda text, a, b, pat: len(re.findall(pat, text.split(a)[1].split(b)[0], re.M))
    fb = lambda rel: len(re.findall(r"^## ", read(root, rel), re.M))
    return {"attrs": len(layers.TIME), "starts": len(re.findall(r'"data-', re.search(r"var STARTS = \[(.*?)\]", motion)[1])), "enters": lines(motion, "var ENTER = {", "};", r"^    [a-z]+: \[") + 2,      # draw・type は表の外で動く
            "sounds": lines(player, "var SOUNDS = {", "\n  };", r"^    [a-z]+: function"), "player": len(modes.PLAYER), "tempo": len(tastes.MOTION),
            "c": sum(x[0] == "C" for x in chapters(root, "core/INSPECTION.md")), "e": sum(x[0] == "E" for x in chapters(root, "core/INSPECTION.md")),
            "i": len(chapters(root, "skills/image-slide/INSPECTION.md")), "m": len(chapters(root, "skills/motion-slide/INSPECTION.md")),
            "rules": len(checks.RULES), "err": len(err), "warn": len(warn), "info": len(checks.RULES) - len(err) - len(warn),
            "recipes": len(core), "types": len(types), "linked": sum("of" in t for t in types), "entries": len(core) + sum("of" not in t for t in types),
            "moving": len(list((root / "skills/motion-slide/dictionary").glob("*.html"))), "phrases": len(json.loads(read(root, "core/dictionary/phrases.json"))["items"]),
            "roles": len(palette.ROLES), "derived": len(palette.DERIVED), "vars": len(tastes.VARS), "tastes": len(tastes.bundled()), "styles": len(styles.BUILTIN), "looks": len(styles.IMAGE_LOOKS),
            "fbc": fb("core/FEEDBACK.md"), "fbi": fb("skills/image-slide/FEEDBACK.md"), "fmts": len(outputs.FORMATS), "subs": len(cli.parser()._subparsers._group_actions[0].choices), "keep": edit.KEEP,
            "par": imagegen.PARALLEL, "refs": imagegen.MAX_REFS}


def matrix(rows: list[dict], n: dict) -> str:
    """付表（Markdown）。"""
    def cell(x: dict, core: bool) -> str:
        mark, name = STATES[x["state"]]
        name = "芯が持つ" if core and x["state"] == "core" else name
        out = [f"{mark} **{name}**", x["text"], f"件数: {x['count'].format(**n)}" if x.get("count") else "", *(f"`{p}`" for p in x["paths"])]
        if x.get("old"):
            out += [f"🟪 **古い口**: {x['old']['text']}", *(f"`{p}`" for p in x["old"]["paths"])]
        return "<br>".join(t for t in out if t)
    sums = {s: sum(r[w]["state"] == s for r in rows for w in WAYS) for s in STATES}
    out = ["# 付表: 18 観点 × 3 つの描き方", "", "> [全体の方針](PRINCIPLES.md) の付表。**手で直さない。** 中身は [`audit/viewpoints.json`](audit/viewpoints.json) に書き、`python3 core/audit/audit.py --write` で作り直す。", "",
           f"{len(rows) * len(WAYS)} マスのうち、" + "・".join(f"{m} {name} {sums[s]}" for s, (m, name) in STATES.items()) + f"。🟪 古い呼び方のために残してある所が {sum('old' in r[w] for r in rows for w in WAYS)} マス。", "",
           "| 観点 | 図解（html-slide） | 1 枚の絵（image-slide） | 動き（motion-slide） | 共通の芯（core） |", "|---|---|---|---|---|"]
    out += [f"| **{r['name']}**<br>{r['what']} | " + " | ".join([*(cell(r[w], False) for w in WAYS), cell(r["core"], True)]) + " |" for r in rows]
    return "\n".join(out) + "\n"


def audit(root: Path = ROOT, write: bool = False) -> list[str]:
    """食い違いの並び（無ければ空）。"""
    rows = json.loads(read(root, "core/audit/viewpoints.json"))["viewpoints"]
    out = [f"付表「{r['name']}」の {w} の根拠が無い: {p}" for r in rows for w in (*WAYS, "core") for p in r[w]["paths"] + (r[w].get("old") or {}).get("paths", []) if not (root / p).exists()]
    now, f = matrix(rows, counts(root)), root / "core/MATRIX.md"
    if write:
        f.write_text(now, encoding="utf-8", newline="\n")
    elif not f.is_file() or f.read_text(encoding="utf-8") != now:
        out.append("core/MATRIX.md が、いまのコードと viewpoints.json から作ったものと違う。中身を確かめて `python3 core/audit/audit.py --write`")
    return out


def main(argv: list[str]) -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", newline="\n")
    if set(argv) - {"--write"}:
        print(__doc__)
        return 0 if set(argv) <= {"-h", "--help"} else 2
    found = audit(write="--write" in argv)
    for x in found:
        print(f"食い違い: {x}")
    print(f"監査: 食い違い {len(found)} 件（機械で見る分。読んで決める分は core/audit/READING.md）")
    return 2 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

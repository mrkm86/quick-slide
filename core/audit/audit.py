#!/usr/bin/env python3
"""監査（機械で見る分）: 全体の方針（core/PRINCIPLES.md）と、いまのコードが食い違っていないか。

    python3 core/audit/audit.py            見るだけ。食い違いがあれば 1 行ずつ出して rc=2、無ければ 0
    python3 core/audit/audit.py --write    付表（core/MATRIX.md）を作り直してから見る

付表の中身の正本は viewpoints.json（18 観点 × 3 つの描き方＋芯）。件数の {名前} は、ここで毎回コードから数える。
中身が芯に置くべきものか・芯の決まりを弱めていないかは、機械では決められない。読む手順は READING.md。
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
# 描き方のフォルダの直下に置いてよい名前 → 付表のどの観点のものか（空は、どの描き方にもある入れ物）。ここに無い置き場は、芯に提案してから足す
PLACES = {"SKILL.md": "", "references": "", "scripts": "", "docs": "", "INSPECTION.md": "検品の基準", "FEEDBACK.md": "指摘の記録", "dictionary": "見せ方の知識", "learn": "学ぶ仕組み", "tests": "テスト",
          "player": "時間", "themes": "ブランド", "templates": "調子", "examples": "正本", "config.example.yaml": "置き場"}
SHARED = {"title", "choose", "avoid", "composition", "applications", "final", "max_parts", "order", "on_page", "replace"}      # 辞書の 1 件の、芯の部分
OWN = {"image": {"id", "of"}, "motion": {"motion_orders", "pause"}}                                                              # 描き方の側だけの項目


def read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def items(root: Path) -> list[dict]:
    return json.loads(read(root, "skills/image-slide/dictionary/types.json"))["items"]


def chapters(root: Path, rel: str) -> list[str]:
    return re.findall(r"^\| ([A-Z]-\d+) \|", read(root, rel), re.M)


def head(f: Path) -> dict:
    """見本の先頭のコメントの {項目: 中身}。"""
    m = re.match(r"\s*<!--(.*?)-->", f.read_text(encoding="utf-8"), re.S)
    return dict(re.findall(r"^\s*([a-z_]+)\s*[:：]\s*(.+?)\s*$", m[1] if m else "", re.M))


def counts(root: Path) -> dict:
    """付表に出す件数。どれもコードか置き場から数える。"""
    sys.path[:0] = [str(root / "core"), str(root / "skills" / "image-slide" / "scripts")]
    from slidecore import checks, cli, edit, imagegen, layers, modes, outputs, palette, tastes
    import script_io
    import styles
    motion, player = read(root, "core/web/motion.js"), read(root, "skills/motion-slide/player/player.js")
    says = read(root, "core/references/checks.md")
    named = lambda h: {n for ln in says.split(f"## {h}\n", 1)[1].split("\n## ", 1)[0].splitlines() if ln.startswith("| `") for n in re.findall(r"`([a-z-]+)`", ln.split("|")[1])}
    err = named("誤り") & set(checks.RULES)
    warn = (named("警告") & set(checks.RULES)) - err
    types, core = items(root), list((root / "core/dictionary").glob("*.html"))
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


def places(root: Path, rows: list[dict]) -> list[str]:
    """決まった置き場に決まった名前のファイルがあるか。芯に無い置き場を持っていないか。"""
    out, names = [], {r["name"] for r in rows}
    for way, skill in WAYS.items():
        d = root / "skills" / skill
        out += [f"skills/{skill}/{f} が無い" for f in ("SKILL.md", "scripts", *(() if way == "html" else ("INSPECTION.md", "dictionary"))) if not (d / f).exists()]
        if (d / "SKILL.md").is_file():
            said = read(root, f"skills/{skill}/SKILL.md")
            out += [f"skills/{skill}/SKILL.md が core/{f} を指していない" for f in ("FEEDBACK.md", "INSPECTION.md") if f"core/{f}" not in said]
        for p in sorted(d.iterdir()) if d.is_dir() else ():
            if p.name.startswith(".") or p.name == "__pycache__":
                continue
            if p.name not in PLACES:
                out.append(f"skills/{skill}/{p.name} は、決まった置き場に無い名前。新しい観点なら、先に芯へ提案して付表と audit.py の PLACES に足す")
            elif PLACES[p.name] and PLACES[p.name] not in names:
                out.append(f"PLACES の {p.name} が指す観点「{PLACES[p.name]}」が、付表に無い")
    return out


def dictionary(root: Path) -> list[str]:
    """描き方ごとの実現が、芯の項目名と id に合っているか。"""
    out, core = [], {f.stem: f for f in (root / "core/dictionary").glob("*.html")}
    for name, f in sorted(core.items()):
        out += [f"core/dictionary/{name}.html の先頭に {k} が無い" for k in sorted(SHARED - set(head(f)))] + [f"core/dictionary/{name}.html に、決まっていない項目 {k}" for k in sorted(set(head(f)) - SHARED)]
    f = "skills/image-slide/dictionary/types.json"
    for t in (items(root) if (root / f).is_file() else ()):
        where = f"{f} の {t.get('id')}"
        out += [f"{where} に、決まっていない項目 {k}" for k in sorted(set(t) - SHARED - OWN["image"])]
        if "of" in t:
            out += [f"{where} が、芯に無い id {t['of']} を指している"] if t["of"] not in core else []
            out += [f"{where} が、芯の 1 件とつながっているのに {k} を書き直している" for k in sorted(set(t) & SHARED)]
        else:
            out += [f"{where} に {k} が無い" for k in ("title", "choose", "avoid") if not t.get(k)] + ([f"{where} と同じ id が芯にある。of でつなぐ"] if t.get("id") in core else [])
    for g in sorted((root / "skills/motion-slide/dictionary").glob("*.html")):
        where, got = f"skills/motion-slide/dictionary/{g.name}", set(head(g))
        out += [f"{where} が、芯に無い id"] if g.stem not in core else []
        out += [f"{where} が、芯の部分 {k} を書き直している" for k in sorted(got & SHARED)] + [f"{where} に、決まっていない項目 {k}" for k in sorted(got - SHARED - OWN["motion"])] + [f"{where} に {k} が無い" for k in sorted(OWN["motion"] - got)]
    return out


def criteria(root: Path) -> list[str]:
    """検品の章: 描き方の章が芯の番号を名乗っていないか。芯から案内しているか。検査の規則の名前に、出す所があるか。"""
    out, seen = [], {x: "core" for x in chapters(root, "core/INSPECTION.md")}
    guide = read(root, "core/INSPECTION.md")
    for skill in list(WAYS.values())[1:]:
        rel = f"skills/{skill}/INSPECTION.md"
        if not (root / rel).is_file():
            continue                                    # 無いことは places が言う
        for x in chapters(root, rel):
            out += [f"{rel} の {x} は、{seen[x]} の番号と重なる"] if x in seen else []
            seen[x] = skill
        out += [] if rel in guide else [f"core/INSPECTION.md が {rel} を案内していない"]
        out += [] if "core/INSPECTION.md" in read(root, rel) else [f"{rel} が、芯の章を先に見るよう書いていない"]
    src = {p: p.read_text(encoding="utf-8") for d in ("core/slidecore", "core/web") for p in (root / d).iterdir() if p.suffix in (".py", ".js", ".mjs")}
    table = re.search(r"^RULES = \{(.*?)^\}", src[root / "core/slidecore/checks.py"], re.S | re.M)[1]
    every = "\n".join(src.values()).replace(table, "")
    out += [f"検査の規則 {r} は、名前だけで出す所が無い" for r in re.findall(r'"([a-z-]+)":', table) if not re.search(rf"[\"'`]{r}[\"'`]", every)]
    return out


def table(root: Path, rows: list[dict]) -> list[str]:
    """付表が、いまのコードと合っているか。"""
    out = []
    for r in rows:
        for w in (*WAYS, "core"):
            x = r.get(w)
            where = f"付表「{r['name']}」の {w}"
            if not x or x.get("state") not in STATES:
                out.append(f"{where} が無いか、state が {'・'.join(STATES)} のどれでもない")
                continue
            for p in x["paths"] + (x.get("old") or {}).get("paths", []):
                out += [] if (root / p).exists() else [f"{where} の根拠が無い: {p}"]
            mine = any(p.startswith(f"skills/{WAYS.get(w)}/") for p in x["paths"])
            if w in WAYS and x["state"] == "core" and not any(p.startswith(("core/", "src/")) for p in x["paths"]):
                out.append(f"{where} は「芯を使う」なのに、芯の根拠が無い")
            if w in WAYS and x["state"] == "own" and not mine:
                out.append(f"{where} は「中身は自前」なのに、skills/{WAYS[w]}/ の根拠が無い")
    for skill in WAYS.values():
        way = next(w for w, s in WAYS.items() if s == skill)
        learn = next((r for r in rows if r["name"] == "学ぶ仕組み"), None)
        if (root / "skills" / skill / "learn").exists() and learn and learn[way]["state"] == "off":
            out.append(f"skills/{skill}/learn があるのに、付表の「学ぶ仕組み」がそろっていないのまま")
    return out


def audit(root: Path = ROOT, write: bool = False) -> list[str]:
    """食い違いの並び（無ければ空）。"""
    rows = json.loads(read(root, "core/audit/viewpoints.json"))["viewpoints"]
    out = [*places(root, rows), *dictionary(root), *criteria(root), *table(root, rows)]
    out += [] if len({r["name"] for r in rows}) == 18 else [f"付表の観点が 18 でない（{len(rows)}）。増やすなら方針の「足すとき」の手順で、この数も直す"]
    if any("付表「" in x and "state" in x for x in out):
        return out                                      # 表を組めない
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

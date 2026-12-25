"""監査（core/audit/audit.py）: いまのリポに食い違いが無い。方針に反する変更を入れた写しでは、それを名指しして rc=2。"""
import json
import shutil
import subprocess
import sys

from common import ROOT, check, tmp

AUDIT = "core/audit/audit.py"


def run(root, *args):
    r = subprocess.run([sys.executable, str(root / AUDIT), *args], capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def t_audit_clean():
    """方針と、いまのコードに食い違いが無い（付表が古ければ `python3 core/audit/audit.py --write`）"""
    rc, said = run(ROOT)
    check(rc == 0 and "食い違い 0 件" in said, said)


def t_audit_finds():
    """決まった置き場に無い物・芯に無い観点・id の間違い・芯の書き直し・番号の重なり・名前だけの規則・古い付表を見つける。--write は付表だけを直す"""
    root = tmp() / "repo"
    skip = shutil.ignore_patterns("node_modules", "__pycache__", "fonts", "*.png")
    for top in ("core", "skills/html-slide", "skills/image-slide", "skills/motion-slide", "src/quick_slide/studio", "web/studio", "legacy/html-slide", "legacy/motion-slide"):
        shutil.copytree(ROOT / top, root / top, ignore=skip)
    for f in ("src/quick_slide/paths.py",):
        shutil.copy2(ROOT / f, root / f)
    check(run(root)[0] == 0, "写しただけで食い違う: " + run(root)[1])

    def edit(rel, a, b):
        p = root / rel
        s = p.read_text(encoding="utf-8")
        check(a in s, f"{rel} に {a} が無い")
        p.write_text(s.replace(a, b, 1), encoding="utf-8")
    types = root / "skills/image-slide/dictionary/types.json"
    raw = json.loads(types.read_text(encoding="utf-8"))
    raw["items"][0]["of"] = "nothing"
    raw["items"][1]["mood"] = "明るい"
    next(t for t in raw["items"] if t.get("of") == "timeline")["choose"] = "書き直した"
    types.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    (root / "skills/motion-slide/rhythm").mkdir()
    (root / "skills/motion-slide/dictionary/loop.html").rename(root / "skills/motion-slide/dictionary/wheel.html")
    edit("skills/motion-slide/INSPECTION.md", "| M-1 |", "| C-1 |")
    edit("skills/image-slide/SKILL.md", "core/FEEDBACK.md", "x")
    edit("skills/image-slide/SKILL.md", "core/FEEDBACK.md", "x")
    edit("core/slidecore/checks.py", "RULES = {\n", 'RULES = {\n    "ghost-rule": "出す所の無い規則",\n')
    edit("core/audit/viewpoints.json", "core/slidecore/gallery.py", "core/slidecore/gone.py")
    rc, said = run(root)
    check(rc == 2, said)
    for word in ("芯に無い id nothing", "決まっていない項目 mood", "choose を書き直している", "motion-slide/rhythm は", "wheel.html が、芯に無い id", "C-1 は、core の番号と重なる",
                 "SKILL.md が core/FEEDBACK.md を指していない", "ghost-rule は、名前だけ", "根拠が無い: core/slidecore/gone.py", "MATRIX.md が、いまのコード"):
        check(word in said, f"「{word}」を言わない:\n{said}")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and p.suffix in (".md", ".json", ".py", ".html")}
    rc, said = run(root, "--write")
    changed = {p.relative_to(root).as_posix() for p, b in before.items() if p.read_bytes() != b}
    check(rc == 2 and changed == {"core/MATRIX.md"} and "MATRIX.md が、いまの" not in said, f"{rc} {changed}")

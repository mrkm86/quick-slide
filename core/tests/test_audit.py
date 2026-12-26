"""監査（core/audit/audit.py）: 付表が、いまのコードと合っている。合わない写しでは、名指しして rc=2。"""
import shutil
import subprocess
import sys

from common import ROOT, check, tmp


def run(root, *args):
    r = subprocess.run([sys.executable, str(root / "core/audit/audit.py"), *args], capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def t_audit_clean():
    """付表と、いまのコードに食い違いが無い（付表が古ければ `python3 core/audit/audit.py --write`）"""
    rc, said = run(ROOT)
    check(rc == 0 and "食い違い 0 件" in said, said)


def t_audit_finds():
    """古くなった付表と、無くなった根拠を見つける。--write は付表だけを直す"""
    root = tmp() / "repo"
    skip = shutil.ignore_patterns("node_modules", "__pycache__", "fonts", "*.png")
    for top in ("core", "skills/html-slide", "skills/image-slide", "skills/motion-slide", "src/quick_slide/studio", "web/studio", "legacy/html-slide", "legacy/motion-slide", "samples/decks/steps"):
        shutil.copytree(ROOT / top, root / top, ignore=skip)
    shutil.copy2(ROOT / "src/quick_slide/paths.py", root / "src/quick_slide/paths.py")
    check(run(root)[0] == 0, "写しただけで食い違う: " + run(root)[1])
    f = root / "core/audit/viewpoints.json"
    f.write_text(f.read_text(encoding="utf-8").replace("core/slidecore/gallery.py", "core/slidecore/gone.py", 1), encoding="utf-8")
    rc, said = run(root)
    check(rc == 2 and "根拠が無い: core/slidecore/gone.py" in said and "MATRIX.md が、いまのコード" in said, said)
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and p.suffix in (".md", ".json", ".py", ".html")}
    rc, said = run(root, "--write")
    changed = {p.relative_to(root).as_posix() for p, b in before.items() if p.read_bytes() != b}
    check(rc == 2 and changed == {"core/MATRIX.md"} and "MATRIX.md が、いまの" not in said, f"{rc} {changed}")

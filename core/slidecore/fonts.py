"""字体のファイルを探し、使う字だけのサブセットにして data URI にする（ADR 0004）。

探す順: ブランドの font_files・テイストのフォルダ（taste.json の fonts[].file）→ 設定の fonts → Quick Slide の置き場（<home>/fonts/<名前>/）。
どこにも無ければ、描く機体に入っている字体（CSS の並びの次の候補）で描き、そのことを結果に残す。
サブセットには fontTools を使う（任意の依存）。無ければ埋め込まず、検査と PDF・画像はファイルを直に読んで描き、deck.html には名前だけを書く。
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import re
from pathlib import Path

from . import oscompat as OS
from . import places as PL
from .oserrors import describe

SKILL = "slide"
KEEP = 60           # 作ったサブセットを残す数（同じ字なら作り直さない）
ALWAYS = "".join(map(chr, range(0x20, 0x7f))) + "　、。・「」『』（）［］【】〈〉《》…‥―—–−～〜％：；！？／＋＝×÷→←↑↓⇒±≒≦≧°℃〇○●△▲▽▼□■◎※★☆①②③④⑤⑥⑦⑧⑨¥€£©®™“”‘’•"


def slug(family: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", family.lower()).strip("-")


def _weight_name(weight: int) -> tuple[str, str]:
    return ("bold", "Bold") if weight >= 600 else ("regular", "Regular")


def find(face: dict, taste_dir: Path, cfg: dict) -> Path | None:
    family, weight = face["family"], int(face.get("weight", 400))
    if face.get("path"):                     # ブランドの font_files
        return Path(face["path"]) if Path(face["path"]).is_file() else None
    if face.get("file"):
        f = (taste_dir / face["file"]).resolve()
        return f if f.is_file() and f.is_relative_to(taste_dir.resolve()) else None
    key, name = _weight_name(weight)
    hit = ((cfg.get("fonts") or {}).get(family) or {}).get(key)
    if hit and Path(str(hit)).expanduser().is_file():
        return Path(str(hit)).expanduser()
    p = PL.home() / "fonts" / slug(family) / f"{family.replace(' ', '')}-{name}.ttf"
    return p if p.is_file() else None


def chars_of(texts: list[str]) -> str:
    """描くかもしれない字の全部（タグや CSS の字も混ざるが、増えても困らない）。"""
    got = set(ALWAYS)
    for t in texts:
        got |= set(t) | set(html.unescape(t))
        got |= {chr(int(h, 16)) for h in re.findall(r"\\([0-9a-fA-F]{2,6})", t) if 0x20 <= int(h, 16) <= 0x10ffff}
        got |= set(t.upper())
    return "".join(sorted(c for c in got if c >= " " and not 0xd800 <= ord(c) <= 0xdfff))


def subset(file: Path, chars: str, cache: Path) -> str | None:
    """使う字だけにした字体の data URI。fontTools が無ければ None。"""
    try:
        from fontTools import subset as FS
        from fontTools.ttLib import TTFont
    except ImportError:
        return None
    try:
        import brotli  # noqa: F401
        flavor = "woff2"
    except ImportError:
        flavor = "woff"
    st = file.stat()
    key = hashlib.sha256(f"2|{flavor}|{file}|{st.st_size}|{st.st_mtime_ns}|{chars}".encode()).hexdigest()[:20]
    dest = cache / f"{key}.{flavor}"
    if not dest.is_file():
        opt = FS.Options()
        opt.layout_features = ["*"]
        opt.notdef_outline = True
        opt.name_IDs = [0, 1, 2, 13, 14]        # 著作権とライセンスの表記は残す
        font = TTFont(str(file), fontNumber=0, lazy=True)
        try:
            s = FS.Subsetter(opt)
            s.populate(text=chars)
            s.subset(font)
            font.flavor = flavor
            buf = io.BytesIO()
            font.save(buf)
        finally:
            font.close()
        cache.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(f".{hashlib.sha256(str(id(buf)).encode()).hexdigest()[:8]}.tmp")
        tmp.write_bytes(buf.getvalue())
        OS.replace(tmp, dest)
        for old in sorted(cache.glob("*.woff*"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP:]:
            old.unlink(missing_ok=True)
    return f"data:font/{flavor};base64,{base64.b64encode(dest.read_bytes()).decode()}"


def faces(wanted: list[dict], taste_dir: Path, texts: list[str], cfg: dict) -> tuple[list[dict], list[str]]:
    """(engine.mjs に渡す字体の列, 覚え書き)。"""
    out, notes = [], []
    chars = chars_of(texts)
    cache = PL.cache_root(SKILL, cfg) / "fonts"
    for f in wanted:
        file = find(f, taste_dir, cfg)
        what = f"{f['family']} {f.get('weight', 400)}"
        if file is None:
            notes.append(f"字体 {what} のファイルが無いので、機体に入っている字体で描いた（deck.html にも埋め込んでいない）")
            continue
        try:
            data = subset(file, chars, cache)
        except Exception as e:  # noqa: BLE001 - 字体の形はさまざま。埋め込めなくても描ける
            data = None
            why = describe(e, "処理に失敗した") if isinstance(e, OSError) else f"{type(e).__name__}: {str(e)[:80]}"
            notes.append(f"字体 {what} をサブセットにできなかった（{why}）。deck.html には埋め込んでいない")
        else:
            if data is None:
                notes.append(f"fontTools が無いので、字体 {what} を deck.html に埋め込んでいない（`pip install fonttools brotli` で埋め込める。PDF・画像には影響しない）")
        out.append({"family": f["family"], "weight": int(f.get("weight", 400)), "file": str(file), "data": data})
    return out, notes

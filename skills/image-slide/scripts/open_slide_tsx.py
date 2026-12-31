"""open-slide のデッキ（index.tsx）の書き換え。足すのは挿入だけ（docs/adr/0057）、差し替えは画像の指定 1 か所だけ（docs/adr/0061）。

解析は open_slide_parse.mjs（作業場所の @babel/parser）が位置と種類を JSON で返し、受け入れるかはここで決める。
足すときは「配列の閉じる括弧の前に足す」「import と部品を足す」だけで、元のバイトは 1 つも変えない。
差し替えるときは、そのページの画像の import の、引用符の中だけを置き換える。
どちらも、書き換えた分を戻すと元のバイトに戻ることを、書く前に確かめる。
"""
from __future__ import annotations

import json
import posixpath
import re
import subprocess
from pathlib import Path

import _core  # noqa: F401  芯を import の道に足す
from slidecore.oserrors import describe

PARSER = Path(__file__).resolve().parent / "open_slide_parse.mjs"
ASSET = re.compile(r"\./assets/[^/\\?#]+\.png")
STYLE = {"width": "100%", "height": "100%", "objectFit": "contain"}      # component() が書く形
BOM = b"\xef\xbb\xbf"
WRAPPERS = ("TSAsExpression", "TSSatisfiesExpression", "TSNonNullExpression", "ParenthesizedExpression")


class Refused(Exception):
    """この形のファイルには書かない。理由は 1 行。"""


def run_parser(node: str, core_package: Path, source: bytes) -> dict:
    try:
        source.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("UTF-8 で読めない")
    try:
        r = subprocess.run([node, str(PARSER), str(core_package)], input=source, capture_output=True, timeout=60)
    except OSError as e:
        raise Refused(describe(e, "解析の node が動かない", command=True))
    except subprocess.TimeoutExpired as e:
        raise Refused(f"解析の node が動かない（{e}）")
    if r.returncode:
        said = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Refused(f"解析の node が失敗した（{(said or ['理由なし'])[-1][:200]}）")
    got = json.loads(r.stdout.decode("utf-8"))
    if got.get("error"):
        raise Refused(got["error"])
    return got


def unwrap(node: dict | None) -> dict | None:
    while node and node["type"] in WRAPPERS:
        node = node["expression"]
    return node


def bindings(statement: dict) -> list[str]:
    """その文がファイルの一番上に作る名前。"""
    if statement["type"] == "ImportDeclaration":
        return statement["names"]
    d = statement.get("declaration")
    if not d:
        return []
    if d["type"] == "VariableDeclaration":
        return [n for x in d["declarations"] for n in x["names"]]
    return [d["name"]] if d.get("name") else []


def read_deck(ast: dict) -> dict:
    """{default（export default の文）, pages（その配列）, notes（配列か None）, imports}。読めない形は Refused。"""
    statements = ast["statements"]
    if any(s["type"] in ("TSExportAssignment", "ExportAllDeclaration") for s in statements):
        raise Refused("export の書き方に対応していない（export * か export =）")
    defaults = [s for s in statements if s["type"] == "ExportDefaultDeclaration"]
    if len(defaults) != 1 or any("default" in s.get("exported", []) for s in statements):
        raise Refused("export default が 1 つに決まらない")
    pages = unwrap(defaults[0]["value"])
    if not pages or pages["type"] != "ArrayExpression":
        raise Refused("export default が配列の形ではない（export default [ページ, …] の形だけに足せる）")
    if any(e is None or e["type"] != "Identifier" for e in pages["elements"]):
        raise Refused("export default の配列に、名前でない要素がある（穴・spread・式には対応していない）")

    notes = None
    for s in statements:
        if "notes" in s.get("exported", []):
            raise Refused("notes の export の書き方に対応していない（export const notes = [ … ] だけに足せる）")
        if "notes" not in bindings(s):
            continue
        d = s.get("declaration")
        if not (s["type"] == "ExportNamedDeclaration" and d and d["type"] == "VariableDeclaration" and d["kind"] == "const"
                and notes is None):
            raise Refused("notes が export const の配列ではない")
        found = next(x for x in d["declarations"] if "notes" in x["names"])
        notes = unwrap(found["init"])
        if len(found["names"]) != 1 or not notes or notes["type"] != "ArrayExpression":
            raise Refused("notes が配列の形ではない")
        for e in notes["elements"]:
            ok = e and (e["type"] == "StringLiteral" or (e["type"] == "TemplateLiteral" and not e["expressions"])
                        or (e["type"] == "Identifier" and e["name"] == "undefined"))
            if not ok:
                raise Refused("notes の配列に、文字でも undefined でもない要素がある（穴・spread・式には対応していない）")
        if len(notes["elements"]) > len(pages["elements"]):
            raise Refused("notes がページの数より多い（どのページの分か決められない）")
    return {"default": defaults[0], "pages": pages, "notes": notes,
            "imports": [s for s in statements if s["type"] == "ImportDeclaration"]}


def slides_dir(ast: dict) -> str:
    """open-slide.config.ts の slidesDir（無ければ slides）。値が一意に決まらない形は Refused。"""
    statements = ast["statements"]
    defaults = [s for s in statements if s["type"] == "ExportDefaultDeclaration"]
    if len(defaults) != 1:
        raise Refused("export default が 1 つに決まらない")
    node = unwrap(defaults[0]["value"])
    if node and node["type"] == "Identifier":
        found = [x for s in statements for d in [s.get("declaration")] if d and d["type"] == "VariableDeclaration"
                 for x in d["declarations"] if x["names"] == [node["name"]]]
        node = unwrap(found[0]["init"]) if len(found) == 1 else None
    if not node or node["type"] != "ObjectExpression":
        raise Refused("設定が、その場に書いたオブジェクトではないので slidesDir を決められない")
    value = None
    seen = 0
    for p in node["properties"]:
        if p["type"] == "SpreadElement" or p["computed"]:
            if value is not None or not _has_later_slides_dir(node, p):
                raise Refused("設定に spread か計算した名前があり、slidesDir を決められない")
            continue
        if p["key"] != "slidesDir":
            continue
        seen += 1
        v = unwrap(p["value"])
        if not v or v["type"] not in ("StringLiteral", "TemplateLiteral") or v.get("value") is None:
            raise Refused("slidesDir が文字の値ではない")
        value = v["value"]
    if seen > 1:
        raise Refused("slidesDir が 2 回書かれている")
    return "slides" if value is None else value


def _has_later_slides_dir(obj: dict, spread: dict) -> bool:
    at = obj["properties"].index(spread)
    return any(p["key"] == "slidesDir" for p in obj["properties"][at + 1:])


# --- 書き足し ----------------------------------------------------------------------------

def js_string(text: str) -> str:
    """JS の文字の書き方にする。改行の扱いをする文字は \\u で書く。対になっていない surrogate は断る。"""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("台本の文字に、壊れた文字（対になっていない surrogate）がある")
    return json.dumps(text, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def fresh_name(stem: str, source: str, taken: set[str]) -> str:
    """ファイルのどこにも出てこない名前。"""
    n = 1
    while True:
        name = f"{stem}_{n}"
        if name not in taken and not re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", source):
            taken.add(name)
            return name
        n += 1


class Edits:
    """元のバイトへの挿入だけ。同じ位置は、足した順に並べる。"""

    def __init__(self, source: bytes):
        self.source = source
        self.eol = "\r\n" if b"\r\n" in source else "\n"
        self.parts: dict[int, list[bytes]] = {}

    def add(self, offset: int, text: str) -> None:
        if not 0 <= offset <= len(self.source) or (offset < len(self.source) and (self.source[offset] & 0xC0) == 0x80):
            raise Refused("足す位置が、ファイルの中で決まらない")
        self.parts.setdefault(offset, []).append(text.replace("\n", self.eol).encode("utf-8"))

    def apply(self) -> bytes:
        out, last, added = [], 0, []
        size = 0
        for offset in sorted(self.parts):
            chunk = self.source[last:offset]
            text = b"".join(self.parts[offset])
            out += [chunk, text]
            size += len(chunk)
            added.append((size, len(text)))
            size += len(text)
            last = offset
        out.append(self.source[last:])
        new = b"".join(out)
        back, at = [], 0
        for start, length in added:
            back.append(new[at:start])
            at = start + length
        back.append(new[at:])
        if b"".join(back) != self.source:
            raise Refused("足した分を外しても元に戻らない（内部の誤り）")
        return new

    def line_start(self, offset: int) -> int:
        start = self.source.rfind(b"\n", 0, offset) + 1
        return max(start, len(BOM)) if self.source.startswith(BOM) else start


def append_items(edits: Edits, array: dict, items: list[str]) -> None:
    """配列の閉じる括弧の前に、要素を足す。区切りのカンマが無ければ、最後の要素のすぐ後に入れる。"""
    close = array["close"]
    elements = array["elements"]
    if elements and not array["trailingComma"]:
        edits.add(elements[-1]["end"], ",")
    start = edits.line_start(close)
    block = "".join(f"  {x},\n" for x in items)
    if edits.source[start:close].strip():
        edits.add(close, "\n" + block)
    else:
        edits.add(start, block)


def component(name: str, image: str, alt: str) -> str:
    return (f"function {name}() {{\n"
            f"  return <img src={{{image}}} alt={{{js_string(alt)}}} style={{{{ width: '100%', height: '100%', objectFit: 'contain' }}}} />;\n"
            "}\n")


def note_item(text: str) -> str:
    return js_string(text) if text else "undefined"


def add_pages(source: bytes, ast: dict, pages: list[dict]) -> bytes:
    """pages は [{file（assets/ の中の名前）, alt, notes}]。足した後の bytes。"""
    deck = read_deck(ast)
    text = source.decode("utf-8")
    edits = Edits(source)
    taken: set[str] = set()
    names = []
    imports, parts = [], []
    for p in pages:
        image = fresh_name("quickSlideImage", text, taken)
        name = fresh_name("QuickSlidePage", text, taken)
        imports.append(f"import {image} from './assets/{p['file']}';")
        parts.append(component(name, image, p["alt"]))
        names.append(name)

    if deck["imports"]:
        end = deck["imports"][-1]["end"]
        newline = source.find(b"\n", end)
        rest = source[end:newline if newline >= 0 else len(source)].strip()
        if newline >= 0 and (not rest or rest.startswith(b"//")):
            edits.add(newline + 1, "".join(x + "\n" for x in imports))
        else:
            edits.add(end, "".join("\n" + x for x in imports))
    else:
        edits.add(len(BOM) if source.startswith(BOM) else 0, "".join(x + "\n" for x in imports))

    at = deck["default"]["start"]
    block = "".join(x + "\n" for x in parts)
    if deck["notes"] is None and any(p["notes"] for p in pages):
        items = ["undefined"] * len(deck["pages"]["elements"]) + [note_item(p["notes"]) for p in pages]
        block += "export const notes: (string | undefined)[] = [\n" + "".join(f"  {x},\n" for x in items) + "];\n\n"
    edits.add(at, block)

    if deck["notes"] is not None and any(p["notes"] for p in pages):
        short = len(deck["pages"]["elements"]) - len(deck["notes"]["elements"])
        append_items(edits, deck["notes"], ["undefined"] * short + [note_item(p["notes"]) for p in pages])
    append_items(edits, deck["pages"], names)
    return edits.apply()


def check_result(before: dict, after: dict, pages: list[dict]) -> None:
    """書き足した後を読み直して、ページと notes が足した分だけ増えたかを見る。"""
    old, new = read_deck(before), read_deck(after)
    count = len(old["pages"]["elements"])
    if len(new["pages"]["elements"]) != count + len(pages):
        raise Refused("足した後のページの数が合わない（内部の誤り）")
    if any(p["notes"] for p in pages):
        got = [e.get("value") for e in new["notes"]["elements"][count:]]
        if got != [p["notes"] or None for p in pages]:
            raise Refused("足した後の notes が合わない（内部の誤り）")


def new_deck(title: str, created: str, theme: str | None, pages: list[dict]) -> bytes:
    """デッキが無いときの index.tsx。"""
    taken: set[str] = set()
    imports, parts, names = [], [], []
    for p in pages:
        image = fresh_name("quickSlideImage", "", taken)
        name = fresh_name("QuickSlidePage", "", taken)
        imports.append(f"import {image} from './assets/{p['file']}';")
        parts.append(component(name, image, p["alt"]))
        names.append(name)
    meta = [f"  title: {js_string(title)},", f"  createdAt: {js_string(created)},"]
    if theme:
        meta.append(f"  theme: {js_string(theme)},")
    meta.append("  kind: 'image',")
    lines = ["import type { Page, SlideMeta } from '@open-slide/core';", *imports, "", "\n".join(parts),
             "export const notes: (string | undefined)[] = [", *(f"  {note_item(p['notes'])}," for p in pages), "];", "",
             "export const meta: SlideMeta = {", *meta, "};", "",
             "export default [", *(f"  {n}," for n in names), "] satisfies Page[];", ""]
    return "\n".join(lines).encode("utf-8")


# --- 1 ページの差し替え ------------------------------------------------------------------

def read_target(ast: dict, source: bytes, *, number: int | None = None, component: str | None = None) -> dict:
    """差し替えるページ。番号（1 から）か部品の名前で引き、この口が書く形の画像のページでなければ Refused。

    返すのは {number, component, local（画像の import の名前）, source（その import の文字）, name（assets/ の中の名前）,
    start, end（import の文字の、引用符を含むバイト位置）, alt}。"""
    pages = [e["name"] for e in read_deck(ast)["pages"]["elements"]]
    if number is not None:
        if not 1 <= number <= len(pages):
            raise Refused(f"{number} ページ目は無い（デッキは {len(pages)} ページ）")
        component = pages[number - 1]
    at = [i for i, name in enumerate(pages, 1) if name == component]
    if len(at) != 1:
        raise Refused(f"部品 {component} のページが、デッキの配列に 1 つに決まらない（{len(at)} か所）")
    where = f"{at[0]} ページ目（{component}）"
    info = ast["page_info"]
    other = Refused(f"{where}は、この口が作る形の画像のページではない")

    found = [f for f in info["functions"] if f["name"] == component]
    jsx = found[0]["returns"] if len(found) == 1 and found[0]["plain"] else None
    if not jsx or jsx["tag"] != "img" or jsx["children"] or jsx["typed"]:
        raise other
    attributes = {x["name"]: x["value"] for x in jsx["attributes"]}
    if len(jsx["attributes"]) != 3 or set(attributes) != {"src", "alt", "style"} or not all(attributes.values()):
        raise other
    src, alt, style = attributes["src"], attributes["alt"], attributes["style"]
    props = style.get("properties") if style["type"] == "object" else None
    if (src["type"] != "Identifier" or alt["type"] != "string" or not props or len(props) != len(STYLE)
            or not all(props) or {k: v.get("value") for k, v in props} != STYLE):
        raise other

    local = src["name"]
    imports = [m for m in info["imports"] if any(x["local"] == local for x in m["specifiers"])]
    if len(imports) != 1:
        raise other
    found = imports[0]
    if found["typeOnly"] or found["attributes"] or [x["type"] for x in found["specifiers"]] != ["ImportDefaultSpecifier"]:
        raise other
    start, end = found["literal"]["start"], found["literal"]["end"]
    raw = source[start:end]
    if raw[:1] not in (b"'", b'"') or raw[1:-1] != found["source"].encode("utf-8") or not ASSET.fullmatch(found["source"]):
        raise Refused(f"{where}の画像の import が ./assets/ の直下の PNG ではない")
    if info["counts"].get(local) != 2 or info["counts"].get(component) != 2:
        raise Refused(f"{where}の部品か画像の import が、ほかの所からも使われている")
    path = posixpath.normpath(found["source"])
    if sum(posixpath.normpath(m["source"].split("?")[0]) == path for m in info["imports"]) != 1:
        raise Refused(f"{where}の画像を、別の import も指している")
    return {"number": at[0], "component": component, "local": local, "source": found["source"],
            "name": found["source"].rsplit("/", 1)[1], "start": start, "end": end, "alt": alt["value"]}


def replace_image(source: bytes, target: dict, new_source: str) -> bytes:
    """画像の import の、引用符の中だけを置き換えた bytes。戻すと元のバイトに戻ることを確かめる。"""
    head, tail = target["start"] + 1, target["end"] - 1
    old, put_in = target["source"].encode("utf-8"), new_source.encode("utf-8")
    new = source[:head] + put_in + source[tail:]
    if new[:head] + old + new[head + len(put_in):] != source:
        raise Refused("差し替えを戻しても元に戻らない（内部の誤り）")
    return new


def _without_places(node):
    if isinstance(node, dict):
        return {k: _without_places(v) for k, v in node.items() if k not in ("start", "end", "close")}
    return [_without_places(x) for x in node] if isinstance(node, list) else node


def check_replaced(before: dict, after: dict, target: dict, new_source: str) -> None:
    """読み直して、位置のほかに変わったのが、対象の import の文字だけかを見る。"""
    want = _without_places(before)
    for m in (*want["statements"], *want["page_info"]["imports"]):
        if m.get("source") == target["source"]:
            m["source"] = new_source
    if _without_places(after) != want:
        raise Refused("差し替えた後の形が合わない（内部の誤り）")

"""ページを層で見る: テキスト・図形・画像・背景・動き。名前の一覧と、「頼まれた層のほかは変わっていないか」の見張り（docs/adr/0041・呼び名は docs/adr/0052）。

書いてある HTML だけから決める（Chrome は起こさない）。
    テキスト <svg> の外の文。いちばん内側の箱ごとに 1 つずつ番号を付ける
    図形     <svg> と、その中の文字
    画像     背景でない <img>（data-gen を含む）
    背景     背景の絵（data-gen-role="background"）と、<section> の style・data-chrome
    動き     時間の属性（data-step など）と、線だけの空の要素
    骨組み（要素と class・id・style）と <style> は、どの層の見た目も決めるので、別に見る
"""
from __future__ import annotations

import html as H
import re
from collections import Counter
from dataclasses import dataclass, field
from html.parser import HTMLParser

LAYERS = {"text": "テキスト", "figure": "図形", "picture": "画像", "ground": "背景", "motion": "動き"}
TIME = {"data-step", "data-until", "data-hl", "data-dim", "data-ring", "data-strike", "data-count", "data-fly", "data-wire", "data-enter", "data-delay", "data-dur",
        "data-from", "data-to", "data-times", "data-chapter", "data-term"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
INLINE = {"a", "b", "br", "code", "em", "i", "mark", "q", "ruby", "rb", "rt", "rp", "s", "small", "span", "strong", "sub", "sup", "u", "wbr"}
BR = "\x1f"                # 読み取りの中での <br>（書いてある改行と区別する。空白として扱われる字）
SKIP = {"style", "script", "title", "desc", "defs", "template"}


@dataclass
class Item:
    """番号で呼べる文字の 1 つ。start〜end は HTML の中の場所（置き換えるのはここだけ）。"""
    layer: str
    tag: str
    text: str
    start: int
    end: int
    no: int = 0
    lines: str = ""          # 改行（<br>）を残した文字
    path: tuple = ()         # 入っている要素の並び（外から内。(タグ, 属性)）


@dataclass
class Page:
    items: list = field(default_factory=list)      # 文字と、図の中の文字
    text: list = field(default_factory=list)
    figure: list = field(default_factory=list)
    picture: list = field(default_factory=list)
    ground: list = field(default_factory=list)
    motion: list = field(default_factory=list)
    frame: list = field(default_factory=list)
    css: list = field(default_factory=list)


class _Reader(HTMLParser):
    def __init__(self, src: str):
        super().__init__(convert_charrefs=False)
        self.src, self.out = src, Page()
        self.lines = [0, *(m.end() for m in re.finditer("\n", src))]
        self.stack: list[dict] = []
        self.count = 0
        self.feed(src)
        self.close()
        while self.stack:
            self._shut(len(src))

    def at(self) -> int:
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def _in(self, tag: str) -> bool:
        return any(x["tag"] == tag for x in self.stack)

    def handle_starttag(self, tag, attrs):
        pos, raw = self.at(), self.get_starttag_text() or ""
        at = {k: v or "" for k, v in attrs}
        plain = tag in INLINE and not at
        svg = self._in("svg") or tag == "svg"
        wire = "data-wire" in at and not svg
        if not plain and not wire:
            self.count += 1
        when = sorted((k, v) for k, v in at.items() if k in TIME)
        if when or wire:
            self.out.motion.append((None if wire else self.count, tag, when))
        rest = sorted((k, v) for k, v in at.items() if k not in TIME)
        if tag == "img" and not svg:
            (self.out.ground if at.get("data-gen-role") == "background" else self.out.picture).append(rest)
        elif svg:
            self.out.figure.append((tag, rest))
        elif tag == "section" and not self.stack:
            self.out.ground.append([x for x in rest if x[0] in ("style", "data-chrome")])
            self.out.frame.append((tag, [x for x in rest if x[0] not in ("style", "data-chrome")]))
        elif not plain and not wire and tag != "style":
            self.out.frame.append((tag, rest))
        if tag in VOID:
            if tag == "br" and not svg:
                self._text(BR, len(raw))
            return
        self.stack.append({"tag": tag, "at": at, "plain": plain, "wire": wire, "svg": svg, "inner": pos + len(raw), "runs": [], "kids": [], "own": False, "deep": False})

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self._shut(self.at() + len(self.get_starttag_text() or ""))

    def handle_endtag(self, tag):
        if not self._in(tag):
            return
        while self.stack:
            top = self.stack[-1]["tag"]
            self._shut(self.at())
            if top == tag:
                break

    def _shut(self, end: int):
        x = self.stack.pop()
        if x["tag"] == "svg" or x["svg"]:
            self.out.figure.append("/" + x["tag"])
        elif not x["plain"] and not x["wire"] and x["tag"] != "style":
            self.out.frame.append("/" + x["tag"])
        if x["plain"] and self.stack:                    # 印の無い <em> などは、外側の文の一部
            up, said = self.stack[-1], "".join(t for _, _, t in x["runs"])
            up["runs"] += x["runs"]
            up["deep"] = up["deep"] or x["deep"]
            if said.strip():
                up["kids"].append((x["inner"], end, said))
            return
        if self.stack:
            self.stack[-1]["deep"] = True
        if not "".join(t for _, _, t in x["runs"]).strip():
            return
        layer = "figure" if x["svg"] else "text"
        if x["deep"]:
            parts = [r for r in x["runs"] if r[2].strip()]
        elif len(x["kids"]) > 1 and not x["own"]:            # 印の無い箱だけが並ぶ（<span>一</span><span>二</span>）ときは、それぞれを 1 つと数える
            parts = x["kids"]
        else:
            parts = [(x["inner"], end, "".join(t for _, _, t in x["runs"]))]
        path = tuple((y["tag"], y["at"]) for y in (*self.stack, x))
        self.out.items += [Item(layer, x["tag"], _flat(t), a, b, path=path, lines="\n".join(filter(None, map(_flat, t.split(BR))))) for a, b, t in parts]

    def _text(self, t: str, n: int):
        if self._in("style"):
            self.out.css.append(re.sub(r"\s+", " ", t).strip())
        elif self.stack and not any(x["tag"] in SKIP for x in self.stack):
            a = self.at()
            runs = self.stack[-1]["runs"]
            self.stack[-1]["own"] = self.stack[-1]["own"] or bool(t.strip())
            if runs and runs[-1][1] == a:
                runs[-1] = (runs[-1][0], a + n, runs[-1][2] + t)
            else:
                runs.append((a, a + n, t))

    def handle_data(self, data):
        self._text(data, len(data))

    def handle_entityref(self, name):
        raw = f"&{name};" if self.src.startswith(f"&{name};", self.at()) else f"&{name}"
        self._text(H.unescape(raw), len(raw))

    def handle_charref(self, name):
        raw = f"&#{name};" if self.src.startswith(f"&#{name};", self.at()) else f"&#{name}"
        self._text(H.unescape(raw), len(raw))


def _flat(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace(BR, " ")).strip()


def _marks(src: str) -> list[tuple[str, str]]:
    """文の中の強調（<b>・<em> など）。[(タグ, 中の文字の HTML)]。"""
    return re.findall(rf"<({'|'.join(INLINE)})>([^<]*)</\1>", src)


def unmarked(before: str, after: str) -> list[str]:
    """言い換えで外れた強調の、中の文字。"""
    left = [t for _, t in _marks(after)]
    out = []
    for _, t in _marks(before):
        if t in left:
            left.remove(t)
        elif t.strip():
            out.append(H.unescape(t).strip())
    return out


def read(src: str) -> Page:
    out = _Reader(src).out
    out.items.sort(key=lambda i: i.start)
    for name in ("text", "figure"):
        for n, it in enumerate([i for i in out.items if i.layer == name], 1):
            it.no = n
    out.text = [i.text for i in out.items if i.layer == "text"]
    return out


def words(src: str, layer: str, no: int, to: str) -> str:
    """no 番目の文字を to に替える。改行は <br>（図の中では空白）になる。"""
    it = next((i for i in read(src).items if i.layer == layer and i.no == no), None)
    if it is None:
        raise ValueError(f"{LAYERS[layer]}の {no} 番が無い")
    new = H.escape(to.strip(), quote=False)
    if not new:
        raise ValueError("空のテキストにはできない（消すなら、ページの HTML から外す）")
    new = re.sub(r"[ \t]*\r?\n[ \t]*", "<br>" if layer == "text" else " ", new)
    old = src[it.start:it.end]
    at = 0
    for tag, inner in _marks(old):                       # 強調した言葉が残っていれば、強調も残す
        i = new.find(inner, at) if inner.strip() else -1
        if i >= 0:
            mark = f"<{tag}>{inner}</{tag}>"
            new, at = new[:i] + mark + new[i + len(inner):], i + len(mark)
    pre, post = re.match(r"\s*", old).group(0), re.search(r"\s*$", old).group(0)
    return src[:it.start] + pre + new + post + src[it.end:]


def _labels(p: Page) -> list[str]:
    return [i.text for i in p.items if i.layer == "figure"]


def changed(before: str, after: str) -> set[str]:
    """変わった層の名前。骨組みは frame、<style> は css。図の中の文字は figure。"""
    a, b = read(before), read(after)
    out = {k for k in ("text", "figure", "picture", "ground", "motion", "frame", "css") if getattr(a, k) != getattr(b, k)}
    return out | ({"figure"} if _labels(a) != _labels(b) else set())


# その層を直すときに、一緒に変わってよいもの。見た目を決めるのは <style> と骨組みなので、文字の言い回しと動きのほかは、そこも触れる
ALLOW = {"text": {"text"}, "look": {"css", "frame"}, "figure": {"figure", "frame", "css"}, "picture": {"picture", "frame", "css"},
         "ground": {"ground", "css"}, "motion": {"motion"}}
NAMES = {**LAYERS, "frame": "骨組み", "css": "見た目の指定"}
HIDE = re.compile(r"display:none|visibility:(?:hidden|collapse)|opacity:0(?:\.0*)?(?![\d.])|font-size:0(?![\d.])|color:transparent|content-visibility:hidden|text-indent:-\d{3}|scale(?:[xy3]d?)?\(0(?![\d.])|scale:0(?![\d.])|opacity\(0(?![\d.])|clip-path:|clip:rect|(?:^|[;{])(?:max-)?(?:width|height):0(?![\d.])|z-index:-")


def _rules(p: Page) -> Counter:
    """<style> の中の (選び方 1 つ, 中身)。@media の中も平らに見る。"""
    css = re.sub(r"/\*.*?\*/", "", " ".join(p.css), flags=re.S)
    return Counter((sel.strip(), re.sub(r"\s+", "", body).lower()) for sels, body in re.findall(r"([^{};]+)\{([^{}]*)\}", css) for sel in re.split(r",(?![^(]*\))", sels) if sel.strip())


def _hits(sel: str, path: tuple) -> bool:
    """選び方が、path のいちばん内の要素に当たりうるか（祖先は順番までは見ない。隣（+・~）と :状態 と [属性] は見ない。迷えば当たるほうに倒す）。"""
    parts = re.split(r"(\s*[>+~]\s*|\s+)", re.sub(r"\([^)]*\)", "", sel).strip())
    up = [x for x, how in zip(parts[:-1:2], parts[1::2]) if how.strip() not in ("+", "~") and x not in (":scope", ":root")]
    return _one(parts[-1], path[-1]) and all(any(_one(x, el) for el in path[:-1]) for x in up)


def _one(last: str, el: tuple) -> bool:
    last, (tag, at) = re.sub(r"::?[\w-]+|\[[^\]]*\]", "", last), el
    name = re.match(r"[a-zA-Z][\w-]*", last)
    return (not name or name[0].lower() == tag) and set(re.findall(r"\.([\w-]+)", last)) <= set(at.get("class", "").split()) and all(i == at.get("id") for i in re.findall(r"#([\w-]+)", last))


def _hidden(el: tuple) -> bool:
    return "hidden" in el[1] or bool(HIDE.search(re.sub(r"\s+", "", el[1].get("style", "")).lower()))


def spilled(before: str, after: str, layer: str) -> list[str]:
    """文は変えずに、見た目の指定で文字を消した・見出しの形を変えた、を見つける（<style> と骨組みに触れる層の直し）。"""
    a, b = read(before), read(after)
    was, now = _rules(a), _rules(b)
    new, moved = now - was, (now - was) + (was - now)
    texts = [i for i in b.items if i.layer == "text"]
    old = {i.text for i in a.items if any(map(_hidden, i.path))}
    out = []
    if any(any(HIDE.search(body) and any(_hits(sel, i.path[:n]) for n in range(1, len(i.path) + 1)) for sel, body in new) or (i.text not in old and any(map(_hidden, i.path))) for i in texts):
        out.append("テキストが見えるかどうか")
    heads = [[i.path for i in p.items if i.tag in ("h1", "h2")] for p in (a, b)]
    if layer != "look" and ([h[-1] for h in heads[0]] != [h[-1] for h in heads[1]] or any(_hits(sel, h) for sel, _ in moved for h in heads[1])):
        out.append("見出しの見た目")
    return out


def broken(before: str, after: str, layer: str) -> list[str]:
    """layer を直した結果、変わってはいけないものまで変わっていれば、その名前。

    図は、<svg> を箱で描き直す（その逆も）ことがあるので、ラベルが文字と図の間を移るのは許す。文が減るのは許さない。
    """
    diff = changed(before, after) - ALLOW[layer]
    if layer == "figure" and "text" in diff:
        a, b = read(before), read(after)
        was, now = (Counter(p.text + _labels(p)) for p in (a, b))      # 同じ文が 2 か所にあることもあるので、数で比べる
        if all(now[t] >= was[t] for t in a.text) and all(now[t] <= was[t] for t in b.text):
            diff.discard("text")
    return [NAMES[k] for k in NAMES if k in diff] + (spilled(before, after, layer) if "css" in ALLOW[layer] else [])


def numbers(src: str) -> set[str]:
    """書いてある数（足していないかを見るため）。文字と図のラベルから拾う。"""
    p = read(src)
    return {m.replace(",", "") for t in p.text + _labels(p) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}

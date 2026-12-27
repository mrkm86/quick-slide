"""画面の HTTP（標準ライブラリだけ）。localhost にだけ開く。

- 口は 127.0.0.1 だけ。Host がここ宛てでない要求は断る（ほかのサイトの名前を localhost に向ける手口を防ぐ）
- 設定で明示した名前（Access）からの要求も受ける。同じ機体の手前の中継が、ここへ流す形を前提にする
- 書き込む口（POST）は、JSON と専用の見出し（X-Slide）が要る。ほかのサイトのページからは送れない
- 資料（deck.html）は、砂場の枠の中で開かせる（資料の中身から、この口を呼べない）
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import shelf
from .desk import Busy, Desk
from .engine import REPO, deckio, oscompat, out_of, places
from .writer import WriterFailed

WEB = REPO / "web" / "studio"
PAGES = {"/": "index.html", "/studio.css": "studio.css", "/studio.js": "studio.js", "/live.js": "live.js"}
# タブ・ブックマーク・ホーム画面の印。/favicon.ico は、頁の指定を読まずに取りに来るブラウザ向け（中身は PNG）
ICONS = {"/icon.svg": ("icon.svg", "image/svg+xml"), "/favicon.ico": ("favicon.png", "image/png"), "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png")}
FILES = re.compile(r"(?:deck\.(?:html|pdf|pptx|mp4)|thumbs(?:-\d\d)?\.png|slides/slide-\d+\.png|slides/steps/slide-\d+-\d+\.png)")
HIDDEN = re.compile(r"hidden/([a-z0-9][a-z0-9_-]*\.png)")
WAIT = 20                          # 変わるのを待つ長さ（秒）
BODY = 2_000_000
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
mimetypes.add_type("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx")


def framed(deck: bytes) -> bytes:
    """スライドショーと、ページの動きを見る枠で開く資料に、画面の側の動き（frame.js）を足す。配る deck.html は変えない。資料の CSP は script をハッシュで絞るので、その分を足す。"""
    js = (WEB / "frame.js").read_text(encoding="utf-8").encode("utf-8")
    allow = f"script-src 'sha256-{base64.b64encode(hashlib.sha256(js).digest()).decode()}' ".encode()
    head, end, tail = deck.replace(b"script-src ", allow, 1).rpartition(b"</body>")
    return head + b"<script>" + js + b"</script>" + end + tail if end else deck


class Access:
    """localhost のほかに受ける名前と、開ける人。設定が無ければ何も足さない。

    user_header は手前の中継が付ける「誰か」の見出し。127.0.0.1 でだけ待ち受けるので、外からは中継を通らずに付けられない。
    """

    def __init__(self, cfg: object = None) -> None:
        cfg = {} if cfg is None else cfg
        if not isinstance(cfg, dict):
            raise ValueError("screen は項目の並びで書く")
        for k in cfg:
            if k not in ("allow_hosts", "user_header", "users"):
                raise ValueError(f"screen に知らない項目「{k}」がある")
        hosts, users, header = cfg.get("allow_hosts") or [], cfg.get("users") or [], cfg.get("user_header") or ""
        if not all(isinstance(x, list) and all(isinstance(v, str) and v.strip() for v in x) for x in (hosts, users)) or not isinstance(header, str):
            raise ValueError("screen の allow_hosts と users は文字の並び、user_header は文字で書く")
        if bool(header) != bool(users):                       # 片方だけだと、絞ったつもりで誰でも開ける
            raise ValueError("screen の user_header と users は、両方書く")
        self.hosts = frozenset(x.strip().lower() for x in hosts)
        self.users, self.header = frozenset(x.strip() for x in users), header.strip()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = oscompat.REUSE_ADDRESS        # 閉じた直後でも、同じ番号で開き直せる（ほかが使っている番号は取らない）

    def __init__(self, desk: Desk, port: int, access: Access | None = None) -> None:
        self.desk, self.access = desk, access or Access()
        self.desks: dict[str, Desk] = {}                 # 資料ごとの机（URL の /slides/<名前>）
        self.making = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def desk_for(self, key: str) -> Desk:
        """key の資料を受け持つ机。無ければ作る。資料が無ければ DeckError。key が空なら、一覧の机。"""
        with self.making:
            hub = self.desk
            if not key or (hub.root and hub.key(hub.root) == key):
                return hub
            if key not in self.desks:
                self.desks[key] = hub.sibling(key)
            return self.desks[key]

    def card(self, do: str, key: str, value) -> dict:
        """一覧のカードの操作。資料は一覧にある名前からだけ引く（要求の文字列から場所を組み立てない）。"""
        with self.making:
            hub = self.desk
            root = hub.find(key)
            holders = [d for d in (hub, *self.desks.values()) if d.root == root]
            if do == "trash" and any(d.todo for d in holders):      # 動かしたまま移すと、書き出しが元の場所にフォルダを作り直す
                raise Busy("この資料は頼みごとの途中なので、終わってから削除する")
            said, made = shelf.apply(hub.work, root, do, value)
            if do == "trash":
                for d in holders:
                    d.root = None
                if gone := self.desks.pop(key, None):
                    gone.close()
        hub.answer(said, said)
        return {"key": hub.key(made)} if made else {}

    def server_close(self) -> None:
        for d in getattr(self, "desks", {}).values():
            d.close()
        super().server_close()

    def server_bind(self) -> None:
        oscompat.bind_exclusively(self.socket)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"

    def log_message(self, *_a) -> None:          # 端末には、進みの文だけを出す
        pass

    def _send(self, code: int, body: bytes, kind: str, **more: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in more.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, x: dict) -> None:
        self._send(code, json.dumps(x, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _ours(self) -> bool:
        port, access = self.server.server_address[1], self.server.access
        host = (self.headers.get("Host") or "").lower()
        local = host in (f"127.0.0.1:{port}", f"localhost:{port}")
        if not local and host not in access.hosts:
            return False
        if not access.header:
            return True
        who = self.headers.get_all(access.header) or []
        if local and not who:                       # この機体から直に開いた。中継が付ける見出しがあれば、名前が何でも確かめる
            return True
        return len(who) == 1 and who[0] in access.users

    def do_GET(self) -> None:  # noqa: N802
        if not self._ours():
            return self._json(403, {"error": "この画面は localhost でだけ開ける"})
        u = urlsplit(self.path)
        page = "/" if u.path == "/slides" or u.path.startswith("/slides/") else u.path          # どの資料かは、画面の側が URL から読む
        if page in PAGES:
            f = WEB / PAGES[page]
            return self._send(200, f.read_bytes(), (mimetypes.guess_type(f.name)[0] or "text/plain") + "; charset=utf-8", Content_Security_Policy=CSP)
        if u.path in ICONS:
            name, kind = ICONS[u.path]
            return self._send(200, (WEB / name).read_bytes(), kind)
        if u.path == "/api/state":
            q = parse_qs(u.query)
            since = q.get("since", ["0"])[0]
            try:
                desk = self.server.desk_for(q.get("deck", [""])[0])
            except deckio.DeckError as e:
                return self._json(404, {"error": str(e)})
            return self._json(200, desk.wait(int(since), WAIT) if since.isdigit() and since != "0" else desk.state())
        if u.path.startswith("/d/"):
            return self._deck(unquote(u.path[3:]), not {"show", "live"}.isdisjoint(parse_qs(u.query)))
        return self._json(404, {"error": "無い"})

    do_HEAD = do_GET

    def _deck(self, path: str, frame: bool) -> None:
        for root in self.server.desk.decks():
            key = self.server.desk.key(root) + "/"
            if path.startswith(key) and (m := HIDDEN.fullmatch(path[len(key):])):      # 隠したページの前の絵（出力の外にある）
                f = places.work(root) / "hidden" / m[1]
                return self._send(200, f.read_bytes(), "image/png") if f.is_file() else self._json(404, {"error": "無い"})
            if path.startswith(key) and FILES.fullmatch(path[len(key):]):
                f = (out_of(root) / path[len(key):]).resolve()
                if not f.is_relative_to(out_of(root).resolve()) or not f.is_file():
                    break
                more = {"Content_Security_Policy": "sandbox allow-scripts allow-downloads"} if f.suffix == ".html" else {}
                kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                body = f.read_bytes()
                return self._send(200, framed(body) if frame and f.name == "deck.html" else body, kind + ("; charset=utf-8" if f.suffix == ".html" else ""), **more)
        return self._json(404, {"error": "無い"})

    def do_POST(self) -> None:  # noqa: N802
        size = self.headers.get("Content-Length") or ""
        if not size.isdigit() or int(size) > BODY:
            self.close_connection = True
            return self._json(413, {"error": "頼みごとが長すぎる"})
        raw = self.rfile.read(int(size))
        port = self.server.server_address[1]
        origin, host = self.headers.get("Origin"), (self.headers.get("Host") or "").lower()
        # 出どころは、この画面そのもの。許した名前は、同じ名前のページからだけ（手前の中継は https のことが多い）
        same = (f"http://{host}", f"https://{host}") if host in self.server.access.hosts else (f"http://127.0.0.1:{port}", f"http://localhost:{port}")
        if (not self._ours() or self.headers.get("X-Slide") != "1" or not (self.headers.get("Content-Type") or "").startswith("application/json")
                or origin not in (None, *same)):
            return self._json(403, {"error": "この口は、画面からだけ使える"})
        try:
            a = json.loads(raw)
            if not isinstance(a, dict):
                raise ValueError
        except ValueError:
            return self._json(400, {"error": "JSON が読めない"})
        try:
            got = self.server.card(str(a["do"]), str(a["deck"]), a.get("value")) if self.path == "/api/card" else {"n": self._do(self.path, a)}
        except (deckio.DeckError, WriterFailed) as e:
            return self._json(400, {"error": str(e)})
        except Busy as e:
            return self._json(409, {"error": str(e)})
        except (KeyError, TypeError, ValueError):
            return self._json(400, {"error": "頼みごとの形が違う"})
        return self._json(200, {"ok": True, **got})                   # n は順番待ちの何件目か（待たせない頼みは null）。key は複製でできた資料

    def _do(self, path: str, a: dict) -> None:
        desk = self.server.desk_for(unquote(self.headers.get("X-Deck") or ""))
        text = str(a.get("text") or "").strip()
        if path == "/api/say":
            if not text:
                raise deckio.DeckError("何をするかを書く")
            if text.rstrip("。") in ("止めて", "止める", "中止"):
                return desk.ask("stop")
            return desk.ask("say", text=text)
        if path == "/api/open":
            return desk.open(str(a["deck"]))
        if path == "/api/page":
            return desk.look(str(a["page"]), int(a.get("stop") or 0), max(1, int(a.get("stops") or 1)), a.get("viewed") is True)
        if path == "/api/memo":
            return desk.memo(a)
        if path == "/api/op":
            if not isinstance(a["op"], dict) or a["op"].get("do") not in ("words", "set", "mode", "move", "remove", "page-set"):
                raise ValueError
            return desk.ask("op", op=a["op"], label=str(a.get("label") or "画面からの直し"))
        if path in ("/api/undo", "/api/fill"):
            return desk.ask(path[5:], label={"undo": "元に戻す", "fill": "絵を描く"}[path[5:]])
        if path == "/api/pick":
            return desk.ask("pick", no=int(a["no"]), label=f"{int(a['no'])} 番の案にする")
        if path == "/api/export":
            return desk.ask("export", format=str(a["format"]), label=f"{str(a['format']).upper()} を書き出す")
        if path == "/api/stop":
            return desk.ask("stop")
        raise deckio.DeckError("知らない口")


def serve(desk: Desk, port: int, tries: int = 20, access: Access | None = None) -> Server:
    """port が埋まっていたら、その次を順に試す（0 なら空いている番号）。"""
    for n in range(tries if port else 1):
        try:
            return Server(desk, port + n if port else 0, access)
        except OSError:
            if n + 1 == (tries if port else 1):
                raise
    raise AssertionError

"""新しいリリースがあるかを 1 回だけ確かめる（docs/adr/0020-release-and-update-notice.md）。

- 版は SemVer（`MAJOR.MINOR.PATCH`。`-` の後ろはプレリリース）。正本は `quick_slide.__version__` で、
  プラグインのマニフェスト 2 つと揃える（tests/test_version.py）
- 確かめる先は GitHub の「最新のリリース」（`releases/latest`。下書きとプレリリースは入らない）だけ
- 送るのは決まった URL への GET 1 つだけ（User-Agent に版を載せる）。データの置き場の中身は何も送らない
- `python -m quick_slide.updates` が答えを JSON 1 行で出し、会話の更新（`quick_slide_update.py`）が読む。頼まれたときだけ動く
"""

from __future__ import annotations

import http.client
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import __version__

# 公開リポジトリ（確かめる先とリンクの元。ここ 1 か所に書く）
REPOSITORY = "mrkm86/quick-slide"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases"

TIMEOUT_SECONDS = 5
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_NOTES_CHARS = 20_000

# 確かめられなかった理由
UNREACHABLE = "unreachable"        # つながらない・GitHub が 404 以外のエラーを返した
NO_RELEASE = "no_release"          # リリースがまだ無い（公開前のリポジトリも 404 になる）
BAD_RESPONSE = "bad_response"      # 答えの形が読めない・版の形でない

_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
# タグの頭（`v2.1.0`。`claude plugin tag` の `quick-slide--v2.1.0` も読む）
_TAG_PREFIX = re.compile(r"^(?:quick-slide--)?v")


class FetchFailed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def parse_version(text: Any) -> tuple | None:
    """SemVer の比べ方の鍵。版の形でなければ None。正式版はプレリリースより新しい（2.1.0-rc.1 < 2.1.0）。"""
    if not isinstance(text, str):
        return None
    m = _SEMVER.match(text.strip())
    if not m:
        return None
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if m.group(4) is None:
        return (*core, 1, ())
    ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in m.group(4).split("."))
    return (*core, 0, ids)


def version_from_tag(tag: Any) -> str | None:
    if not isinstance(tag, str):
        return None
    version = _TAG_PREFIX.sub("", tag.strip(), count=1)
    return version if parse_version(version) is not None else None


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return a is not None and b is not None and a > b


def fetch_latest() -> bytes:
    """GitHub の最新のリリースを 1 回取る（試験は差し替える）。"""
    req = urllib.request.Request(LATEST_RELEASE_API, headers={
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"QuickSlide/{__version__}",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            data = resp.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise FetchFailed(NO_RELEASE if exc.code == 404 else UNREACHABLE) from None
    except (OSError, ValueError, http.client.HTTPException):
        raise FetchFailed(UNREACHABLE) from None
    if len(data) > MAX_RESPONSE_BYTES:
        raise FetchFailed(BAD_RESPONSE)
    return data


def read_release(data: bytes) -> dict[str, Any]:
    """GitHub の答えから、要るものだけを抜く。リンクは公開リポジトリのリリースの頁に限る。"""
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise FetchFailed(BAD_RESPONSE) from None
    if not isinstance(obj, dict):
        raise FetchFailed(BAD_RESPONSE)
    tag = obj.get("tag_name")
    version = version_from_tag(tag)
    if version is None:
        raise FetchFailed(BAD_RESPONSE)
    url = obj.get("html_url")
    if not (isinstance(url, str) and url.startswith(RELEASES_PAGE + "/tag/")):
        url = f"{RELEASES_PAGE}/tag/{urllib.parse.quote(str(tag), safe='')}"
    notes = obj.get("body") if isinstance(obj.get("body"), str) else ""
    if len(notes) > MAX_NOTES_CHARS:
        notes = notes[:MAX_NOTES_CHARS].rstrip() + "\n…（続きはリリースの頁で）"
    return {"version": version, "url": url, "notes": notes.strip()}


def check() -> dict[str, Any]:
    """いま確かめた答え。確かめられなければ、理由を error に入れて返す。"""
    try:
        release = read_release(fetch_latest())
    except FetchFailed as exc:
        return {"current_version": __version__, "latest_version": None, "update_available": False,
                "release_url": None, "notes": None, "error": exc.code}
    return {"current_version": __version__, "latest_version": release["version"],
            "update_available": is_newer(release["version"], __version__),
            "release_url": release["url"], "notes": release["notes"], "error": None}


if __name__ == "__main__":
    sys.stdout.write(json.dumps(check(), ensure_ascii=False) + "\n")

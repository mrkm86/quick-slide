"""新しいリリースの確かめ（docs/adr/0020-release-and-update-notice.md）。GitHub は叩かない（取る所を差し替える）。

- 版の比べ方（SemVer。プレリリースは正式版より古い）とタグの読み方
- GitHub の答えの読み方（リンクは公開リポジトリのリリースの頁だけ・本文の長さ）と、確かめられなかったときの答え
"""

from __future__ import annotations

import json
import unittest
from unittest import mock

import helpers  # noqa: F401 — src を import できるようにする

from quick_slide import updates as U


def release(tag: str = "v2.1.0", **extra) -> bytes:
    body = {"tag_name": tag, "name": f"Quick Slide {tag.lstrip('v')}", "html_url": f"{U.RELEASES_PAGE}/tag/{tag}",
            "published_at": "2026-11-01T00:00:00Z", "body": "### 追加\n\n- 新しいこと"}
    body.update(extra)
    return json.dumps(body).encode("utf-8")


class VersionTests(unittest.TestCase):
    def test_semver_order(self) -> None:
        self.assertTrue(U.is_newer("2.1.0", "2.0.0"))
        self.assertTrue(U.is_newer("2.0.10", "2.0.9"))
        self.assertTrue(U.is_newer("3.0.0", "2.99.99"))
        self.assertTrue(U.is_newer("2.1.0", "2.1.0-rc.1"))
        self.assertTrue(U.is_newer("2.1.0-rc.2", "2.1.0-rc.1"))
        self.assertTrue(U.is_newer("2.1.0-rc.10", "2.1.0-rc.9"))
        self.assertFalse(U.is_newer("2.0.0", "2.0.0"))
        self.assertFalse(U.is_newer("2.0.0", "2.1.0"))
        self.assertFalse(U.is_newer("2.1.0-rc.1", "2.1.0"))

    def test_not_versions_are_never_newer(self) -> None:
        for bad in ("", "2.1", "v2.1.0", "2.1.0.1", "02.1.0", "2.1.0a1", None, 3):
            self.assertIsNone(U.parse_version(bad), bad)
            self.assertFalse(U.is_newer(bad, "2.0.0"), bad)  # type: ignore[arg-type]

    def test_tags(self) -> None:
        self.assertEqual(U.version_from_tag("v2.1.0"), "2.1.0")
        self.assertEqual(U.version_from_tag("2.1.0"), "2.1.0")
        self.assertEqual(U.version_from_tag("quick-slide--v2.1.0"), "2.1.0")
        self.assertIsNone(U.version_from_tag("release-2.1"))
        self.assertIsNone(U.version_from_tag(None))

    def test_current_version_is_semver(self) -> None:
        from quick_slide import __version__
        self.assertIsNotNone(U.parse_version(__version__))


class ReadReleaseTests(unittest.TestCase):
    def test_reads_the_version_and_the_notes(self) -> None:
        got = U.read_release(release())
        self.assertEqual(got["version"], "2.1.0")
        self.assertEqual(got["url"], f"{U.RELEASES_PAGE}/tag/v2.1.0")
        self.assertEqual(got["notes"], "### 追加\n\n- 新しいこと")

    def test_link_is_only_our_release_page(self) -> None:
        for url in ("https://example.com/x", f"{U.RELEASES_PAGE}evil/tag/v2.1.0", "javascript:alert(1)", None):
            got = U.read_release(release(html_url=url))
            self.assertEqual(got["url"], f"{U.RELEASES_PAGE}/tag/v2.1.0", url)

    def test_long_notes_are_cut(self) -> None:
        got = U.read_release(release(body="あ" * (U.MAX_NOTES_CHARS + 50)))
        self.assertLessEqual(len(got["notes"]), U.MAX_NOTES_CHARS + 40)
        self.assertIn("リリースの頁", got["notes"])

    def test_bad_answers(self) -> None:
        for data in (b"not json", b"[]", json.dumps({"tag_name": "nightly"}).encode(), b"\xff"):
            with self.assertRaises(U.FetchFailed) as ctx:
                U.read_release(data)
            self.assertEqual(ctx.exception.code, U.BAD_RESPONSE)


class CheckTests(unittest.TestCase):
    def ask(self, answer, current: str = "2.0.0") -> dict:
        with mock.patch.object(U, "__version__", current), mock.patch.object(U, "fetch_latest", side_effect=[answer]):
            return U.check()

    def test_newer_same_and_older(self) -> None:
        got = self.ask(release("v2.1.0"))
        self.assertEqual((got["current_version"], got["latest_version"], got["update_available"], got["error"]), ("2.0.0", "2.1.0", True, None))
        self.assertEqual(got["release_url"], f"{U.RELEASES_PAGE}/tag/v2.1.0")
        for tag in ("v2.0.0", "v1.9.0"):
            self.assertFalse(self.ask(release(tag))["update_available"], tag)

    def test_a_failure_says_why(self) -> None:
        got = self.ask(U.FetchFailed(U.UNREACHABLE))
        self.assertEqual((got["error"], got["latest_version"], got["update_available"]), (U.UNREACHABLE, None, False))
        self.assertEqual(self.ask(b"[]")["error"], U.BAD_RESPONSE)


if __name__ == "__main__":
    unittest.main()

"""書き出しでフォントの CSS を絞る部分（`core/web/open_slide_fonts.mjs`）の、画面の要らない関数。本物の Node で呼ぶ。"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from helpers import REPO

MODULE = REPO / "core" / "web" / "open_slide_fonts.mjs"


@unittest.skipUnless(shutil.which("node"), "node が無い")
class OpenSlideFontsTests(unittest.TestCase):
    def node(self, script: str):
        code = f"import * as F from {json.dumps(MODULE.as_uri())};\nprocess.stdout.write(JSON.stringify((() => {{ {script} }})()));"
        r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_only_loaded_faces_are_picked(self) -> None:
        got = self.node("""
          const css = `/* [0] */ @font-face { font-family: 'Qs Fiction'; font-weight: bold;
              src: url(a.woff2) format('woff2'); unicode-range: U+0000-00FF, U+4??; }
            @font-face { font-family: 'Qs Fiction'; font-weight: 700; src: url(b.woff2); unicode-range: U+3000-30FF; }
            @font-face { font-family: 'Qs Fiction'; font-weight: 400; src: url(c.woff2); unicode-range: U+0-FF, U+400-4FF; }`;
          const faces = F.parseFaces(css, 'http://fonts.test/css/all.css');
          const used = new Set([F.faceKey({ family: '"Qs Fiction"', weight: '700', style: 'normal', unicodeRange: 'U+0-FF, U+400-4FF' })]);
          return { all: faces.length, picked: F.pickFaces(faces, used).map((f) => [f.urls, f.body.includes(f.urls[0])]) };
        """)
        self.assertEqual(got, {"all": 3, "picked": [[["http://fonts.test/css/a.woff2"], True]]})

    def test_same_face_is_written_once_and_answer_does_not_change(self) -> None:
        got = self.node("""
          const gone = new Set();
          const isFirst = F.firstOnly((rule) => !gone.has(rule));
          const asked = [isFirst('k', 'a'), isFirst('k', 'b'), isFirst('k', 'a'), isFirst('k', 'b'), isFirst('other', 'b')];
          gone.add('a');
          return [...asked, isFirst('k', 'b'), isFirst('k', 'b')];
        """)
        self.assertEqual(got, [True, False, True, False, True, True, True])

    def test_success_after_failure_and_reload_are_forgotten(self) -> None:
        got = self.node("""
          const book = F.ledger();
          const state = () => [[...book.failed.keys()], [...book.sizes.keys()], book.pending.size];
          const run = (req, url, how) => { book.start(req); book.end(req, url, how); };
          run(1, 'a', { error: 'net::ERR_FAILED' }); run(2, 'b', { status: 404 }); run(3, 'c', { error: 'net::ERR_ABORTED' });
          const first = state();
          run(4, 'a', { status: 200, size: 10 });
          const retried = state();
          book.start(5); book.navigated(); book.end(5, 'old', { status: 500 });
          return [first, retried, state()];
        """)
        self.assertEqual(got, [[["a", "b"], [], 0], [["b"], ["a"], 0], [[], [], 0]])

    def test_ui_font_of_open_slide_is_not_the_deck(self) -> None:
        got = self.node("""
          return ['http://localhost:5173/@fs/w/node_modules/@fontsource-variable/geist/files/g.woff2',
                  'http://fonts.test/node_modules/@fontsource-variable/geist/files/g.woff2',
                  'http://localhost:5173/@fs/w/slides/a/assets/g.woff2'].map(F.uiFont);
        """)
        self.assertEqual(got, [True, False, False])

    def test_loaded_faces_that_were_not_embedded_are_listed_by_face(self) -> None:
        got = self.node("""
          const used = new Set(['qs|400|normal|0-255', 'qs|700|normal|256-511', 'qs|700|normal|0-255', 'other|400|normal|0-255']);
          return F.missingFaces(used, new Set(['qs']), new Set(['qs|400|normal|0-255']), new Set(['qs|700|normal|0-255']));
        """)
        self.assertEqual(got, ["qs|700|normal|256-511"])

    def test_total_over_the_limit_names_the_largest_font(self) -> None:
        got = self.node("""
          const sizes = new Map([['http://fonts.test/small', 1048576], ['http://fonts.test/big', 3 * 1048576]]);
          return [F.overLimit(sizes, 4 * 1048576), F.overLimit(sizes, 2 * 1048576)];
        """)
        self.assertIsNone(got[0])
        for words in ("4 MB", "2 MB", "http://fonts.test/big", "3 MB"):
            self.assertIn(words, got[1])


if __name__ == "__main__":
    unittest.main()

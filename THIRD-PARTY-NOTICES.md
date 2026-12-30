# 第三者の著作物

このリポジトリに同梱している第三者の著作物と、そのライセンスです。
ルートの [`LICENSE`](LICENSE) の対象ではありません。それぞれのライセンスに従います。

## open-slide（`@open-slide/core`）

| 項目 | 内容 |
|---|---|
| 置き場所 | `open-slide/` |
| 版 | 2.6.0（タグ `@open-slide/core@2.6.0`、コミット `f6fbfe2424429b030f761a2e2cea269550c639cf` の `packages/core`） |
| 出どころ | <https://github.com/open-slide/open-slide> |
| ライセンス | MIT |
| 著作権表示 | Copyright (c) 2026 Yiwei Ho |
| ライセンスの全文 | [`open-slide/LICENSE`](open-slide/LICENSE)（上流の根の `LICENSE` のまま） |

`open-slide/dist/` は、上の版の `src/` から作った生成物で、同じライセンスに従います。
`open-slide/src/` には、次の第三者に由来する部品があります（下の 2 節）。

導入のときに npm が取りに行く依存ソフトは、このリポジトリに同梱していません。それぞれのライセンスに従います。

## shadcn/ui

| 項目 | 内容 |
|---|---|
| 置き場所 | `open-slide/src/app/components/ui/`（部品）と `components/command/command.tsx`、それらが使う `open-slide/src/app/lib/utils.ts` の `cn`、`open-slide/src/app/styles.css` の `data-*` の variant と角丸の段階（上流が手を入れたもの） |
| 出どころ | <https://github.com/shadcn-ui/ui> |
| ライセンス | MIT |

原典の `LICENSE.md` の全文:

```text
MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## svgl

| 項目 | 内容 |
|---|---|
| 置き場所 | `open-slide/src/app/components/agent/provider-logo.tsx` の 2 つのロゴ（`claude-ai-icon`・`openai`） |
| 出どころ | <https://github.com/pheralb/svgl>（<https://svgl.app>） |
| ライセンス | MIT |

ロゴは各社の商標です。svgl の MIT ライセンスは、商標を使う権利を与えるものではありません。

原典の `LICENSE` の全文:

```text
MIT License

Copyright (c) 2022 Pablo Hdez

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

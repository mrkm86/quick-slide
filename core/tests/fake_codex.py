#!/usr/bin/env python3
"""偽物の codex（本物を呼ばずに、層・場面・透過・やり直し・認証を確かめる）。本物と同じ場所に PNG を 1 枚置く。

    FAKE_CODEX_LOG   呼ばれるたびに 1 行（JSON）を書くフォルダ（必須）
    FAKE_CODEX_MODE  ok（既定）/ opaque_first（透過を頼まれても、1 回目は塗った絵）/ opaque（いつも塗った絵）/ none（絵を返さない）/ auth（失効）
                     / band_first（1 回目だけ下端の帯に描く）/ band（いつも帯に描く）
"""
import json
import os
import pathlib
import sys
import time
import uuid

LOG = pathlib.Path(os.environ["FAKE_CODEX_LOG"])
MODE = os.environ.get("FAKE_CODEX_MODE", "ok")


def main():
    from PIL import Image, ImageDraw
    argv = sys.argv[1:]
    if argv[:2] == ["login", "status"]:
        print("Logged in using ChatGPT")
        return 0
    text = sys.stdin.buffer.read().decode("utf-8")
    text = text.split("Design instruction:\n", 1)[-1]
    LOG.mkdir(parents=True, exist_ok=True)
    first = text.splitlines()[0]
    n = sum(json.loads(p.read_text(encoding="utf-8"))["first"] == first for p in LOG.glob("*.json")) + 1
    refs = [argv[i + 1] for i, a in enumerate(argv) if a == "-i"]
    (LOG / f"{time.time_ns()}-{uuid.uuid4().hex[:6]}.json").write_text(json.dumps(
        {"first": first, "text": text, "refs": len(refs), "api_key": "OPENAI_API_KEY" in os.environ, "at": time.time()}, ensure_ascii=False), encoding="utf-8")
    if MODE == "auth":
        print("ERROR: token_revoked: sign in again", file=sys.stderr)
        return 1
    if MODE == "none":
        return 0
    clear = "アルファチャンネル" in text and MODE != "opaque" and not (MODE == "opaque_first" and n == 1)
    w, h = 1000, 800
    im = Image.new("RGBA" if clear else "RGB", (w, h), (0, 0, 0, 2) if clear else (240, 240, 240))
    ImageDraw.Draw(im).ellipse((300, 200, 700, 600), fill=(30, 80, 200, 253) if clear else (30, 80, 200))
    if MODE == "band" or (MODE == "band_first" and n == 1):
        ImageDraw.Draw(im).rectangle((200, h - 40, 800, h), fill=(20, 20, 20))
    out = pathlib.Path(os.environ["CODEX_HOME"]) / "generated_images" / uuid.uuid4().hex
    out.mkdir(parents=True)
    im.save(out / "exec-1.png")
    print('{"type":"turn.completed"}')
    return 0


if __name__ == "__main__":
    sys.exit(main())

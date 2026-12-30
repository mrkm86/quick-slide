// open-slide の 1 ページ表示の中で動く測定（docs/adr/0065）。open-slide-check.mjs が、この 1 本を画面に評価して呼ぶ。
// 画面に置くのは window.__qsOpenSlide だけ。ページは 1 回ごとに開き直すので、変えたスタイルは戻さない。
window.__qsOpenSlide = (() => {
  // 字の枠と大きさを測る。返り値は指摘の行と、色を測る字の並び
  const measure = (L) => {
    const root = document.querySelector("[data-osd-canvas]");
    const cs = new Map();
    const st = (el) => { let s = cs.get(el); if (!s) cs.set(el, (s = getComputedStyle(el))); return s; };
    const isSvg = (el) => el instanceof SVGElement && !(el instanceof SVGSVGElement && !el.ownerSVGElement);
    const alpha = (c) => { const m = /^rgba?\(([^)]+)\)$/.exec(c); if (!m) return c === "transparent" ? 0 : 1; const p = m[1].split(/[\s,/]+/).filter(Boolean); return p.length > 3 ? parseFloat(p[3]) : 1; };
    // 画面の上で実際に掛かる倍率と、傾き・回転の有無。祖先の変形も重ねる
    const mats = new Map();
    function mat(el) {
      if (!el || el === root) return { s: 1, skew: false };
      let m = mats.get(el);
      if (m) return m;
      const up = mat(isSvg(el) && el.ownerSVGElement ? el.ownerSVGElement : el.parentElement);
      if (isSvg(el) && el.getScreenCTM) {
        const c = el.getScreenCTM();
        m = c ? { s: Math.sqrt(Math.abs(c.a * c.d - c.b * c.c)), skew: up.skew || Math.abs(c.b) > 0.02 * Math.abs(c.a) + 0.001 } : up;
      } else {
        const s = st(el);
        let t = new DOMMatrix(s.transform === "none" ? "" : s.transform);
        if (s.rotate && s.rotate !== "none") t = t.rotate(parseFloat(s.rotate.split(" ").pop()) || 0);
        let k = Math.sqrt(Math.abs(t.a * t.d - t.b * t.c));
        if (s.scale && s.scale !== "none") k *= Math.abs(parseFloat(s.scale));
        if (s.zoom && s.zoom !== "1" && s.zoom !== "normal") k *= parseFloat(s.zoom) || 1;
        m = { s: up.s * k, skew: up.skew || Math.abs(t.b) > 0.02 || Math.abs(t.c) > 0.02 || !t.is2D };
      }
      mats.set(el, m);
      return m;
    }
    const cv = document.createElement("canvas").getContext("2d");
    const inkCache = new Map();
    function ink(font, ch) {
      const k = font + "\u0000" + ch;
      let m = inkCache.get(k);
      if (!m) { cv.font = font; const t = cv.measureText(ch); inkCache.set(k, (m = { fa: t.fontBoundingBoxAscent, fd: t.fontBoundingBoxDescent, a: t.actualBoundingBoxAscent, d: t.actualBoundingBoxDescent, l: t.actualBoundingBoxLeft, r: t.actualBoundingBoxRight, w: t.width })); }
      return m;
    }
    // 同じ段落の中の字どうしは、重なりを数えない。その「段落」に当たる要素
    const blockOf = (el) => { if (isSvg(el)) return el.closest("text") || el; let e = el; while (e !== root && /^(inline|contents|ruby)/.test(st(e).display) && !/^inline-(block|flex|grid)$/.test(st(e).display)) e = e.parentElement; return e; };
    const EMOJI = /(?:\p{Emoji_Presentation}|\p{Extended_Pictographic}\uFE0F)[\uFE0F\u200D\p{Extended_Pictographic}\p{Emoji_Modifier}]*/gu;
    const range = document.createRange();
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const runs = [];
    // 見えている字を 1 字ずつ取り、行の枠でなく字の形が占める枠にする（傾き・縦書きは縮めた枠で代える）
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const el = n.parentElement;
      if (!n.data.trim() || !el || /^(script|style|template)$/.test(el.localName) || el.closest("defs,title,desc,metadata,clipPath,mask,marker,pattern,symbol")) continue;
      if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const s = st(el), m = mat(el), chars = [];
      const font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
      const vertical = s.writingMode.startsWith("vertical"), upper = s.textTransform === "uppercase";
      const emo = [...n.data.matchAll(EMOJI)].map((q) => [q.index, q.index + q[0].length]);
      let i = 0;
      for (const ch of n.data) {
        const at = i; i += ch.length;
        if (!ch.trim()) continue;
        range.setStart(n, at); range.setEnd(n, i);
        const r = range.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        let box;
        if (m.skew || vertical) { const k = m.skew ? 0.62 : 0.86; box = [r.left + r.width * (1 - k) / 2, r.top + r.height * (1 - k) / 2, r.width * k, r.height * k]; }
        else {
          const t = ink(font, upper ? ch.toUpperCase() : ch), k = r.height / Math.max(1, t.fa + t.fd), kx = t.w ? r.width / t.w : k;
          box = [r.left - t.l * kx, r.top + (t.fa - t.a) * k, Math.max(1, (t.l + t.r) * kx), Math.max(1, (t.a + t.d) * k)];
        }
        chars.push([...box, emo.some(([a, b]) => at >= a && at < b)]);
      }
      if (!chars.length) continue;
      const x0 = Math.min(...chars.map((c) => c[0])), y0 = Math.min(...chars.map((c) => c[1])), x1 = Math.max(...chars.map((c) => c[0] + c[2])), y1 = Math.max(...chars.map((c) => c[1] + c[3]));
      // pure: 指定した色がそのまま画面に出る（透過・効果が掛かっていない）
      const fill = isSvg(el) ? s.fill : (s.webkitTextFillColor || s.color);
      let pure = alpha(fill) === 1 && /^rgb/.test(fill);
      for (let e = el; e && e !== root; e = e.parentElement) {
        const q = st(e);
        if (q.opacity !== "1" || q.mixBlendMode !== "normal" || q.filter !== "none" || (q.maskImage && q.maskImage !== "none") || q.backgroundClip === "text") pure = false;
      }
      runs.push({ el, block: blockOf(el), chars, box: [x0, y0, x1 - x0, y1 - y0], fs: parseFloat(s.fontSize) * m.s, bold: parseInt(s.fontWeight, 10) >= 600, pure, fill, text: n.data.replace(/\s+/g, " ").trim().slice(0, 20) });
    }

    const found = [], once = new Set();
    // 同じ段落・同じ種類は 1 件にする
    const add = (kind, run, detail) => { const k = kind + "|" + runs.findIndex((r) => r.block === run.block); if (once.has(k)) return; once.add(k); found.push(`${kind}「${run.text}」(x${Math.round(run.box[0])} y${Math.round(run.box[1])}) ${detail}`); };
    for (const run of runs) {
      // はみ出しを隠す祖先の箱（画面いっぱいの箱は、舞台の外として別に見る）
      const clips = [];
      for (let e = run.el; e && e !== root; e = e.parentElement) {
        const s = st(e);
        if (isSvg(e) || /^(inline|contents)$/.test(s.display) || !/(hidden|clip|scroll|auto)/.test(s.overflowX + s.overflowY) || mat(e).skew) continue;
        const r = e.getBoundingClientRect();
        if (r.width < 1919 || r.height < 1079) clips.push(r);
      }
      // 重なりを比べるのは、切られずに残っている字だけ
      run.seen = run.chars.filter(([x, y, w, h]) => [...clips, root.getBoundingClientRect()].every((r) => x + w / 2 > r.left && x + w / 2 < r.right && y + h / 2 > r.top && y + h / 2 < r.bottom));
      let cut = 0, out = 0;
      for (const [x, y, w, h] of run.chars) {
        for (const r of clips) cut = Math.max(cut, r.left - x, r.top - y, x + w - r.right, y + h - r.bottom);
        out = Math.max(out, -x, -y, x + w - 1920, y + h - 1080);
      }
      run.cut = cut > 2 || out > 1;
      if (cut > 2) add("字が切れている", run, `箱の外へ ${Math.ceil(cut)}px`);
      else if (out > 1) add("はみ出し", run, `1920×1080 の外へ ${Math.ceil(out)}px`);
      // 判定と表示は、小数第 2 位に丸めた同じ値
      const size = Math.round(run.fs * 100) / 100;
      if (size < L.min_text) add("小さい字", run, `${size}px（${L.min_text}px 以上にする）`);
    }
    const hit = (a, b) => Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]) > 0 && Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]) > 0;
    for (let i = 0; i < runs.length; i++) for (let j = i + 1; j < runs.length; j++) {
      const a = runs[i], b = runs[j];
      if (a.block === b.block || !hit(a.box, b.box)) continue;
      if (a.seen.some((p) => hit(p, b.box) && b.seen.some((q) => Math.min(p[0] + p[2], q[0] + q[2]) - Math.max(p[0], q[0]) > 2 && Math.min(p[1] + p[3], q[1] + q[3]) - Math.max(p[1], q[1]) > 2)))
        add("字の重なり", a, `と「${b.text}」が重なる`);
    }
    return { found, runs: runs.filter((r) => !r.cut).map((r) => ({ chars: r.chars.filter((c) => !c[4]).map((c) => c.slice(0, 4)), box: r.box, text: r.text, fs: r.fs, bold: r.bold, pure: r.pure, fill: r.fill })) };
  };

  // 字の色だけを透明にする。この前後の 2 枚の差が字の画素で、後の 1 枚が字の下の地になる
  const hideText = () => {
    for (const el of document.querySelectorAll("[data-osd-canvas] *"))
      if (getComputedStyle(el).backgroundClip === "text") el.setAttribute("data-qs-cliptext", "");
    const css = document.createElement("style");
    css.textContent = "*,*::before,*::after{transition:none!important}*{-webkit-text-fill-color:transparent!important;-webkit-text-stroke-color:transparent!important}svg text,svg tspan,svg textPath{fill:transparent!important;stroke:transparent!important}[data-qs-cliptext]{background:none!important}";
    document.head.append(css);
  };

  // 2 枚の画像（字あり a・字なし b）から、字ごとのコントラストを測る
  const contrast = async ({ a, b, runs, L }) => {
    const data = async (src) => {
      const im = new Image(); im.src = src; await im.decode();
      const cv = document.createElement("canvas"); cv.width = 1920; cv.height = 1080;
      const c = cv.getContext("2d", { willReadFrequently: true }); c.drawImage(im, 0, 0);
      return c.getImageData(0, 0, 1920, 1080).data;
    };
    const A = await data(a), B = await data(b);
    const lin = new Float64Array(256).map((_, i) => { const v = i / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    const lum = (r, g, bl) => 0.2126 * lin[r] + 0.7152 * lin[g] + 0.0722 * lin[bl];
    const ratio = (x, y) => (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
    const hex = (r, g, bl) => "#" + [r, g, bl].map((v) => v.toString(16).padStart(2, "0")).join("");
    const found = [];
    for (const run of runs) {
      const got = [];
      let lost = 0, seen = 0;
      const solid = run.pure ? run.fill.match(/[\d.]+/g).slice(0, 3).map((v) => Math.round(+v)) : null;
      for (const c of run.chars) {
        const thin = c[3] < run.fs * 0.25 ? run.fs * 0.35 : 0;      // 横棒のように背の低い字は、上下に広げて画素を拾う
        const x0 = Math.max(0, Math.floor(c[0])), y0 = Math.max(0, Math.floor(c[1] - thin)), x1 = Math.min(1920, Math.ceil(c[0] + c[2])), y1 = Math.min(1080, Math.ceil(c[1] + c[3] + thin));
        if (x1 - x0 < 1 || y1 - y0 < 1) continue;
        seen++;
        const step = Math.max(1, Math.floor(Math.sqrt(((x1 - x0) * (y1 - y0)) / 3000)));
        const px = [];
        let max = 0;
        for (let y = y0; y < y1; y += step) for (let x = x0; x < x1; x += step) {
          const i = (y * 1920 + x) * 4, d = Math.max(Math.abs(A[i] - B[i]), Math.abs(A[i + 1] - B[i + 1]), Math.abs(A[i + 2] - B[i + 2]));
          if (d > max) max = d;
          px.push([d, i]);
        }
        if (max < 5) { lost++; continue; }       // 字を消しても画面が変わらない = 見えていなかった字
        const core = px.filter((q) => q[0] >= max * 0.7);
        const avg = [0, 1, 2].map((k) => Math.round(core.reduce((n, [, i]) => n + A[i + k], 0) / core.length));
        // 線の細い字は画素の色が地に寄る。指定の色に近く出ているなら、指定の色を字の色にする
        const fg = solid && Math.max(...solid.map((v, k) => Math.abs(v - avg[k]))) < 90 ? solid : avg, lf = lum(...fg);
        const ks = core.map(([, i]) => [ratio(lf, lum(B[i], B[i + 1], B[i + 2])), i]).sort((x, y) => x[0] - y[0]);
        const w = ks[Math.floor(ks.length * 0.2)];
        got.push({ k: w[0], fg: hex(...fg), bg: hex(B[w[1]], B[w[1] + 1], B[w[1] + 2]) });
      }
      const at = `「${run.text}」(x${Math.round(run.box[0])} y${Math.round(run.box[1])})`;
      if (!seen) continue;
      if (lost === seen || (lost >= 2 && lost > seen * 0.25)) { found.push(`字が見えない${at} 何かに隠れているか、地と同じ色`); continue; }
      if (!got.length) continue;
      const need = run.fs >= L.large || (run.bold && run.fs >= L.large_bold) ? L.contrast_large : L.contrast;
      got.sort((x, y) => x.k - y.k);
      const w = got[Math.floor(got.length * 0.1)];
      if (w.k < need - 0.05) found.push(`薄い字${at} コントラスト ${w.k.toFixed(2)}:1（${need}:1 以上。字 ${w.fg}・地 ${w.bg}）`);
    }
    return found;
  };

  // 動きを止める。終わりのある動きは終わりの形にし、終わりの無い動きは取り消す。
  // 返すのは、止めた形が描かれてから（すぐ撮ると、前のコマが写ることがある）
  const settle = () => {
    for (const a of document.getAnimations()) {
      const end = a.effect ? a.effect.getComputedTiming().endTime : 0;
      try {
        if (Number.isFinite(end)) a.finish();
        else a.cancel();
      } catch {
        a.cancel();
      }
    }
    return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())));
  };

  // 字の枠の位置。2 枚を撮る前と後で比べる
  const layout = () => {
    const root = document.querySelector("[data-osd-canvas]");
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    const out = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (!n.data.trim()) continue;
      range.selectNodeContents(n);
      const r = range.getBoundingClientRect();
      out.push([n.data, Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]);
    }
    return JSON.stringify(out);
  };

  return { measure, hideText, contrast, settle, layout };
})();

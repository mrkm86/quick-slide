// 検査の本体（ADR 0003・0010）。ブラウザの中だけで動く、自己完結の 1 ファイル。Node・puppeteer・通信は使わない。
//
// 手元では engine.mjs が headless Chrome でこれを呼ぶ。配る deck.html にも同じものが入っていて、?check（#check・Shift+C）で、
// 開いた画面の上で検査を走らせて結果を重ねて見せる。既定では何もしない。
//
//   measure(L)            今出ているページ（.qs-page.qs-on）の DOM を測る。座標はどれも舞台（1920×1080）の px。文字は字面（インク）の枠で見る
//   pixels({a, b, …})     描いた画素で確かめる。a = 普通の画面、b = 文字だけを消した画面（PNG などの data URI）
//   judge(m, px)          測った値から、指摘の並びを作る
//   whole(pages)          資料全体を見ないと分からない警告を、ページの findings に足す
//   run()                 上の 4 つを、開いた画面の上で全ページに流す。画面の写しは、ページ自身を SVG に入れて作る（snap）
//   show() / hide()       結果を画面に重ねる / しまう
(function () {
"use strict";
const LIMITS = { min_text: 24, min_note: 18, max_chars: 320, safe: 40, contrast: 4.5, contrast_large: 3, large: 36, large_bold: 28, line_contrast: 1.5 };

/** 画像（data URI）を 1920×1080 に描いた 2D の文脈。 */
async function dataOf(src) {
  const im = new Image();
  im.src = src;
  await im.decode();
  const cv = document.createElement("canvas");
  cv.width = 1920; cv.height = 1080;
  const c = cv.getContext("2d", { willReadFrequently: true });
  c.drawImage(im, 0, 0, 1920, 1080);
  return c;
}

/** 窓が舞台より小さいとき、その間だけ舞台を縮めて全体を窓に入れる（elementsFromPoint は窓の中しか見ない）。 */
function fitWindow() {
  const stage = document.getElementById("qs-stage"), k = Math.min(1, innerWidth / 1920, innerHeight / 1080);
  if (k === 1 || !stage) return { k: 1, back() {} };
  stage.style.setProperty("transform-origin", "0 0", "important");
  stage.style.setProperty("transform", `scale(${k})`, "important");
  return { k, back() { stage.style.removeProperty("transform-origin"); stage.style.removeProperty("transform"); } };
}

// --- 測る ---------------------------------------------------------------------------------------
/** 要素の番号。同じ見た目の名前（label）の別の要素を、段をまたいで見分ける。結果には残さない（whole が外す）。 */
const refs = new WeakMap();
let lastRef = 0;
function ref(el) { if (!refs.has(el)) refs.set(el, ++lastRef); return refs.get(el); }
/** last=false は途中の段。文字の読みやすさ・重なり・はみ出しだけを見て、並びの警告は最後の段に任せる。 */
function measure(L, last = true) {
  const page = document.querySelector(".qs-page.qs-on");
  const section = page.querySelector(":scope > section");
  const findings = [];
  /** el は要素か、[要素, 重なった相手]。 */
  const add = (level, rule, el, detail, fix, rect, px) => findings.push({ level, rule, target: label([el].flat()[0]), ref: [el].flat().map((e) => (e ? ref(e) : 0)).join("-"), detail, fix, rect: rect ? rect.map((v) => Math.round(v)) : null, px: px || null });
  const cs = new Map();
  const st = (el) => { let s = cs.get(el); if (!s) cs.set(el, (s = getComputedStyle(el))); return s; };
  const isSvg = (el) => el instanceof SVGElement && !(el instanceof SVGSVGElement && !el.ownerSVGElement);
  const clean = (id) => id.replace(/^.*?--/, "");
  function label(el) {
    if (!el) return "";
    const parts = [];
    for (let e = el, n = 0; e && e !== page && n < 3; e = e.parentElement, n++) {
      const c = (e.getAttribute("class") || "").trim().split(/\s+/).filter((x) => x && !x.startsWith("qs-"))[0];
      parts.unshift(e === section ? "section" : e.localName + (c ? `.${c}` : e.id ? `#${clean(e.id)}` : ""));
      if (e === section) break;
    }
    const t = (el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 18);
    return parts.join(" > ") + (t ? `「${t}」` : "");
  }
  const seen = new Map();
  const visible = (el) => { let v = seen.get(el); if (v === undefined) seen.set(el, (v = el.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true }))); return v; };
  const DEFS = "defs,clipPath,mask,marker,pattern,symbol,title,desc,metadata,linearGradient,radialGradient,filter";
  const alpha = (c) => { const m = /^rgba?\(([^)]+)\)$/.exec(c); if (!m) return c === "transparent" ? 0 : 1; const p = m[1].split(/[\s,/]+/).filter(Boolean); return p.length > 3 ? parseFloat(p[3]) : 1; };

  // 要素の変形（祖先を含む）。縮尺と、斜めかどうか
  const mats = new Map();
  function mat(el) {
    if (!el || el === page.parentElement) return { s: 1, skew: false };
    let m = mats.get(el);
    if (m) return m;
    const up = isSvg(el) && el.ownerSVGElement ? mat(el.ownerSVGElement) : mat(el.parentElement);
    if (isSvg(el) && el.getScreenCTM) {
      const c = el.getScreenCTM();
      m = c ? { s: Math.sqrt(Math.abs(c.a * c.d - c.b * c.c)), skew: up.skew || Math.abs(c.b) > 0.02 * Math.abs(c.a) + 0.001 || Math.abs(c.c) > 0.02 * Math.abs(c.d) + 0.001 } : up;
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

  // --- 文字 ---
  const cv = document.createElement("canvas").getContext("2d");
  const inkCache = new Map();
  function ink(font, ch) {
    const k = font + "\u0000" + ch;
    let m = inkCache.get(k);
    if (!m) { cv.font = font; const t = cv.measureText(ch); inkCache.set(k, (m = { fa: t.fontBoundingBoxAscent, fd: t.fontBoundingBoxDescent, a: t.actualBoundingBoxAscent, d: t.actualBoundingBoxDescent, l: t.actualBoundingBoxLeft, r: t.actualBoundingBoxRight, w: t.width })); }
    return m;
  }
  const blockOf = (el) => { if (isSvg(el)) return el.closest("text") || el; let e = el; while (e !== section && /^(inline|contents|ruby)/.test(st(e).display) && !/^inline-(block|flex|grid)$/.test(st(e).display)) e = e.parentElement; return e; };
  const runs = [];
  // 絵文字（異体字セレクタ・つなぎの字も含む）は字の色で塗られないので、画素の検査（コントラスト）からは外す
  const EMOJI = /(?:\p{Emoji_Presentation}|\p{Extended_Pictographic}\uFE0F)[\uFE0F\u200D\p{Extended_Pictographic}\p{Emoji_Modifier}]*/gu;
  const range = document.createRange();
  const walker = document.createTreeWalker(page, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const el = n.parentElement;
    if (!n.data.trim() || !el || /^(script|style|template)$/.test(el.localName) || (el instanceof SVGElement && el.closest(DEFS))) continue;
    if (!visible(el)) continue;
    const s = st(el), m = mat(el), fs = parseFloat(s.fontSize) * m.s, chars = [];
    const font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    const vertical = s.writingMode.startsWith("vertical");
    const upper = s.textTransform === "uppercase";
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
      chars.push([...box, ch, r.left, r.top, r.width, r.height, emo.some(([a, b]) => at >= a && at < b)]);
    }
    if (!chars.length) continue;
    const x0 = Math.min(...chars.map((c) => c[0])), y0 = Math.min(...chars.map((c) => c[1])), x1 = Math.max(...chars.map((c) => c[0] + c[2])), y1 = Math.max(...chars.map((c) => c[1] + c[3]));
    const chromeEl = el.closest(".qs-chrome");
    const svgText = isSvg(el);
    const fill = svgText ? s.fill : (s.webkitTextFillColor || s.color);
    let pure = alpha(fill) === 1 && /^rgb/.test(fill);
    for (let e = el; pure && e && e !== page; e = e.parentElement) { const q = st(e); if (q.opacity !== "1" || q.mixBlendMode !== "normal" || q.filter !== "none" || q.maskImage !== "none" && q.maskImage) pure = false; }
    if (svgText && s.fillOpacity !== "1") pure = false;
    runs.push({ el, block: blockOf(el), chars, box: [x0, y0, x1 - x0, y1 - y0], fs, bold: parseInt(s.fontWeight, 10) >= 600, svg: svgText, pure, fill, skew: m.skew,
      note: !!el.closest("small,figcaption,sup,sub,rt,[data-note]"), chrome: chromeEl ? (el.closest(".qs-mark") ? "mark" : "foot") : null, text: n.data.replace(/\s+/g, " ").trim(), dim: !last && !!el.closest(".qs-dim"),
      clipText: false, family: s.fontFamily, weight: s.fontWeight });
  }
  for (const r of runs) for (let e = r.el; e && e !== page; e = e.parentElement) if (st(e).webkitBackgroundClip === "text" || st(e).backgroundClip === "text") { r.clipText = true; r.pure = false; }
  const own = runs.filter((r) => !r.chrome);
  const mark = runs.filter((r) => r.chrome !== "mark");

  // 舞台の外・安全な余白の外・箱からのあふれ・切れた文字
  const group = (list) => { const by = new Map(); for (const x of list) { const k = x.run.block; const o = by.get(k); if (!o || x.px > o.px) by.set(k, x); } return [...by.values()]; };
  const outs = [], safes = [], cuts = [], spills = [];
  for (const run of own) {
    let o = 0, sf = 0;
    for (const [x, y, w, h] of run.chars) {
      o = Math.max(o, -x, -y, x + w - 1920, y + h - 1080);
      sf = Math.max(sf, L.safe - x, L.safe - y, x + w - (1920 - L.safe), y + h - (1080 - L.safe));
    }
    if (o > 1) outs.push({ run, px: o }); else if (sf > 1 && !run.el.closest("[data-bleed-ok]")) safes.push({ run, px: sf });
    let freed = false, spilled = false;
    for (let e = run.el; e && e !== section; e = e.parentElement) {
      const s = st(e), inline = s.display === "inline" || s.display === "contents";
      if (isSvg(e)) continue;
      if (!inline) {
        const clip = /(hidden|clip|scroll|auto)/.test(s.overflowX + s.overflowY);
        const paint = !(e instanceof SVGSVGElement) && (alpha(s.backgroundColor) > 0.02 || s.backgroundImage !== "none" || ["Top", "Right", "Bottom", "Left"].filter((k) => parseFloat(s[`border${k}Width`]) > 0 && s[`border${k}Style`] !== "none" && alpha(s[`border${k}Color`]) > 0.02).length === 4);
        if ((clip || (paint && !freed && !spilled)) && !mat(e).skew) {
          const r = e.getBoundingClientRect();
          let px = 0;
          for (const c of run.chars) px = Math.max(px, r.left - c[0], r.top - c[1], c[0] + c[2] - r.right, c[1] + c[3] - r.bottom);
          if (px > 2) { if (clip) cuts.push({ run, px, box: e }); else spills.push({ run, px, box: e }); }
          if (paint) spilled = true;
        }
        if (/^(absolute|fixed)$/.test(s.position)) freed = true;
      }
    }
  }
  for (const x of group(outs)) add("error", "stage-overflow", x.run.el, `文字が舞台の外へ ${Math.ceil(x.px)}px 出ている`, `内側へ ${Math.ceil(x.px + L.safe)}px 戻す。入らなければ文を短くするか、幅を広げる`, x.run.box, { over: Math.ceil(x.px) });
  for (const x of group(safes)) add("error", "safe-margin", x.run.el, `文字が安全な余白（端から ${L.safe}px）へ ${Math.ceil(x.px)}px はみ出している`, `内側へ ${Math.ceil(x.px)}px 戻す（わざと端に置くなら data-bleed-ok）`, x.run.box, { over: Math.ceil(x.px), safe: L.safe });
  for (const x of group(cuts)) add("error", "text-clipped", x.run.el, `文字が ${label(x.box).replace(/「.*$/, "")} の外へ ${Math.ceil(x.px)}px あふれて切れている`, `箱を ${Math.ceil(x.px)}px 広げるか、文を短くする`, x.run.box, { over: Math.ceil(x.px) });
  for (const x of group(spills)) add("error", "box-overflow", x.run.el, `文字が ${label(x.box).replace(/「.*$/, "")} の箱から ${Math.ceil(x.px)}px はみ出している`, `箱を ${Math.ceil(x.px)}px 広げるか、文を短くする（字は小さくしない）`, x.run.box, { over: Math.ceil(x.px) });

  // 小さすぎる字
  const small = new Map();
  for (const r of own) { const min = r.note ? L.min_note : L.min_text; if (r.fs < min - 0.05) { const o = small.get(r.block); if (!o || r.fs < o.r.fs) small.set(r.block, { r, min }); } }
  for (const { r, min } of small.values()) add("error", "small-text", r.el, `字が ${r.fs.toFixed(1)}px（${r.note ? "注記" : "本文・図のラベル"}の下限は ${min}px）`, r.note ? `${min}px 以上にする` : `${min}px 以上にする。注記・出典なら <small> か data-note を付ける（下限 ${L.min_note}px）`, r.box, { size: +r.fs.toFixed(1), min });

  // --- 文字どうしの重なり ---
  const hit = (a, b) => Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]) > 0 && Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]) > 0;
  const okOverlap = (r) => !!r.el.closest("[data-overlap-ok]");
  const pairs = new Map();
  for (let i = 0; i < mark.length; i++) for (let j = i + 1; j < mark.length; j++) {
    const a = mark[i], b = mark[j];
    if (a.block === b.block || (a.chrome && b.chrome) || !hit(a.box, b.box) || okOverlap(a) || okOverlap(b)) continue;
    let dx = 0, dy = 0, n = 0;
    for (const p of a.chars) { if (!hit(p, b.box)) continue; for (const q of b.chars) { const w = Math.min(p[0] + p[2], q[0] + q[2]) - Math.max(p[0], q[0]), h = Math.min(p[1] + p[3], q[1] + q[3]) - Math.max(p[1], q[1]); if (w > 2 && h > 2) { n++; dx = Math.max(dx, w); dy = Math.max(dy, h); } } }
    if (!n) continue;
    let x = 0; { const l = Math.max(a.box[0], b.box[0]), r = Math.min(a.box[0] + a.box[2], b.box[0] + b.box[2]); x = r - l; }
    const y = Math.min(a.box[1] + a.box[3], b.box[1] + b.box[3]) - Math.max(a.box[1], b.box[1]);
    const k = [a, b].map((r) => runs.indexOf(blockFirst(r))).join(":");
    const o = pairs.get(k);
    if (!o || n > o.n) pairs.set(k, { a, b, n, x, y });
  }
  function blockFirst(r) { return runs.find((q) => q.block === r.block); }
  // 図の中で、同じ大きさの別々の字が横にくっついている（重なってはいないが、1 つの語に読める）
  for (let i = 0; i < mark.length; i++) for (let j = i + 1; j < mark.length; j++) {
    const [a, b] = mark[i].box[0] <= mark[j].box[0] ? [mark[i], mark[j]] : [mark[j], mark[i]], gap = b.box[0] - a.box[0] - a.box[2];
    if (!a.svg || !b.svg || a.block === b.block || a.fs / b.fs > 1.05 || b.fs / a.fs > 1.05 || gap > a.fs * 0.2 || okOverlap(a) || okOverlap(b)) continue;
    if (Math.min(a.box[1] + a.box[3], b.box[1] + b.box[3]) - Math.max(a.box[1], b.box[1]) < Math.min(a.box[3], b.box[3]) * 0.6 || pairs.has([a, b].map((r) => runs.indexOf(blockFirst(r))).join(":")) || pairs.has([b, a].map((r) => runs.indexOf(blockFirst(r))).join(":"))) continue;
    add("warn", "text-overlap", [a.el, b.el], `「${b.text.slice(0, 18)}」と横にくっついていて、続けて読める（間は ${Math.max(0, Math.round(gap))}px）`, `横に ${Math.ceil(a.fs * 0.5 - gap)}px 離すか、どちらかを短くする`, a.box, { gap: Math.round(gap) });
  }
  for (const { a, b, x, y } of pairs.values()) {
    const foot = a.chrome || b.chrome, me = a.chrome ? b : a, other = a.chrome ? a : b;
    add("error", "text-overlap", [me.el, other.el], `${foot ? "フッタ・ページ番号" : `「${other.text.slice(0, 18)}」`}と横 ${Math.ceil(x)}px・縦 ${Math.ceil(y)}px 重なっている`,
      foot ? `上へ ${Math.ceil(y) + 8}px 上げる（下の帯はエンジンのフッタが使う。全面の絵なら section に data-chrome="none"）` : `縦に ${Math.ceil(y) + 8}px か、横に ${Math.ceil(x) + 8}px 離す（わざと重ねるなら data-overlap-ok）`, me.box, { x: Math.ceil(x), y: Math.ceil(y) });
  }

  // --- 文字と図の重なりの候補 ---
  const shapes = [], boxes = [];
  for (const el of section.querySelectorAll("*")) {
    if (el instanceof SVGGeometryElement) {
      if (el.closest(DEFS) || !visible(el)) continue;
      const s = st(el), r = el.getBoundingClientRect();
      const sw = parseFloat(s.strokeWidth) || 0;
      const stroke = s.stroke !== "none" && alpha(s.stroke) * parseFloat(s.strokeOpacity) > 0.05 && sw > 0;
      const fill = s.fill !== "none" && alpha(s.fill) * parseFloat(s.fillOpacity) > 0.05 && el.localName !== "line";
      const m = el.getScreenCTM();
      if ((!stroke && !fill) || !m || !(m.a * m.d - m.b * m.c)) continue;
      const k = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)), pad = stroke ? (sw * k) / 2 + 2 : 1;
      shapes.push({ el, stroke, fill, sw, k, inv: m.inverse(), box: [r.left - pad, r.top - pad, r.width + 2 * pad, r.height + 2 * pad] });
    } else if (!isSvg(el) || el.localName === "image") {
      if (/^(style|br)$/.test(el.localName) || el.matches("img[data-gen-role=object]") || !visible(el) || mat(el).skew || (el instanceof SVGElement && el.closest(DEFS))) continue;
      const s = st(el);
      if (s.clipPath !== "none" || s.display === "contents" || (s.maskImage && s.maskImage !== "none")) continue;
      const img = /^(img|image|video|canvas)$/.test(el.localName);
      const bg = img || alpha(s.backgroundColor) > 0.05 || s.backgroundImage !== "none";
      const side = {};
      for (const k of ["Top", "Right", "Bottom", "Left"]) { const w = parseFloat(s[`border${k}Width`]); if (w > 0 && s[`border${k}Style`] !== "none" && alpha(s[`border${k}Color`]) > 0.05) side[k] = w; }
      if (!bg && !Object.keys(side).length) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      boxes.push({ el, img, bg, side, inline: s.display === "inline", r: [r.left, r.top, r.width, r.height] });
    }
  }
  const crossings = [];
  const p = new DOMPoint();
  for (const run of mark) {
    if (okOverlap(run)) continue;
    const cand = shapes.filter((q) => hit(q.box, run.box));
    for (const q of cand) {
      if (q.el.closest("[data-overlap-ok]")) continue;
      const old = q.el.style.strokeWidth;
      if (q.stroke) q.el.style.strokeWidth = `${q.sw + 3 / q.k}px`;      // 3px おきの標本で細い線を取りこぼさない幅
      let worst = null;
      for (const c of run.chars) {
        if (!hit(q.box, c)) continue;
        const x0 = c[0] + 1.5, y0 = c[1] + 1.5, x1 = c[0] + c[2] - 1.5, y1 = c[1] + c[3] - 1.5;
        if (x1 <= x0 || y1 <= y0) continue;
        const sx = Math.max(3, (x1 - x0) / 24), sy = Math.max(3, (y1 - y0) / 24);
        let line = 0, inn = 0, n = 0;
        for (let y = y0; y <= y1; y += sy) for (let x = x0; x <= x1; x += sx) {
          p.x = x; p.y = y;
          const o = p.matrixTransform(q.inv); n++;
          if (q.stroke && q.el.isPointInStroke(o)) line++;
          if (q.fill && q.el.isPointInFill(o)) inn++;
        }
        const edge = q.fill && inn > n * 0.08 && inn < n * 0.92, on = q.stroke && line > 0 && line < n * 0.92;
        const score = Math.max(edge ? Math.min(inn, n - inn) / n : 0, on ? line / n : 0);
        if (score > 0 && (!worst || score > worst.score)) worst = { score, c, kind: on ? "線" : "塗りの縁" };
      }
      q.el.style.strokeWidth = old;
      if (worst) crossings.push({ run: runs.indexOf(run), char: worst.c.slice(0, 4), kind: worst.kind, what: label(q.el), ref: ref(q.el), box: run.box });
    }
    for (const b of boxes) {
      if (b.el.contains(run.el) || run.el.contains(b.el) || b.el.closest("[data-overlap-ok]") || (b.inline && blockOf(b.el) === run.block)) continue;
      const [x, y, w, h] = b.r;
      if (!hit([x - 2, y - 2, w + 4, h + 4], run.box)) continue;
      let worst = null;
      for (const c of run.chars) {
        const l = c[0], t = c[1], r = c[0] + c[2], bt = c[1] + c[3];
        const cross = (v, a, z) => Math.min(v - a, z - v);
        const spanY = Math.min(bt, y + h) - Math.max(t, y) > 2, spanX = Math.min(r, x + w) - Math.max(l, x) > 2;
        const d = Math.max((b.bg || b.side.Left) && spanY ? cross(x, l, r) : 0, (b.bg || b.side.Right) && spanY ? cross(x + w, l, r) : 0, (b.bg || b.side.Top) && spanX ? cross(y, t, bt) : 0, (b.bg || b.side.Bottom) && spanX ? cross(y + h, t, bt) : 0);
        if (d > 2.5 && (!worst || d > worst.d)) worst = { d, c };
      }
      if (worst) crossings.push({ run: runs.indexOf(run), char: worst.c.slice(0, 4), kind: b.img ? "絵の縁" : b.bg ? "箱の縁" : "罫", what: label(b.el), ref: ref(b.el), box: run.box });
    }
  }

  // --- 画像 ---
  const images = [];
  for (const el of section.querySelectorAll("img")) {
    const r = el.getBoundingClientRect(), empty = el.hasAttribute("data-qs-empty");
    images.push({ slot: el.getAttribute("data-slot"), empty, rect: [r.left, r.top, r.width, r.height] });
    if (!empty && !el.hasAttribute("data-qs-lost") && (!el.complete || !el.naturalWidth)) add("error", "missing-asset", el, "画像を読み込めない（壊れているか、画像ではない）", "ファイルを開いて確かめ、差し替える", [r.left, r.top, r.width, r.height]);
    if (!empty && el.naturalWidth && r.width > 200 && r.width > el.naturalWidth * 1.6 && !/svg/.test(el.src.slice(0, 20))) add("info", "image-size", el, `画像が粗い（${el.naturalWidth}px を ${Math.round(r.width)}px で表示）`, "大きい原本に替える", [r.left, r.top, r.width, r.height]);
  }

  // --- 文字と絵の部品（data-gen-role=object）の重なり: 透けている所の上なら数えない。間に不透明な地があれば数えない ---
  const touch = document.createElement("style");                // pointer-events:none の物も、前後の順に数える
  touch.textContent = ".qs-page [data-qs-section], .qs-page [data-qs-section] *{pointer-events:auto !important}";
  document.head.append(touch);
  for (const el of section.querySelectorAll("img[data-gen-role=object]")) {
    if (!visible(el) || el.closest("[data-overlap-ok]") || el.hasAttribute("data-qs-lost")) continue;
    const r = el.getBoundingClientRect(), empty = el.hasAttribute("data-qs-empty"), name = el.getAttribute("data-slot") || el.getAttribute("alt") || "部品";
    const out = { 左: -r.left, 上: -r.top, 右: r.right - 1920, 下: r.bottom - 1080 }, far = Object.keys(out).filter((k) => out[k] > 8);
    if (far.length) add("warn", "part-cropped", el, `絵の部品「${name}」が舞台の外へ ${far.map((k) => `${k} ${Math.round(out[k])}px`).join("・")} 出て切れている`,
      "絵の縦横比は描いてから決まる。下をそろえるなら top でなく bottom で置くか、width を縮める（わざと切るなら data-overlap-ok）", [r.left, r.top, r.width, r.height]);
    let px = null;
    if (r.width < 1 || r.height < 1) continue;
    if (!empty && el.naturalWidth) {
      const cv = document.createElement("canvas"); cv.width = 200; cv.height = Math.max(1, Math.round((200 * r.height) / r.width));
      const c = cv.getContext("2d", { willReadFrequently: true }), k = Math.min(cv.width / el.naturalWidth, cv.height / el.naturalHeight), f = st(el).objectFit;
      const w = f === "fill" ? cv.width : f === "cover" ? el.naturalWidth * Math.max(cv.width / el.naturalWidth, cv.height / el.naturalHeight) : el.naturalWidth * k;
      const h = f === "fill" ? cv.height : (w * el.naturalHeight) / el.naturalWidth;
      const at = st(el).objectPosition.match(/calc\([^)]*\)|\S+/g).map((v) => [...v.matchAll(/([+-]?)\s*([\d.]+)(%|px)/g)]);      // 例: 50% 10px・calc(100% - 20px) 0%
      const [ox, oy] = at.map((terms, i) => terms.reduce((sum, [, sign, n, unit]) => sum + (sign === "-" ? -n : +n) * (unit === "%" ? (i ? cv.height - h : cv.width - w) / 100 : cv.width / r.width), 0));
      c.drawImage(el, ox, oy, w, h);
      px = c.getImageData(0, 0, cv.width, cv.height);
    }
    const flip = /^matrix\(-/.test(st(el).transform);
    const wide = fitWindow();
    for (const run of mark) {
      if (okOverlap(run) || !hit([r.left, r.top, r.width, r.height], run.box)) continue;
      let n = 0, on = 0;
      for (const c of run.chars) for (const [fx, fy] of [[0.5, 0.5], [0.15, 0.15], [0.85, 0.15], [0.15, 0.85], [0.85, 0.85]]) {
        const x = c[0] + c[2] * fx, y = c[1] + c[3] * fy; n++;
        if (x < r.left || x >= r.right || y < r.top || y >= r.bottom) continue;
        if (px) { let u = (x - r.left) / r.width; if (flip) u = 1 - u; const i = (Math.floor(((y - r.top) / r.height) * px.height) * px.width + Math.min(px.width - 1, Math.floor(u * px.width))) * 4; if (px.data[i + 3] < 128) continue; }
        const stack = document.elementsFromPoint(x * wide.k, y * wide.k), at = stack.indexOf(el), me = stack.indexOf(run.el);
        if (at >= 0 && me > at) continue;          // 部品のほうが手前（隠れた文字は hidden-text で見る）
        const plate = stack.slice(0, at < 0 ? 0 : at).some((e) => e instanceof HTMLElement && section.contains(e) && alpha(st(e).backgroundColor) > 0.85);
        if (!plate) on++;
      }
      if (on < 2 || on / n < 0.04) continue;
      add(empty ? "warn" : "error", "part-overlap", [run.el, el], `絵の部品「${name}」${empty ? "の枠" : ""}の上に、文字の ${Math.round((on / n) * 100)}% が載っている`,
        `部品を動かすか縮める（位置は CSS の left・top・width だけで変わる。絵は描き直さない）か、文字を空いた側へ動かす。わざと重ねるなら data-overlap-ok`, run.box, { share: +(on / n).toFixed(2) });
    }
    wide.back();
  }

  touch.remove();

  if (last) for (const q of window.QSMotion?.problems(page) || []) add(q.level, "motion", q.el, q.detail.replace(`#${section.id.slice(2)}--`, "#"), q.fix, null);

  // --- 並びの警告（禁止ではない。書き手が直すかを決める） ---
  const painted = (e) => { const s = st(e); const sides = ["Top", "Right", "Bottom", "Left"].filter((k) => parseFloat(s[`border${k}Width`]) > 0 && s[`border${k}Style`] !== "none" && alpha(s[`border${k}Color`]) > 0.05); return alpha(s.backgroundColor) > 0.05 || sides.length === 4 || s.boxShadow !== "none" || (s.backgroundImage !== "none" && s.backgroundImage); };
  const htmlEls = [...section.querySelectorAll("*")].filter((e) => !isSvg(e) && !(e instanceof SVGSVGElement) && visible(e));
  const words = (e) => (e.textContent || "").replace(/\s+/g, "").length;
  const cards = new Set();
  for (const parent of [section, ...htmlEls]) {
    if (/^(table|tbody|thead|tr)$/.test(parent.localName)) continue;
    const kids = [...parent.children].filter((e) => htmlEls.includes(e) && !/^(td|th|tr)$/.test(e.localName));
    if (kids.length < 3) continue;
    const box = kids.filter((e) => painted(e) && words(e) >= 4).map((e) => ({ e, r: e.getBoundingClientRect() }));
    const row = box.filter((b) => Math.abs(b.r.top - box[0].r.top) < 6 && Math.abs(b.r.width - box[0].r.width) < box[0].r.width * 0.05 && Math.abs(b.r.height - box[0].r.height) < box[0].r.height * 0.05);
    if (row.length >= 3) { row.forEach((b) => cards.add(b.e)); add("warn", "same-boxes", parent, `同じ形の箱が ${row.length} つ横に並んでいる`, "主役を 1 つ決めて大きさに差を付けるか、箱を外して罫と余白で区切る。中身の関係（量・順・対比）を図で見せられないかも考える", rectOf(parent)); }
    const icon = kids.filter((e) => { const p1 = e.querySelector("svg,img"); if (!p1) return false; const r = p1.getBoundingClientRect(); return r.width > 0 && r.width <= 140 && r.height <= 140 && words(e) >= 6 && words(e) <= 90 && e.children.length >= 2; });
    if (icon.length >= 3) add("warn", "icon-cards", parent, `アイコン＋見出し＋短文のくり返しが ${icon.length} つある`, "アイコンを外し、中身に合わせた図解か、罫だけの表にする", rectOf(parent));
  }
  function rectOf(e) { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }
  const pbox = htmlEls.filter((e) => painted(e) && words(e) >= 4 && !/^(td|th|tr|table|mark|span|b|em|strong|a|code)$/.test(e.localName));
  const nested = pbox.filter((e) => { const r = e.getBoundingClientRect(); const o = pbox.find((x) => x !== e && x.contains(e)); if (!o) return false; const q = o.getBoundingClientRect(); return q.width * q.height < 1920 * 1080 * 0.85 && r.width * r.height > q.width * q.height * 0.12; });
  if (nested.length) add("warn", "nested-boxes", nested[0], `箱の中に箱がある（${nested.length} か所）`, "内側の箱を外し、余白か罫で分ける", rectOf(nested[0]));
  const lined = htmlEls.filter((e) => { const s = st(e), w = ["Top", "Right", "Bottom", "Left"].map((k) => (s[`border${k}Style`] === "none" ? 0 : parseFloat(s[`border${k}Width`]))); const big = w.filter((v) => v >= 3); return big.length === 1 && Math.max(w[1], w[3]) >= 3 && w.every((v) => v === big[0] || v <= 1) && parseFloat(s.borderTopLeftRadius) + parseFloat(s.borderBottomRightRadius) + parseFloat(s.borderTopRightRadius) > 0 && words(e) >= 4; });
  if (lined.length) add("warn", "side-line-box", lined[0], `片側だけに色の線を引いた角丸の箱がある（${lined.length} か所）`, "線か箱のどちらかだけにする。強調は字の大きさと余白で付ける", rectOf(lined[0]));
  const nums = own.filter((r) => /^0[1-9]$/.test(r.text) && !r.el.closest("ol,[data-ordered]")).map((r) => r.text);
  if (["01", "02", "03"].every((k) => nums.includes(k))) add("warn", "numbering", own.find((r) => r.text === "01").el, "01・02・03 の番号が付いている", "順番に意味があるなら <ol> か data-ordered を付ける。無ければ番号を外す", null);
  const emoji = own.filter((r) => r.chars.some((c) => c[9]));
  if (emoji.length) add("warn", "emoji", emoji[0].el, "絵文字を使っている", "外すか、SVG の線画にする", emoji[0].box);
  const total = own.reduce((n, r) => n + r.text.replace(/\s/g, "").length, 0);
  if (total > L.max_chars) add("warn", "too-much-text", section, `文字が ${total} 字ある（目安は ${L.max_chars} 字まで）`, "言い切れる所を削るか、ページを分ける", null, { chars: total, max: L.max_chars });

  // 組み方の似かた（隣のページと比べる材料）: 12×8 のマスに、文字と図がどれだけ載っているか
  const cells = new Array(96).fill(0);
  const put = ([x, y, w, h], v) => { for (let r = Math.max(0, Math.floor(y / 135)); r < 8 && r * 135 < y + h; r++) for (let c = Math.max(0, Math.floor(x / 160)); c < 12 && c * 160 < x + w; c++) cells[r * 12 + c] |= v; };
  own.forEach((r) => put(r.box, r.fs >= 48 ? 2 : 1));
  shapes.forEach((q) => { if (q.box[2] * q.box[3] < 1920 * 1080 * 0.8) put(q.box, 4); });
  images.forEach((q) => put(q.rect, 8));
  htmlEls.filter(painted).map(rectOf).forEach((b) => { if (b[2] >= 60 && b[3] >= 60 && b[2] * b[3] < 1920 * 1080 * 0.8) put(b, 4); });
  const heads = [...section.querySelectorAll("h1,h2")].filter(visible).map((e) => e.textContent.replace(/\s+/g, "").trim()).filter(Boolean);

  // 画面の文字（検品用の写し）。段落やラベルごとに、出てくる順
  function blockTexts() {
    const by = new Map(own.map((r) => [r.block, ""])), w = document.createTreeWalker(section, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = w.nextNode(); n; n = w.nextNode()) { if (n.nodeType === 1) { if (n.localName === "br") { const b = blockOf(n.parentElement); if (by.has(b)) by.set(b, by.get(b) + " "); } continue; } const el = n.parentElement; if (/^(style|script|template)$/.test(el.localName)) continue; const b = blockOf(el); if (by.has(b) && visible(el)) by.set(b, by.get(b) + n.data); }      // 飾りをまたぐ空白も残す
    return [...by.values()].map((t) => t.replace(/\s+/g, " ").trim()).filter(Boolean);
  }

  // 実際に使った字体（代わりの字体になったかは CDP で見る）
  runs.forEach((r, i) => r.el.setAttribute("data-qs-run", String(i)));
  return {
    findings, crossings, images, cells, heads, chars: total, role: section.getAttribute("data-role") || "", titleOk: section.hasAttribute("data-title-ok"), drawn: section.hasAttribute("data-drawn"),
    said: blockTexts(),
    steps: window.QSMotion ? QSMotion.stops(page).slice(1) : [],
    runs: runs.map((r) => ({ label: label(r.el), ref: ref(r.el), text: r.text.slice(0, 40), chars: r.chars.filter((c) => !c[9]).map((c) => c.slice(0, 4).map((v) => +v.toFixed(1))), box: r.box, fs: r.fs, bold: r.bold, pure: r.pure, dim: r.dim, fill: r.fill, chrome: r.chrome, family: r.family, weight: r.weight, svg: r.svg })),
  };
}

/** 文字だけを消す（地の色を測るため）。影・下線・縁取りは残す。返り値は無い。戻すときは restoreText。 */
function hideText() {
  const page = document.querySelector(".qs-page.qs-on");
  for (const el of page.querySelectorAll("*")) {
    const s = getComputedStyle(el);
    if (s.backgroundClip === "text" || s.webkitBackgroundClip === "text") el.setAttribute("data-qs-cliptext", "");
    if (el.localName === "text" || el.localName === "tspan") { if (s.fill === "none" || /, 0\)$/.test(s.fill)) el.setAttribute("data-qs-outline", ""); }
  }
  const css = document.createElement("style");
  css.id = "qs-hide";
  css.textContent = "*,*::before,*::after{transition:none!important}*{-webkit-text-fill-color:transparent!important;-webkit-text-stroke-color:transparent!important}svg text,svg tspan,svg textPath{fill:transparent!important}[data-qs-cliptext]{background:none!important}[data-qs-outline]{stroke:transparent!important}";
  document.head.append(css);
}
function restoreText() {
  document.getElementById("qs-hide")?.remove();
}

// --- 画素で確かめる ------------------------------------------------------------------------------
async function pixels({ a, b, runs, crossings, empties, limits, never }) {
  const [A, B] = [await dataOf(a), await dataOf(b)].map((c) => c.getImageData(0, 0, 1920, 1080).data);
  const lin = new Float64Array(256).map((_, i) => { const v = i / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  const lum = (r, g, bl) => 0.2126 * lin[r] + 0.7152 * lin[g] + 0.0722 * lin[bl];
  const ratio = (x, y) => (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  const hex = (r, g, bl) => "#" + [r, g, bl].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
  const clip = ([x, y, w, h]) => [Math.max(0, Math.floor(x)), Math.max(0, Math.floor(y)), Math.min(1920, Math.ceil(x + w)), Math.min(1080, Math.ceil(y + h))];
  const inside = (c, r) => c[0] < r[0] + r[2] && c[0] + c[2] > r[0] && c[1] < r[1] + r[3] && c[1] + c[3] > r[1];
  const out = { contrast: [], hidden: [], crossings: [], flood: 0 };
  if (never) {                                             // 主役の色で全面を覆わない決まり: その色の画素の割合
    const q = [1, 3, 5].map((k) => parseInt(never.slice(k, k + 2), 16));
    let n = 0;
    for (let i = 0; i < B.length; i += 64) if (Math.abs(B[i] - q[0]) < 4 && Math.abs(B[i + 1] - q[1]) < 4 && Math.abs(B[i + 2] - q[2]) < 4) n++;
    out.flood = n / (B.length / 64);
  }

  runs.forEach((run, ri) => {
    if (run.chrome === "mark" || run.dim) return;          // 途中の段で薄くした字は、読ませないために薄い
    const got = [];
    let lost = 0, seen = 0;
    const solid = run.pure ? run.fill.match(/[\d.]+/g).slice(0, 3).map((v) => Math.round(+v)) : null;
    for (const c of run.chars) {
      if (empties.some((r) => inside(c, r))) continue;        // まだ描いていない絵の上は測らない
      const thin = c[3] < run.fs * 0.25 ? run.fs * 0.35 : 0;      // 「—」のような薄い字は、測った高さが 1 本の線しか無く、少しのずれで外れる
      const [x0, y0, x1, y1] = clip([c[0], c[1] - thin, c[2], c[3] + thin * 2]);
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
      if (max < 5) { lost++; got.push({ k: 1, fg: null, bg: null }); continue; }
      const core = px.filter((q) => q[0] >= max * 0.7);
      let r = 0, g = 0, bl = 0;
      for (const [, i] of core) { r += A[i]; g += A[i + 1]; bl += A[i + 2]; }
      r = Math.round(r / core.length); g = Math.round(g / core.length); bl = Math.round(bl / core.length);
      // 細い字は芯まで色が乗らない。指定の色がそのまま描かれていると分かるときは、指定の色で比べる
      const near = solid && Math.max(Math.abs(solid[0] - r), Math.abs(solid[1] - g), Math.abs(solid[2] - bl)) < 90;
      const fg = near ? solid : [r, g, bl], lf = lum(...fg);
      const ks = core.map(([, i]) => [ratio(lf, lum(B[i], B[i + 1], B[i + 2])), i]).sort((x, y) => x[0] - y[0]);
      const w = ks[Math.floor(ks.length * 0.2)];
      got.push({ k: w[0], fg: hex(...fg), bg: hex(B[w[1]], B[w[1] + 1], B[w[1] + 2]) });
    }
    if (!seen) return;
    if (lost === seen || (lost >= 2 && lost > seen * 0.25)) { out.hidden.push({ run: ri, lost, seen }); return; }
    const need = run.fs >= limits.large || (run.bold && run.fs >= limits.large_bold) ? limits.contrast_large : limits.contrast;
    got.sort((x, y) => x.k - y.k);
    const w = got[Math.floor(got.length * 0.1)];
    if (w.k < need - 0.05) out.contrast.push({ run: ri, ratio: +w.k.toFixed(2), need, fg: w.fg, bg: w.bg });
  });

  // 図の線・縁が、本当に字の下に見えているか（地の板で隠れている線は数えない）
  for (const q of crossings) {
    const [x0, y0, x1, y1] = clip(q.char);
    const ls = [];
    for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const i = (y * 1920 + x) * 4; ls.push(lum(B[i], B[i + 1], B[i + 2])); }
    if (!ls.length) continue;
    ls.sort((x, y) => x - y);
    const k = ratio(ls[Math.floor(ls.length * 0.03)], ls[Math.floor(ls.length * 0.97)]);
    if (k >= limits.line_contrast) out.crossings.push({ ...q, ratio: +k.toFixed(2) });
  }
  return out;
}

/** 枠（フッタ・ページ番号・ロゴ）を置く所の地。rects の名前ごとに {dark, light, main, share}（輝度の下位・上位と、一番多い色）。 */
async function grounds({ png, rects }) {
  const c = await dataOf(png);
  const lin = (i) => { const v = i / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  const out = {};
  for (const [k, [x, y, w, h]] of Object.entries(rects)) {
    const x0 = Math.max(0, Math.floor(x)), y0 = Math.max(0, Math.floor(y)), w1 = Math.max(1, Math.min(1920 - x0, Math.ceil(w))), h1 = Math.max(1, Math.min(1080 - y0, Math.ceil(h)));
    const d = c.getImageData(x0, y0, w1, h1).data, ls = [], n = new Map();
    for (let i = 0; i < d.length; i += 4) { ls.push(0.2126 * lin(d[i]) + 0.7152 * lin(d[i + 1]) + 0.0722 * lin(d[i + 2])); const key = (d[i] << 16) | (d[i + 1] << 8) | d[i + 2]; n.set(key, (n.get(key) || 0) + 1); }
    ls.sort((p, q) => p - q);
    const top = [...n.entries()].sort((p, q) => q[1] - p[1])[0];
    out[k] = { dark: ls[Math.floor(ls.length * 0.03)], light: ls[Math.floor(ls.length * 0.97)], main: "#" + top[0].toString(16).padStart(6, "0"), share: top[1] / ls.length };
  }
  return out;
}

/** 測った値と画素の結果から、指摘の並びを作る。 */
function judge(m, px) {
  const out = [];
  const R = (r) => m.runs[r].box.map(Math.round);
  for (const h of px.hidden) if (!m.runs[h.run].chrome) out.push({ level: "error", rule: "hidden-text", target: m.runs[h.run].label, ref: m.runs[h.run].ref, detail: `文字が見えない（${h.seen} 字のうち ${h.lost} 字。ほかの物の下に隠れているか、地と同じ色）`, fix: "重なりの順（z-index）か、文字の色を直す", rect: R(h.run), px: { lost: h.lost, chars: h.seen } });
  for (const c of px.contrast) out.push({ level: "error", rule: "low-contrast", target: m.runs[c.run].label, ref: m.runs[c.run].ref, detail: `文字と地のコントラストが ${c.ratio}:1（${c.need}:1 以上が要る。文字 ${c.fg}・地 ${c.bg}）`, fix: "文字を --ink か、主役の色なら --key-text・差し色なら --accent-text にする。主役の色の面に載せるなら --on-key。絵の上なら、文字の下に地を敷くか絵の空いた所へ動かす", rect: R(c.run), px: { ratio: c.ratio, need: c.need } });
  if (px.flood > 0.6) out.push({ level: "warn", rule: "brand", target: "", detail: `主役の色で全面を覆わない決まりのブランドなのに、ページの ${Math.round(px.flood * 100)}% が主役の色`, fix: "地を --bg か --surface にし、主役の色は図や見出しの一部にだけ使う", rect: null, px: null });
  const by = new Map();
  for (const c of px.crossings) { const k = `${c.run}|${c.ref}`; if (!by.has(k)) by.set(k, c); }
  const perRun = new Map();
  for (const c of by.values()) perRun.set(c.run, [...(perRun.get(c.run) || []), c]);
  for (const [run, cs] of perRun) {
    const c = cs[0], q = c.char, foot = m.runs[run].chrome;
    out.push({ level: "error", rule: "figure-overlap", target: m.runs[run].label, ref: [m.runs[run].ref, ...cs.map((x) => x.ref).sort()].join("-"), detail: `図の${c.kind}（${c.what || "SVG"}）${cs.length > 1 ? `など ${cs.length} つ` : ""}が字にかかっている（x ${Math.round(q[0])}・y ${Math.round(q[1])} のあたり）`,
      fix: foot ? "図を上へ動かす（下の帯はエンジンのフッタが使う。全面の絵なら section に data-chrome=\"none\"）" : `文字を ${Math.ceil(q[3] / 2) + 8}px ほど離すか、図の内側へ完全に入れる（わざと重ねるなら data-overlap-ok）`, rect: q.map(Math.round), px: { x: Math.round(q[0]), y: Math.round(q[1]) } });
  }
  return [...out, ...m.findings];
}

/** 途中の段の指摘のうち、最後の段に無い誤りだけを、段の番号を付けて返す。early: [{stop, findings}] */
function stages(last, early) {
  const key = (f) => `${f.rule}|${f.target}|${f.ref || 0}|${f.detail.replace(/#[0-9a-f]{3,8}\b|[\d.]+/gi, "")}`, known = new Set(last.map(key)), out = [];
  for (const { stop, findings } of early) for (const f of findings) {
    if (f.level !== "error" || known.has(key(f))) continue;
    known.add(key(f));
    out.push({ ...f, stop, detail: `${stop ? `${stop} 段目` : "最初の画面"}で: ${f.detail}` });
  }
  return out;
}

// --- 資料全体 ---------------------------------------------------------------------------------
const FREE = new Set(["cover", "section", "quote", "closing", "agenda"]);
/** 見出しが主張の文になっているか（機械で分かる範囲。迷うものは主張とみなす）。 */
function claims(title) {
  const t = title.replace(/\s+/g, "").replace(/[。．.!！?？」』）)]+$/, "");
  if (!t) return true;
  if (/(について|とは|概要|背景|目次|まとめ|はじめに|課題|現状|目的|結果|結論|提案|効果|計画|スケジュール|体制|今後)$/.test(t) && !/[はがをもに]/.test(t.slice(0, -2))) return false;
  if (/[ぁ-ん]$/.test(t)) return true;             // 言い切り・動詞で終わる
  return /[はがをもへにで]/.test(t);               // 体言で終わっても、助詞があれば文とみなす
}
/** pages: [{title, role, title_ok, drawn, cells, findings}]。1 枚絵のページは、中の組み方が見えないので並びに数えない */
function whole(pages) {
  const warn = (p, rule, target, detail, fix) => p.findings.push({ level: "warn", rule, target, detail, fix, rect: null, px: null });
  const like = (a, b) => { let same = 0, n = 0; (a || []).forEach((v, i) => { const w = (b || [])[i]; if (v || w) { n++; if (v === w) same++; } }); return n ? same / n : 0; };
  pages.forEach((p, i) => {
    if (p.title && i > 0 && !FREE.has(p.role) && !p.title_ok && !claims(p.title)) warn(p, "title-not-claim", p.title, `見出し「${p.title}」が主張の文になっていない`, "「何がどうだ」と言い切る 1 文にする（章扉などなら section に data-role=\"section\"）");
    p.findings.forEach((f) => { delete f.ref; });
    if (i > 1 && ![p, pages[i - 1], pages[i - 2]].some((q) => q.drawn) && like(p.cells, pages[i - 1].cells) >= 0.8 && like(pages[i - 1].cells, pages[i - 2].cells) >= 0.8) warn(p, "same-layout", "", "同じ組み方のページが 3 枚続いている", "中身に合わせて、見せ方（図・数字・絵・文）を変える");
  });
  return pages;
}

// --- 開いた画面の上で ---------------------------------------------------------------------------
/** 今出ているページを画素にする。文書の <style> と一緒に SVG へ入れ、画像として描く（data: だけなので外へ出ない）。 */
function snap() {
  const live = document.querySelector(".qs-page.qs-on"), page = live.cloneNode(true), style = document.createElement("style"), stage = document.createElement("div");
  style.textContent = [...document.querySelectorAll("style")].map((s) => s.textContent).join("\n")
    + "\n#qs-stage{position:static!important;transform:none!important}*,*::before,*::after{animation-duration:0s!important;animation-delay:0s!important;animation-iteration-count:1!important;animation-fill-mode:both!important;transition:none!important}";
  freeze(live, page);
  stage.id = "qs-stage";
  stage.lang = document.documentElement.lang || "ja";            // 言葉の区切りの折り返しは、言語で変わる
  stage.append(style, page);
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><foreignObject width="1920" height="1080">${new XMLSerializer().serializeToString(stage)}</foreignObject></svg>`);
}
/** SVG の動き（SMIL）は、写しの中では始めの形に戻る。いまの値を写しに書き込んで、動きを外す。 */
function freeze(live, copy) {
  const from = [...live.querySelectorAll("*")], to = [...copy.querySelectorAll("*")], at = new Map(from.map((e, i) => [e, to[i]]));
  for (const a of from) {
    if (!/^(animate|animatetransform|animatemotion|set)$/i.test(a.localName)) continue;
    const el = a.targetElement, out = at.get(el), name = a.getAttribute("attributeName");
    at.get(a).remove();
    if (!out) continue;
    if (/^animate(transform|motion)$/i.test(a.localName)) {
      const up = el.parentNode.getScreenCTM?.(), own = el.getScreenCTM?.();
      if (up && own) { const m = up.inverse().multiply(own); out.setAttribute("transform", `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`); out.style.removeProperty("transform"); }
      continue;
    }
    const css = getComputedStyle(el).getPropertyValue(name), v = el[name]?.animVal;
    if (el.animatedPoints && name === "points") out.setAttribute(name, [...el.animatedPoints].map((p) => `${p.x},${p.y}`).join(" "));
    else if (v?.valueAsString !== undefined) { out.setAttribute(name, v.valueAsString); if (css) out.style.setProperty(name, css); }
    else if (v?.length && v[0]?.valueAsString !== undefined) out.setAttribute(name, [...v].map((x) => x.valueAsString).join(" "));
    else if (css) out.style.setProperty(name, css);
    else if (v !== undefined && typeof v !== "object") out.setAttribute(name, v);
  }
}
const frame = () => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
let busy = false;

/** 全ページを検査する。{errors, warnings, pages: [{no, id, title, findings}], notes: []}。画面は元に戻す。 */
async function run() {
  const stage = document.getElementById("qs-stage"), all = [...document.querySelectorAll(".qs-page")], root = document.documentElement;
  if (!stage || !all.length) throw new Error("検査できるページが無い（#qs-stage の中に .qs-page が要る）");
  let own = {};
  try { own = JSON.parse(stage.getAttribute("data-limits") || "{}"); } catch { /* 書き方が違えば既定のまま */ }
  const L = { ...LIMITS, ...own }, never = stage.getAttribute("data-never") || null;
  const on = all.map((p) => p.classList.contains("qs-on")), was = all.map((p) => window.QSMotion?.at(p) ?? null), notes = [];
  // 終わったら元に戻すもの: 印刷用の並び・スクロール・SVG の動きの時刻。測っているあいだは、ページ送りを受け付けない
  const print = root.classList.contains("qs-print"), scroll = [scrollX, scrollY], moves = [...document.querySelectorAll("svg")].filter((s) => !s.ownerSVGElement).map((s) => [s, s.getCurrentTime(), s.animationsPaused()]);
  const who = (a) => [a.effect?.target, a.effect?.pseudoElement || "", a.animationName || a.transitionProperty || ""], played = document.getAnimations().map((a) => [who(a), a.currentTime, a.playState]);
  let hash = false;
  const hold = (e) => { e.stopImmediatePropagation(); if (e.type === "hashchange") hash = true; else if (e.type === "click" || !(e.ctrlKey || e.metaKey || e.altKey)) e.preventDefault(); };
  const HELD = ["keydown", "click", "hashchange"];
  HELD.forEach((k) => addEventListener(k, hold, true));
  busy = true;
  root.classList.remove("qs-print");
  root.classList.add("qs-checking");
  document.dispatchEvent(new CustomEvent("qs:checking", { detail: true }));        // 自動再生は、測っているあいだ止まる
  const css = document.createElement("style");
  css.textContent = ".qs-checking #qs-stage{left:0!important;top:0!important;transform:none!important}.qs-checking .qs-check{display:none!important}";
  document.head.append(css);
  const pages = [];
  try {
    scrollTo(0, 0);
    await document.fonts.ready;
    await Promise.all([...document.images].map((i) => i.decode().catch(() => null)));
    for (const [i, p] of all.entries()) {
      all.forEach((q) => q.classList.toggle("qs-on", q === p));
      const row = { no: i + 1, id: p.getAttribute("data-id") || String(i + 1), title: p.getAttribute("aria-label") || "", findings: [] };
      pages.push(row);
      if (!p.querySelector(":scope > section")) { row.findings.push({ level: "error", rule: "page-root", target: "", detail: "ページのいちばん外に <section> が無い", fix: "中身を 1 つの <section> で包む", rect: null, px: null }); continue; }
      const look = async (stop, last) => {
        window.QSMotion?.apply(p, stop);
        for (const a of document.getAnimations()) { try { a.finish(); } catch { a.cancel(); } }
        for (const [s] of moves) if (p.contains(s)) { s.setCurrentTime(1e4); s.pauseAnimations(); }
        await frame();
        const m = measure(L, last);
        let px = { hidden: [], contrast: [], crossings: [], flood: 0 };
        try {
          const a = snap();
          hideText();
          let b;
          try { b = snap(); } finally { restoreText(); }
          px = await pixels({ a, b, runs: m.runs, crossings: m.crossings, empties: m.images.filter((x) => x.empty).map((x) => x.rect), limits: L, never });
        } catch (e) {
          const said = `${i + 1}枚目: この表示では画素を写せないので、コントラスト・見えない文字・図との重なりは見ていない（${String(e.message || e).slice(0, 80)}）`;
          if (!notes.includes(said)) notes.push(said);
        }
        return { m, found: judge(m, px) };
      };
      const early = [], stops = window.QSMotion?.stops(p) || [];
      for (let k = 0; k < stops.length - 1; k++) early.push({ stop: stops[k], findings: (await look(k, false)).found });
      const { m, found } = await look(null, true);
      Object.assign(row, { findings: [...found, ...stages(found, early)], cells: m.cells, role: m.role, title_ok: m.titleOk, drawn: m.drawn });
      p.querySelectorAll("[data-qs-run],[data-qs-cliptext],[data-qs-outline]").forEach((e) => ["data-qs-run", "data-qs-cliptext", "data-qs-outline"].forEach((k) => e.removeAttribute(k)));
    }
    whole(pages);
  } finally {
    all.forEach((p) => p.classList.remove("qs-on"));
    void stage.offsetWidth;                                         // いったん全部しまうと、CSS の動きは作り直される。時刻と止め方は下で戻す
    all.forEach((p, i) => p.classList.toggle("qs-on", on[i]));
    all.forEach((p, i) => { if (was[i] !== null) QSMotion.apply(p, was[i]); });
    for (const [s, t, paused] of moves) { s.setCurrentTime(t); if (!paused) s.unpauseAnimations(); }
    css.remove();
    root.classList.remove("qs-checking");
    root.classList.toggle("qs-print", print);
    for (const a of document.getAnimations()) {
      const was = played.find(([w]) => who(a).every((v, i) => v === w[i]));
      if (!was || was[1] === null) continue;
      a.currentTime = was[1];
      if (was[2] === "paused") a.pause();
    }
    scrollTo(...scroll);
    busy = false;
    HELD.forEach((k) => removeEventListener(k, hold, true));
    if (hash) dispatchEvent(new Event("hashchange"));
    document.dispatchEvent(new CustomEvent("qs:checking", { detail: false }));
  }
  const rank = { error: 0, warn: 1, info: 2 }, n = (lv) => pages.reduce((s, p) => s + p.findings.filter((f) => f.level === lv).length, 0);
  pages.forEach((p) => { delete p.cells; p.findings.sort((a, b) => rank[a.level] - rank[b.level]); });
  return { errors: n("error"), warnings: n("warn"), pages, notes };
}

/** 結果を文字にする（会話に貼って直しを頼めるように）。 */
function text(rep) {
  const name = { error: "誤り", warn: "警告", info: "情報" };
  return [`検査: 誤り ${rep.errors} 件・警告 ${rep.warnings} 件（${rep.pages.length} ページ）`,
    ...rep.pages.flatMap((p) => p.findings.map((f) => `${name[f.level]}: ${p.no}枚目(${p.id}): [${f.rule}]${f.target ? ` ${f.target}:` : ""} ${f.detail}${f.fix ? ` → ${f.fix}` : ""}`)), ...rep.notes].join("\n");
}

let panel = null, sheet = null, marks = null, watch = null;
function hide() {
  if (panel && document.documentElement.classList.contains("qs-print")) document.querySelectorAll(".qs-page").forEach((p) => window.QSMotion?.apply(p));      // 指摘を見るために替えた段を戻す
  panel?.remove(); sheet?.remove(); marks?.forEach((m) => m.remove()); watch?.disconnect();
  panel = sheet = marks = watch = null;
  document.documentElement.classList.remove("qs-check-on");
}
/** 検査して重ねる。bare なら、一覧の板を出さずに、ページの上の枠だけを置く（一覧を自分で出す画面のため。?check=marks）。 */
async function show(bare) {
  if (busy) return null;
  hide();
  const rep = await run(), stage = document.getElementById("qs-stage"), all = [...document.querySelectorAll(".qs-page")];
  const make = (tag, cls, said) => { const e = document.createElement(tag); if (cls) e.className = cls; if (said !== undefined) e.textContent = said; return e; };
  panel = make("aside", "qs-check");
  const css = sheet = make("style");
  css.textContent = `.qs-check-on:not(.qs-print) #qs-stage{left:calc((100vw - 380px)/2)!important;transform:translate(-50%,-50%) scale(calc(var(--qs-k,1)*var(--qs-check-k,1)))!important}
.qs-check-marks{position:absolute;inset:0;pointer-events:none;z-index:9}.qs-check-marks i{position:absolute;border:4px dashed #b26a00;border-radius:4px}.qs-check-marks i.error{border:5px solid #d0202e}
aside.qs-check{position:fixed;right:0;top:0;bottom:0;width:380px;box-sizing:border-box;overflow:auto;padding:16px;background:#fff;color:#1d2430;font:13px/1.6 system-ui,sans-serif;border-left:1px solid #c5cad3}
aside.qs-check *{box-sizing:border-box}aside.qs-check h2{font-size:15px;margin:0 0 8px}aside.qs-check h3{font-size:13px;margin:16px 0 4px;padding-top:8px;border-top:1px solid #dfe3ea}
aside.qs-check button{font:inherit;padding:4px 10px;margin:0 6px 6px 0;border:1px solid #aab1be;border-radius:4px;background:#fff;color:inherit;cursor:pointer}aside.qs-check button.row{display:block;width:100%;text-align:left;border:0;border-left:4px solid #b26a00;border-radius:0;margin:6px 0;padding:2px 8px}
aside.qs-check button.row.error{border-color:#d0202e}aside.qs-check button.row.info{border-color:#8a93a3}aside.qs-check small{display:block;color:#55606f}aside.qs-check textarea{width:100%;height:120px;font:12px/1.5 ui-monospace,monospace}
@media print{.qs-check,.qs-check-marks{display:none!important}}`;
  const copy = make("textarea");
  copy.readOnly = true; copy.value = text(rep);
  const again = make("button", "", "もう一度"), shut = make("button", "", "閉じる");
  again.addEventListener("click", () => show()); shut.addEventListener("click", hide);
  panel.append(css, make("h2", "", `誤り ${rep.errors} 件・警告 ${rep.warnings} 件`), again, shut);
  /** その指摘の見える止まる所。段の番号の無い指摘は、最後の段で測ったもの。 */
  const stopOf = (i, f) => { const s = window.QSMotion?.stops(all[i]) || [0]; return f.stop === undefined ? s.length - 1 : Math.max(0, s.indexOf(f.stop)); };
  rep.pages.forEach((p, i) => {
    if (!p.findings.length) return;
    panel.append(make("h3", "", `${p.no}枚目 ${p.title}`));
    for (const f of p.findings) {
      const b = make("button", `row ${f.level}`, `${f.target ? `${f.target}: ` : ""}${f.detail}`);
      if (f.fix) b.append(make("small", "", `→ ${f.fix}`));
      b.addEventListener("click", () => { const s = stopOf(i, f); if (document.documentElement.classList.contains("qs-print")) { window.QSMotion?.apply(all[i], s); marks[i].replaceChildren(...boxes(i)); all[i].scrollIntoView(); } else { location.hash = `#${i + 1}${s ? `.${s}` : ""}`; } });
      panel.append(b);
    }
  });
  rep.notes.forEach((n) => panel.append(make("small", "", n)));
  panel.append(make("h3", "", "文字で写す"), copy);
  for (const ev of ["click", "keydown"]) panel.addEventListener(ev, (e) => e.stopPropagation());      // ページ送りに使わせない
  if (bare === true) document.body.append(css);
  else document.body.append(panel);
  document.documentElement.classList.toggle("qs-check-on", bare !== true);
  document.documentElement.style.setProperty("--qs-check-k", String(Math.max(0.2, (innerWidth - 380) / innerWidth)));
  const boxes = (i) => (rep.pages[i]?.findings || []).filter((f) => f.rect && f.level !== "info" && stopOf(i, f) === (window.QSMotion?.at(all[i]) ?? 0)).map((f) => { const e = make("i", f.level), [x, y, w, h] = f.rect; e.style.cssText = `left:${x - 6}px;top:${y - 6}px;width:${w + 12}px;height:${h + 12}px`; return e; });
  if (document.documentElement.classList.contains("qs-print")) {      // 全ページが並ぶ表示では、ページごとに枠を置く
    marks = all.map((p, i) => { const m = make("div", "qs-check-marks"); m.append(...boxes(i)); p.append(m); return m; });
    return rep;
  }
  marks = [make("div", "qs-check-marks")];
  stage.append(marks[0]);
  const draw = () => marks?.[0].replaceChildren(...boxes(all.findIndex((p) => p.classList.contains("qs-on"))));
  watch = new MutationObserver(() => { if (!busy) draw(); });
  all.forEach((p) => watch.observe(p, { attributes: true, attributeFilter: ["class", "data-qs-stop"] }));
  draw();
  return rep;
}

window.QSCheck = { LIMITS, measure, hideText, restoreText, pixels, grounds, judge, stages, claims, whole, snap, run, text, show, hide };
if (typeof document !== "undefined" && document.getElementById("qs-stage")) {
  addEventListener("keydown", (e) => { if (e.shiftKey && e.key === "C" && !e.ctrlKey && !e.metaKey && !e.altKey) { if (panel) hide(); else show(); } });
  if (new URLSearchParams(location.search).has("check") || location.hash === "#check") addEventListener("load", () => show(new URLSearchParams(location.search).get("check") === "marks"));
}
})();

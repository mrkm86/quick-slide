// 1 ページを測る（ADR 0003）。ブラウザの中で動く関数。今出ているページ（.qs-page.qs-on）だけを見る。
// 座標はどれも舞台（1920×1080）の px。文字は 1 字ずつ、箱ではなく字面（インク）の枠で見る。
//
// 返すもの: {runs, crossings, findings, images, blocks}
//   runs      … 文字のかたまり（テキストノードごと）。chars は [x, y, w, h, 字] の列。画素の検査（pixels.mjs）が使う
//   crossings … 図の線や塗りの縁が字面にかかる候補。画素で確かめてから誤りにする
export function measureInPage(L) {
  const page = document.querySelector(".qs-page.qs-on");
  const section = page.querySelector(":scope > section");
  const findings = [];
  const add = (level, rule, el, detail, fix, rect, px) => findings.push({ level, rule, target: label(el), detail, fix, rect: rect ? rect.map((v) => Math.round(v)) : null, px: px || null });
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
      note: !!el.closest("small,figcaption,sup,sub,rt,[data-note]"), chrome: chromeEl ? (el.closest(".qs-mark") ? "mark" : "foot") : null, text: n.data.replace(/\s+/g, " ").trim(),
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
  for (const { a, b, x, y } of pairs.values()) {
    const foot = a.chrome || b.chrome, me = a.chrome ? b : a, other = a.chrome ? a : b;
    add("error", "text-overlap", me.el, `${foot ? "フッタ・ページ番号" : `「${other.text.slice(0, 18)}」`}と横 ${Math.ceil(x)}px・縦 ${Math.ceil(y)}px 重なっている`,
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
      if (worst) crossings.push({ run: runs.indexOf(run), char: worst.c.slice(0, 4), kind: worst.kind, what: label(q.el), box: run.box });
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
      if (worst) crossings.push({ run: runs.indexOf(run), char: worst.c.slice(0, 4), kind: b.img ? "絵の縁" : b.bg ? "箱の縁" : "罫", what: label(b.el), box: run.box });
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
    for (const run of mark) {
      if (okOverlap(run) || !hit([r.left, r.top, r.width, r.height], run.box)) continue;
      let n = 0, on = 0;
      for (const c of run.chars) for (const [fx, fy] of [[0.5, 0.5], [0.15, 0.15], [0.85, 0.15], [0.15, 0.85], [0.85, 0.85]]) {
        const x = c[0] + c[2] * fx, y = c[1] + c[3] * fy; n++;
        if (x < r.left || x >= r.right || y < r.top || y >= r.bottom) continue;
        if (px) { let u = (x - r.left) / r.width; if (flip) u = 1 - u; const i = (Math.floor(((y - r.top) / r.height) * px.height) * px.width + Math.min(px.width - 1, Math.floor(u * px.width))) * 4; if (px.data[i + 3] < 128) continue; }
        const stack = document.elementsFromPoint(x, y), at = stack.indexOf(el), me = stack.indexOf(run.el);
        if (at >= 0 && me > at) continue;          // 部品のほうが手前（隠れた文字は hidden-text で見る）
        const plate = stack.slice(0, at < 0 ? 0 : at).some((e) => e instanceof HTMLElement && section.contains(e) && alpha(st(e).backgroundColor) > 0.85);
        if (!plate) on++;
      }
      if (on < 2 || on / n < 0.04) continue;
      add(empty ? "warn" : "error", "part-overlap", run.el, `絵の部品「${name}」${empty ? "の枠" : ""}の上に、文字の ${Math.round((on / n) * 100)}% が載っている`,
        `部品を動かすか縮める（位置は CSS の left・top・width だけで変わる。絵は描き直さない）か、文字を空いた側へ動かす。わざと重ねるなら data-overlap-ok`, run.box, { share: +(on / n).toFixed(2) });
    }
  }

  touch.remove();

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

  // 実際に使った字体（代わりの字体になったかは CDP で見る）
  runs.forEach((r, i) => r.el.setAttribute("data-qs-run", String(i)));
  return {
    findings, crossings, images, cells, heads, chars: total, role: section.getAttribute("data-role") || "", titleOk: section.hasAttribute("data-title-ok"),
    steps: [...new Set([...section.querySelectorAll("[data-step]")].map((e) => parseInt(e.getAttribute("data-step"), 10)).filter((v) => v > 0))].sort((a, b) => a - b),
    runs: runs.map((r) => ({ label: label(r.el), text: r.text.slice(0, 40), chars: r.chars.filter((c) => !c[9]).map((c) => c.slice(0, 4).map((v) => +v.toFixed(1))), box: r.box, fs: r.fs, bold: r.bold, pure: r.pure, fill: r.fill, chrome: r.chrome, family: r.family, weight: r.weight, svg: r.svg })),
  };
}

/** 文字だけを消す（地の色を測るため）。影・下線・縁取りは残す。返り値は無い。戻すときは restoreText。 */
export function hideText() {
  const page = document.querySelector(".qs-page.qs-on");
  for (const el of page.querySelectorAll("*")) {
    const s = getComputedStyle(el);
    if (s.backgroundClip === "text" || s.webkitBackgroundClip === "text") el.setAttribute("data-qs-cliptext", "");
    if (el.localName === "text" || el.localName === "tspan") { if (s.fill === "none" || /, 0\)$/.test(s.fill)) el.setAttribute("data-qs-outline", ""); }
  }
  const css = document.createElement("style");
  css.id = "qs-hide";
  css.textContent = "*{-webkit-text-fill-color:transparent!important;-webkit-text-stroke-color:transparent!important}svg text,svg tspan,svg textPath{fill:transparent!important}[data-qs-cliptext]{background:none!important}[data-qs-outline]{stroke:transparent!important}";
  document.head.append(css);
}
export function restoreText() {
  document.getElementById("qs-hide")?.remove();
}

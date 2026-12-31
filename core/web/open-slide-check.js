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
    // 図形の塗り・線の透け具合。oklch() や color() は「/ α」で書かれる
    const opacityOf = (c) => { const m = /\/\s*([\d.]+)(%?)\s*\)$/.exec(c); return m ? m[1] / (m[2] ? 100 : 1) : alpha(c); };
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
    // --- 図形（罫線・塗り・SVG の形） -------------------------------------------------
    const FULL = (r) => r.width >= 1919 && r.height >= 1079;       // 画面いっぱいの箱は舞台とみなす
    const UNPAINTED = "defs,clipPath,mask,marker,pattern,symbol";
    // 入れ子の <svg> と foreignObject の表示枠（画面の座標）。getBoundingClientRect() は中身の範囲を返すので使わない。
    // <svg> の x・y は親の座標、foreignObject の x・y は自分の transform が掛かった座標
    function viewport(e, s) {
      const own = e instanceof SVGSVGElement;
      let m = (own ? e.parentElement : e).getScreenCTM?.();
      if (!m) return null;
      m = DOMMatrix.fromMatrix(m);
      if (own && s.transform !== "none") m.multiplySelf(new DOMMatrix(s.transform));
      const [x, y, w, h] = ["x", "y", "width", "height"].map((n) => e[n].baseVal.value);
      return boundsOf([[x, y], [x + w, y], [x, y + h], [x + w, y + h]].map(([a, b]) => new DOMPoint(a, b).matrixTransform(m)));
    }
    const boundsOf = (points) => { const xs = points.map((p) => p.x), ys = points.map((p) => p.y); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
    // 途中の箱が切り抜く範囲。要素自身の overflow は、自分の背景と枠を切らない
    function clipOf(el, from = el.parentElement) {
      const c = [-Infinity, -Infinity, Infinity, Infinity];
      for (let e = from; e && e !== root; e = e.parentElement) {
        const s = st(e);
        if (isSvg(e)) {
          if (!(e instanceof SVGSVGElement || e instanceof SVGForeignObjectElement)) continue;
          const v = (s.overflowX !== "visible" || s.overflowY !== "visible") && viewport(e, s);
          if (!v || FULL({ width: v[2] - v[0], height: v[3] - v[1] })) continue;
          if (s.overflowX !== "visible") { c[0] = Math.max(c[0], v[0]); c[2] = Math.min(c[2], v[2]); }
          if (s.overflowY !== "visible") { c[1] = Math.max(c[1], v[1]); c[3] = Math.min(c[3], v[3]); }
          continue;
        }
        if (/^(inline|contents)$/.test(s.display) && !(e instanceof SVGSVGElement)) continue;
        const x = s.overflowX !== "visible", y = s.overflowY !== "visible";
        if (!x && !y) continue;
        const r = e.getBoundingClientRect();
        if (FULL(r)) continue;
        const k = mat(e).s;
        const side = (n) => (parseFloat(s[`border${n}Width`]) || 0) * k;
        if (x) { c[0] = Math.max(c[0], r.left + side("Left")); c[2] = Math.min(c[2], r.right - side("Right")); }
        if (y) { c[1] = Math.max(c[1], r.top + side("Top")); c[3] = Math.min(c[3], r.bottom - side("Bottom")); }
      }
      return c;
    }
    const masked = (el) => { for (let e = el; e && e !== root; e = e.parentElement) { const s = st(e); if (s.clipPath !== "none" || (s.maskImage && s.maskImage !== "none")) return true; } return false; };
    // 線の形（line・path・polyline・polygon）は、外接矩形に太さを足すと合わない（端から端の横線は外へ出ない・とがった角は大きく出る）。
    // 同じ太さ・端・角・破線で canvas に描いて測る。塗り（fill）か線（stroke）の片方だけを描く。min は、縮めて描くときの線の太さの下限
    function draw(g, el, s, m, stroke, min = 0) {
      let path;
      if (el.localName === "line") {
        path = new Path2D();
        path.moveTo(el.x1.baseVal.value, el.y1.baseVal.value);
        path.lineTo(el.x2.baseVal.value, el.y2.baseVal.value);
      } else if (el.localName === "path") {
        path = new Path2D(/^path\("(.*)"\)$/.exec(s.d)?.[1] ?? el.getAttribute("d") ?? "");
      } else {
        path = new Path2D();
        [...el.points].forEach((p, i) => (i ? path.lineTo(p.x, p.y) : path.moveTo(p.x, p.y)));
        if (el.localName === "polygon") path.closePath();
      }
      // non-scaling-stroke は、形だけを画面の座標へ移し、太さは画面の px のまま描く
      let scale = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
      if (s.vectorEffect === "non-scaling-stroke") { const moved = new Path2D(); moved.addPath(path, m); path = moved; scale = 1; }
      else g.transform(m.a, m.b, m.c, m.d, m.e, m.f);
      if (!stroke) { g.fill(path, s.fillRule); return; }
      const unit = el.hasAttribute("pathLength") && el.pathLength.baseVal.value ? el.getTotalLength() / el.pathLength.baseVal.value : 1;
      g.lineWidth = Math.max(parseFloat(s.strokeWidth), min / scale);
      g.lineCap = s.strokeLinecap;
      g.lineJoin = /^(round|bevel)$/.test(s.strokeLinejoin) ? s.strokeLinejoin : "miter";
      g.miterLimit = parseFloat(s.strokeMiterlimit) || 4;
      if (s.strokeDasharray !== "none") g.setLineDash(s.strokeDasharray.split(/[\s,]+/).map((v) => parseFloat(v) * unit));
      g.lineDashOffset = (parseFloat(s.strokeDashoffset) || 0) * unit;
      g.stroke(path);
    }
    const canvas = (width, height) => Object.assign(document.createElement("canvas"), { width, height }).getContext("2d", { willReadFrequently: true });
    // area の中で塗られた画素の範囲。canvas の大きさが、途中の箱の切り抜きになる
    function painted(el, s, m, stroke, area) {
      const x0 = Math.floor(area[0]), y0 = Math.floor(area[1]), w = Math.ceil(area[2]) - x0, h = Math.ceil(area[3]) - y0;
      const g = canvas(w, h);
      g.translate(-x0, -y0);
      draw(g, el, s, m, stroke);
      const d = g.getImageData(0, 0, w, h).data;
      let left = w, top = h, right = 0, bottom = 0;
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (d[(y * w + x) * 4 + 3] >= 16) {      // 1px 前後の線は、上下 2 行に薄く塗られる
        left = Math.min(left, x); right = Math.max(right, x + 1); top = Math.min(top, y); bottom = y + 1;
      }
      return right ? [x0 + left, y0 + top, x0 + right, y0 + bottom] : null;
    }
    // 測る帯（舞台の外 500px まで）より先に描く所があるか。view 全体を一定の大きさに縮めて描くので、時間は形の大きさに依らない
    const BAND = [-500, -500, 2420, 1580];
    function beyondBand(el, s, m, stroke, view) {
      const k = Math.min(1, 2048 / Math.max(view[2] - view[0], view[3] - view[1]));
      const w = Math.ceil((view[2] - view[0]) * k), h = Math.ceil((view[3] - view[1]) * k);
      const g = canvas(w, h);
      g.setTransform(k, 0, 0, k, -view[0] * k, -view[1] * k);
      draw(g, el, s, m, stroke, 1 / k);
      const d = g.getImageData(0, 0, w, h).data;
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        if (!d[(y * w + x) * 4 + 3]) continue;
        const l = view[0] + x / k, t = view[1] + y / k;
        if (l + 1 / k <= BAND[0] || t + 1 / k <= BAND[1] || l >= BAND[2] || t >= BAND[3]) return [l, t, l, t];
      }
      return null;
    }
    const outside = (r) => (r ? Math.max(-r[0], -r[1], r[2] - 1920, r[3] - 1080) : 0);     // 舞台の外へ出た px
    // 線の形の 1 部分（塗りか線）。far は、帯の端かその先まで描かれていた所
    function traced(el, s, m, stroke, box, reach, clip) {
      const view = clipped(reach, clip);
      if (outside(view) <= 1) return { rect: box };
      const area = clipped(view, BAND);
      const rect = area && painted(el, s, m, stroke, area);
      if (view[0] >= BAND[0] && view[1] >= BAND[1] && view[2] <= BAND[2] && view[3] <= BAND[3]) return { rect };
      if (outside(rect) >= 499) return { rect, far: rect };
      return { rect, far: outside(rect) > 1 ? null : beyondBand(el, s, m, stroke, view) };
    }
    // SVG の形の、塗りと線の部分。getBoundingClientRect は線の太さを含まないので、自分で測る
    function svgShape(el, clip) {
      const s = st(el), m = el.getScreenCTM();
      if (!m) return null;
      const filled = el.localName !== "line" && s.fill !== "none" && opacityOf(s.fill) > 0 && +s.fillOpacity > 0;
      const stroked = s.stroke !== "none" && opacityOf(s.stroke) > 0 && +s.strokeOpacity > 0 && parseFloat(s.strokeWidth) > 0;
      if (!filled && !stroked) return null;
      const scale = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
      const half = stroked ? parseFloat(s.strokeWidth) / 2 / (s.vectorEffect === "non-scaling-stroke" ? scale : 1) : 0;
      const b = el.getBBox();
      const drawn = /^(line|path|polyline|polygon)$/.test(el.localName);
      if (!b.width && !b.height && !drawn) return null;
      const around = (n) => boundsOf([[b.x - n, b.y - n], [b.x + b.width + n, b.y - n], [b.x - n, b.y + b.height + n], [b.x + b.width + n, b.y + b.height + n]].map(([x, y]) => new DOMPoint(x, y).matrixTransform(m)));
      const parts = [];
      if (filled) {
        const box = around(0);
        const covers = box[0] <= 1 && box[1] <= 1 && box[2] >= 1919 && box[3] >= 1079;      // 舞台を覆う塗りは背景（測らない）
        const solid = opacityOf(s.fill) >= 0.99 && +s.fillOpacity >= 0.99;
        const inverse = solid ? DOMMatrix.fromMatrix(m).inverse() : null;
        const inside = solid ? (x, y) => el.isPointInFill(new DOMPoint(x, y).matrixTransform(inverse)) : null;
        parts.push({ ...(drawn && !covers ? traced(el, s, m, false, box, box, clip) : { rect: box }), fill: true, inside });
      }
      if (stroked) {
        let segment = null;
        if (el.localName === "line") {
          const [from, to] = [[el.x1, el.y1], [el.x2, el.y2]].map(([x, y]) => new DOMPoint(x.baseVal.value, y.baseVal.value).matrixTransform(m));
          if (from.x === to.x && from.y === to.y) return null;
          segment = { from: [from.x, from.y], to: [to.x, to.y], width: half * 2 * scale };
        }
        // とがった角は、太さの半分の miterlimit 倍まで先へ出る。そこまで含めて舞台の中なら、描かなくてよい
        const box = around(half);
        parts.push({ ...(drawn ? traced(el, s, m, true, box, around(half * Math.max(parseFloat(s.strokeMiterlimit) || 4, 1.5)), clip) : { rect: box }), fill: false, segment });
      }
      return parts;
    }
    // 角丸の箱の塗りの中か（半径の合計が辺を超えるときは、CSS と同じ割合で縮める）
    function roundedBox(s, r, k) {
      const radii = ["TopLeft", "TopRight", "BottomRight", "BottomLeft"].map((n) => {
        const [h, v = h] = s[`border${n}Radius`].split(/ (?![^(]*\))/);
        const px = (t, side) => (/^[\d.]+px$/.test(t) ? parseFloat(t) * k : /^[\d.]+%$/.test(t) ? (parseFloat(t) / 100) * side : side / 2);
        return [px(h, r.width), px(v, r.height)];
      });
      const [tl, tr, br, bl] = radii;
      const f = Math.min(1, r.width / (tl[0] + tr[0] || 1), r.width / (bl[0] + br[0] || 1), r.height / (tl[1] + bl[1] || 1), r.height / (tr[1] + br[1] || 1));
      return (x, y) => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom && radii.every(([rx, ry], i) => {
        const a = rx * f, b = ry * f, right = i === 1 || i === 2, low = i >= 2;
        const dx = right ? x - (r.right - a) : r.left + a - x, dy = low ? y - (r.bottom - b) : r.top + b - y;
        return dx <= 0 || dy <= 0 || (dx / a) ** 2 + (dy / b) ** 2 <= 1;
      });
    }
    // 描かれている矩形を要素ごとに集める。{el, name, parts: [{rect: [x0,y0,x1,y1], fill, segment}]}
    function figures() {
      const out = [];
      for (const el of root.querySelectorAll("*")) {
        if (el.localName === "img" || el.closest(UNPAINTED)) continue;
        if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
        const parts = [];
        let name = "";
        if (isSvg(el)) {
          if (!(el instanceof SVGGeometryElement)) continue;
          if (mat(el).skew || masked(el)) continue;
          const g = svgShape(el, clipOf(el));
          if (g) { parts.push(...g); name = `${el.localName === "line" ? "線" : "図形"} ${el.localName}`; }
        } else {
          const s = st(el);
          const sides = ["Top", "Right", "Bottom", "Left"].filter((n) => parseFloat(s[`border${n}Width`]) > 0 && !/^(none|hidden)$/.test(s[`border${n}Style`]) && opacityOf(s[`border${n}Color`]) > 0);
          const back = opacityOf(s.backgroundColor) > 0 || (s.backgroundImage !== "none" && s.backgroundClip !== "text");
          if (!back && !sides.length) continue;
          const k = mat(el).s;
          for (const r of el.getClientRects()) {
            if (!r.width || !r.height) continue;
            if (back) parts.push({ rect: [r.left, r.top, r.right, r.bottom], fill: true, inside: opacityOf(s.backgroundColor) >= 0.99 ? roundedBox(s, r, k) : null });
            for (const n of sides) {
              const w = parseFloat(s[`border${n}Width`]) * k;
              const rect = [n === "Right" ? r.right - w : r.left, n === "Bottom" ? r.bottom - w : r.top, n === "Left" ? r.left + w : r.right, n === "Top" ? r.top + w : r.bottom];
              // 1 辺だけの実線は、線と字の判定にも使う
              let segment = null;
              if (sides.length === 1 && !back && s[`border${n}Style`] === "solid") {
                const x = (rect[0] + rect[2]) / 2, y = (rect[1] + rect[3]) / 2;
                segment = n === "Top" || n === "Bottom" ? { from: [rect[0], y], to: [rect[2], y], width: w } : { from: [x, rect[1]], to: [x, rect[3]], width: w };
              }
              parts.push({ rect, fill: false, segment });
            }
          }
          name = `${sides.length ? (back ? "塗りと枠" : "罫線") : "塗り"} ${el.localName}`;
        }
        if (!parts.length || mat(el).skew || masked(el)) continue;
        out.push({ el, name, parts, clip: clipOf(el) });
      }
      return out;
    }
    const clipped = (r, c) => { if (!r) return null; const v = [Math.max(r[0], c[0]), Math.max(r[1], c[1]), Math.min(r[2], c[2]), Math.min(r[3], c[3])]; return v[2] > v[0] && v[3] > v[1] ? v : null; };
    // 舞台の外へ出た図形。舞台の 4 辺を覆う塗りは背景として扱う。要素ごとに 1 件
    function outsideStage(shapes, found) {
      for (const f of shapes) {
        if (f.el.closest("[data-bleed-ok]")) continue;
        let px = 0, worst = null, far = false;
        for (const p of f.parts) {
          const v = p.far || clipped(p.rect, f.clip);
          if (!v || (p.fill && v[0] <= 1 && v[1] <= 1 && v[2] >= 1919 && v[3] >= 1079)) continue;
          const o = p.far ? Infinity : outside(v);
          if (o > px) { px = o; worst = v; far = Boolean(p.far); }
        }
        if (px > 1) found.push(`はみ出し「${f.name}」(x${Math.round(worst[0])} y${Math.round(worst[1])}) 1920×1080 の外へ ${far ? "500px 以上" : `${Math.ceil(px)}px`}（内側へ戻す。わざと出すなら data-bleed-ok）`);
      }
    }
    // --- 線が字を通る（細い直線の中心が、字面の内側 2px より深くを通る） ----------------
    // 外すときは、この関数と呼び出しの 1 行を消す
    function linesOverText(shapes, runs, add) {
      // 重なりの前後は、z-index と文書の順で見る
      const z = (n) => { for (; n && n !== root; n = n.parentElement) { const v = parseInt(st(n).zIndex, 10); if (!Number.isNaN(v)) return v; } return 0; };
      const above = (a, b) => z(a) > z(b) || (z(a) === z(b) && Boolean(b.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_FOLLOWING));
      const opaque = (el) => { for (let e = el; e && e !== root; e = e.parentElement) if (st(e).opacity !== "1") return false; return true; };
      // 線分が矩形を通る区間（from からの割合）。通らなければ null
      const crosses = ([ax, ay], [bx, by], [x0, y0, x1, y1]) => {
        if (x1 <= x0 || y1 <= y0) return null;
        let lo = 0, hi = 1;
        for (const [p, q] of [[ax - bx, ax - x0], [bx - ax, x1 - ax], [ay - by, ay - y0], [by - ay, y1 - ay]]) {
          if (p === 0) { if (q <= 0) return null; } else if (p < 0) lo = Math.max(lo, q / p); else hi = Math.min(hi, q / p);
        }
        return lo < hi ? [lo, hi] : null;
      };
      // 線より上・字より下の不透明な塗り（字の地は、祖先でも兄弟でもよい）が、字の枠の中を通る線を隠すか。
      // 約 1px 刻みで、線の中心と両縁が塗りの中にあるかを見る（穴や凹みのある形・角丸でも成り立つ）
      const hidden = (g, range, run, line) => {
        const plates = shapes.filter((f) => above(f.el, line) && !above(f.el, run.el) && opaque(f.el))
          .flatMap((f) => f.parts.filter((p) => p.inside).map((p) => ({ inside: p.inside, v: clipped(p.rect, f.clip) })).filter((p) => p.v));
        if (!plates.length) return false;
        const [ax, ay] = g.from, dx = g.to[0] - ax, dy = g.to[1] - ay, len = Math.hypot(dx, dy);
        const half = Math.max(g.width / 2 - 0.25, 0), nx = (-dy / len) * half, ny = (dx / len) * half;
        const steps = Math.ceil((range[1] - range[0]) * len) || 1;
        for (let i = 0; i <= steps; i++) {
          const t = range[0] + ((range[1] - range[0]) * i) / steps, x = ax + dx * t, y = ay + dy * t;
          for (const [a, b] of [[x, y], [x + nx, y + ny], [x - nx, y - ny]])
            if (!plates.some(({ v, inside }) => a >= v[0] && a <= v[2] && b >= v[1] && b <= v[3] && inside(a, b))) return false;
        }
        return true;
      };
      const stage = [0, 0, 1920, 1080];
      for (const f of shapes) for (const { segment: g } of f.parts) {
        const view = clipped(f.clip, stage);       // 舞台の外の箱に隠れた線は、交差が空になる
        if (!view || !g || g.width < 1 || g.width > 12 || Math.hypot(g.to[0] - g.from[0], g.to[1] - g.from[1]) < 40) continue;
        for (const run of runs) {
          if (run.block.contains(f.el) || f.el.contains(run.el)) continue;
          const frame = clipOf(run.el, run.el);
          const on = run.seen.some(([x, y, w, h]) => {
            if (!clipped([x, y, x + w, y + h], frame)) return false;
            const inner = clipped([x + 2, y + 2, x + w - 2, y + h - 2], view);
            if (!inner || !crosses(g.from, g.to, inner)) return false;
            const range = crosses(g.from, g.to, clipped([x + 1, y + 1, x + w - 1, y + h - 1], view));
            return !hidden(g, range, run, f.el);
          });
          if (on) add("線が字を通る", run, `${f.name} が字の上を通る（線か字をずらす）`);
        }
      }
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
    // 端の余白。同じ段落に切れ・はみ出しがあれば、そちらだけを出す
    const reported = new Set(runs.filter((r) => r.cut).map((r) => r.block)), near = new Map();
    for (const run of runs) {
      if (reported.has(run.block) || run.el.closest("[data-bleed-ok]")) continue;
      let px = 0;
      const frame = clipOf(run.el, run.el);
      for (const [x, y, w, h] of run.chars.filter(([x, y, w, h]) => clipped([x, y, x + w, y + h], frame))) px = Math.max(px, L.safe - x, L.safe - y, x + w - (1920 - L.safe), y + h - (1080 - L.safe));
      if (px > 1 && !(near.get(run.block)?.px >= px)) near.set(run.block, { run, px });
    }
    for (const { run, px } of near.values()) add("端の余白", run, `端から ${L.safe}px より外へ ${Math.ceil(px)}px（内側へ ${Math.ceil(px)}px 戻す。わざと端に置くなら data-bleed-ok）`);

    const shapes = figures();
    outsideStage(shapes, found);
    const hit = (a, b) => Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]) > 0 && Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]) > 0;
    for (let i = 0; i < runs.length; i++) for (let j = i + 1; j < runs.length; j++) {
      const a = runs[i], b = runs[j];
      if (a.block === b.block || !hit(a.box, b.box)) continue;
      if (a.seen.some((p) => hit(p, b.box) && b.seen.some((q) => Math.min(p[0] + p[2], q[0] + q[2]) - Math.max(p[0], q[0]) > 2 && Math.min(p[1] + p[3], q[1] + q[3]) - Math.max(p[1], q[1]) > 2)))
        add("字の重なり", a, `と「${b.text}」が重なる`);
    }
    linesOverText(shapes, runs, add);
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

// 描いた画素で確かめる検査（ADR 0003）。ブラウザの中（何も無いページ）で動く関数。
// a = 普通に描いた画面、b = 文字だけを消した画面（どちらも PNG の data URI・1920×1080）。
// 差の出た画素が字の芯。その場所の b が「実際に描かれた地」なので、写真・グラデーション・透過・blend の上でも同じ測り方で済む。
export async function pixelsInPage({ a, b, runs, crossings, empties, limits, never }) {
  const load = async (src) => {
    const bmp = await createImageBitmap(await (await fetch(src)).blob());
    const c = new OffscreenCanvas(1920, 1080).getContext("2d", { willReadFrequently: true });
    c.drawImage(bmp, 0, 0);
    return c.getImageData(0, 0, 1920, 1080).data;
  };
  const [A, B] = await Promise.all([load(a), load(b)]);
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
    if (run.chrome === "mark") return;
    const got = [];
    let lost = 0, seen = 0;
    const solid = run.pure ? run.fill.match(/[\d.]+/g).slice(0, 3).map((v) => Math.round(+v)) : null;
    for (const c of run.chars) {
      if (empties.some((r) => inside(c, r))) continue;        // まだ描いていない絵の上は測らない
      const [x0, y0, x1, y1] = clip(c);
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
export async function groundsInPage({ png, rects }) {
  const bmp = await createImageBitmap(await (await fetch(png)).blob());
  const c = new OffscreenCanvas(1920, 1080).getContext("2d", { willReadFrequently: true });
  c.drawImage(bmp, 0, 0);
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

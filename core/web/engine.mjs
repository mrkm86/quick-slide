// Chrome を 1 回だけ起こし、組み立て → 枠を載せる → 測る → 撮る → 印刷 を通しで行う（ADR 0002・0003）。
//
//   node engine.mjs <job.json> <result.json>
//
// 描く文書は、資料のフォルダを直に開かない。組み終えた 1 枚を、横取りした架空の URL（https://qs.invalid/）から渡し、ほかの読み込みは
// すべて断る（ネットワークにもローカルのファイルにも出ない）。検査に使う文書と配る deck.html は、字体の渡し方と CSP の字体の行を除いて同じもの。
// puppeteer-core と Chrome の在りかは呼ぶ側（browser.py）が環境変数で渡す。job と result の形は render.py の先頭。
import { createRequire } from "node:module";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import url from "node:url";
import { composeInPage } from "./compose.mjs";
import { scopeCss } from "./cssfix.mjs";

const HERE = path.dirname(url.fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const puppeteer = require(path.join(process.env.HTML_SLIDE_NODE_MODULES, "puppeteer-core"));
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const BASE = "https://qs.invalid/";
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const safeCss = (s) => s.replace(/<\/(?=style)/gi, "<\\/").replace(/<!--/g, "<\\!--");

// --- 参照 → data URI -----------------------------------------------------------------------
const MIME = { ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".avif": "image/avif", ".svg": "image/svg+xml",
  ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf", ".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav" };
const inRoot = (p, root) => { const r = path.relative(root, p); return r === "" || (!r.startsWith("..") && !path.isAbsolute(r)); };
const fileCache = new Map();
/** 資料（かテイスト）のフォルダの中のファイルだけを読む。dirs の順に探す。 */
async function resolveRef(ref, dirs, root, tool) {
  if (/^[a-z][a-z0-9+.-]*:|^\/\/|^\\\\|^[/\\]/i.test(ref)) return { why: "outside" };
  let rel;
  try { rel = decodeURIComponent(ref.replace(/[?#].*$/, "")); } catch { rel = ref; }
  if (/^[a-z][a-z0-9+.-]*:|^[/\\]|\0/i.test(rel)) return { why: "outside" };
  const realRoot = fs.realpathSync(root);
  let outside = false;
  for (const d of dirs) {
    const p = path.resolve(d, rel);
    if (!fs.existsSync(p)) { if (!inRoot(p, path.resolve(root))) outside = true; continue; }
    const real = fs.realpathSync(p);
    if (!inRoot(real, realRoot)) { outside = true; continue; }
    if (!fs.statSync(real).isFile()) return { why: "ファイルではない" };
    const type = MIME[path.extname(real).toLowerCase()];
    if (!type) return { why: "使えない種類のファイル" };
    return { data: await dataUri(real, type, tool) };
  }
  return { why: outside ? "outside" : "ファイルが無い" };
}
async function dataUri(file, type, tool) {
  if (fileCache.has(file)) return fileCache.get(file);
  const buf = fs.readFileSync(file);
  let out = `data:${type};base64,${buf.toString("base64")}`;
  // 透ける所の無い大きな PNG は JPEG にする（写真を PNG のまま入れると、10 枚で 30MB になる）
  if ((type === "image/png" || type === "image/webp") && buf.length > 400_000) {
    const small = await tool.evaluate(async (src) => {
      try {
        const b = await createImageBitmap(await (await fetch(src)).blob());
        const k = Math.min(1, 2560 / Math.max(b.width, b.height)), w = Math.round(b.width * k), h = Math.round(b.height * k);
        const c = new OffscreenCanvas(w, h), g = c.getContext("2d");
        g.imageSmoothingQuality = "high"; g.drawImage(b, 0, 0, w, h);
        const d = g.getImageData(0, 0, w, h).data;
        for (let i = 3; i < d.length; i += 4) if (d[i] < 250) return null;
        const blob = await c.convertToBlob({ type: "image/jpeg", quality: 0.9 });
        return await new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsDataURL(blob); });
      } catch { return null; }
    }, out);
    if (small && small.length < out.length) out = small;
  }
  fileCache.set(file, out);
  return out;
}

// --- 文書 ----------------------------------------------------------------------------------
const motion = fs.readFileSync(path.join(HERE, "motion.js"), "utf8").trim();         // 段ごとの見た目。画面・検査・印刷が、同じものを使う
const player = fs.readFileSync(path.join(HERE, "player.js"), "utf8").trim();
const stageJs = job.player ? job.player.js.trim() : "";                              // 発表の部品（一覧・自動再生など）。motion のページがある資料だけ
const baseCss = fs.readFileSync(path.join(HERE, "base.css"), "utf8");
const checker = fs.readFileSync(path.join(HERE, "check.js"), "utf8").trim();        // 検査の本体。手元の検査も、これを呼ぶ
const scripts = [motion, player, stageJs, checker].filter(Boolean);
const hashes = scripts.map((s) => `'sha256-${crypto.createHash("sha256").update(`\n${s}\n`).digest("base64")}'`).join(" ");

function facesCss(forRender) {
  return job.faces.map((f, i) => {
    const src = f.data ? `url("${f.data}")` : forRender ? `url("${BASE}font/${i}")` : `local("${f.family}")`;
    return `@font-face{font-family:"${f.family}";font-weight:${f.weight};font-style:normal;font-display:block;src:${src}}`;
  }).join("\n");
}

function chromeHtml(p, i, d) {
  const logo = d?.logo;                                    // 1 枚絵のページは、帯の部品を載せない表紙でも、ロゴだけは載せる
  if (!p.chrome && !job.chrome.watermark && !logo) return "";
  const parts = [];
  if (p.chrome) {
    const at = d || {};
    const style = (o) => (o ? ` style="${o}"` : "");
    const pic = p.mode === "image";                      // 1 枚絵のページのフッタは、前の呼び方（image_slide.py）の位置・大きさ・濃さ
    if (job.chrome.footer) parts.push(`<div class="qs-foot${pic ? " qs-foot-pic" : ""}${at.foot?.plate ? " qs-plate" : ""}"${style([at.foot?.css, logo?.corner === "bottom-left" ? `left:calc(var(--pad-x) + ${logo.box[2] + (pic ? 28 : 24)}px)` : ""].filter(Boolean).join(";"))}>${esc(job.chrome.footer)}</div>`);
    if (job.chrome.page_numbers) parts.push(`<div class="qs-no${at.no?.plate ? " qs-plate" : ""}"${style([at.no?.css, logo?.corner === "bottom-right" ? `right:calc(var(--pad-x) + ${logo.box[2] + 24}px)` : ""].filter(Boolean).join(";"))}>${i + 1}</div>`);
  }
  if (logo) {
    const [x, y, w, h] = logo.box;
    const [l, t, pw, ph] = logo.plateBox || [x - 12, y - 12, w + 24, h + 24];
    if (logo.plate) parts.push(`<div style="left:${l}px;top:${t}px;width:${pw}px;height:${ph}px;border-radius:${logo.radius ?? 8}px;background:${logo.plate}"></div>`);
    parts.push(`<img class="qs-logo" alt="ロゴ" src="${logo.white ? job.chrome.logo.white : job.chrome.logo.data}" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px">`);
  }
  if (job.chrome.watermark) parts.push(`<div class="qs-mark">${esc(job.chrome.watermark)}</div>`);
  return `<div class="qs-chrome">${parts.join("")}</div>`;
}

function documentHtml(pages, taste, decisions, forRender) {
  const csp = `default-src 'none'; img-src data:; media-src data:; font-src data:${forRender ? " " + BASE : ""}; style-src 'unsafe-inline'; script-src ${hashes}; base-uri 'none'; form-action 'none'`;
  const deckJs = scripts.filter((s) => !(forRender && s === stageJs));                // 検査と印刷には、発表の部品を置かない
  return `<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(job.title)}</title>
<style>
${safeCss(facesCss(forRender))}
${safeCss(taste)}
${safeCss(baseCss)}
${job.player ? safeCss(job.player.css) : ""}
</style>
${pages.map((p) => `<style>\n/* ${p.id} */\n${safeCss(p.css)}\n</style>`).join("\n")}
</head>
<body>
<main id="qs-stage" data-limits="${esc(JSON.stringify(job.limits))}"${job.taste.never_flood ? ` data-never="${job.taste.never_flood}"` : ""}${job.taste.motion.move !== 1 || job.taste.motion.pause !== 1 ? ` data-tempo="${job.taste.motion.move},${job.taste.motion.pause}"` : ""}${job.player && !forRender ? ` data-player="${esc(JSON.stringify(job.player.config))}"` : ""}>
${pages.map((p, i) => `<div class="qs-page" data-id="${esc(p.id)}"${p.mode === "motion" ? ' data-mode="motion"' : ""} aria-label="${esc(p.title)}">\n${p.html}\n${chromeHtml(p, i, decisions?.[i])}</div>`).join("\n")}
</main>
${deckJs.map((s) => `<script>\n${s}\n</script>`).join("\n")}
</body>
</html>
`;
}

// --- 描く ----------------------------------------------------------------------------------
const browser = await puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: true, protocolTimeout: 300_000,
  args: ["--no-sandbox", "--font-render-hinting=none", "--force-color-profile=srgb", "--disable-lcd-text", "--hide-scrollbars"] });
const result = { pages: [], doc: [], slots: [], outputs: {}, chrome: await browser.version() };
try {
  const tool = await browser.newPage();
  const src = fs.readFileSync(path.join(HERE, "cssfix.mjs"), "utf8").replace(/^export /gm, "");
  await tool.evaluate(`window.CSSFIX = (() => { ${src}\nreturn { scopeCss, collectNames, fixInline, fixValue, tokenize }; })()`);

  await tool.evaluate(checker);

  // テイスト
  const tasteRefs = new Set();
  scopeCss(job.taste.css, null, { onUrl: (r) => { if (!/^data:/i.test(r)) tasteRefs.add(r); return r; } });
  const tasteMap = {};
  for (const r of tasteRefs) tasteMap[r] = await resolveRef(r, [job.taste.dir], job.taste.dir, tool);
  const tasteGot = scopeCss(job.taste.css, null, { onUrl: (r) => (/^data:/i.test(r) ? r : tasteMap[r].data || null) });
  for (const [r, v] of Object.entries(tasteMap)) if (!v.data) result.doc.push({ level: "error", rule: v.why === "outside" ? "external-ref" : "missing-asset", target: "taste.css", detail: `テイストの参照を読めない: ${r}（${v.why === "outside" ? "テイストのフォルダの外" : v.why}）`, fix: "ファイルをテイストのフォルダに置く" });
  for (const n of tasteGot.notes) if (n.at === "@import") result.doc.push({ level: "error", rule: "external-ref", target: "taste.css", detail: `@import は使えない: ${n.text.slice(0, 100)}`, fix: "taste.css に直に書く" });
  const taste = tasteGot.css;

  // ページ
  const pages = [];
  for (const p of job.pages) {
    const first = await tool.evaluate(composeInPage, { page: p, map: null, gen: null });
    const map = {};
    for (const r of first.refs) map[r] = await resolveRef(r, [p.dir, job.root], job.root, tool);
    const gen = {};
    for (const s of first.slots) { const f = job.gen?.[`${s.page}/${s.slot}`]; if (f) gen[`${s.page}/${s.slot}`] = await dataUri(f, MIME[path.extname(f).toLowerCase()] || "image/png", tool); }
    const got = await tool.evaluate(composeInPage, { page: p, map, gen });
    pages.push({ ...got, id: p.id, title: p.title, mode: p.mode, logo: p.logo });
    result.pages.push({ id: p.id, findings: got.findings, literals: got.literals, chrome: got.chrome });
    result.slots.push(...got.slots);
  }

  const view = await browser.newPage();
  await view.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
  let current = "";
  const blocked = new Set();
  await view.setRequestInterception(true);
  view.on("request", (q) => {
    const u = q.url();
    if (u.startsWith("data:")) return q.continue();
    if (u.split(/[?#]/)[0] === BASE) return q.respond({ status: 200, contentType: "text/html; charset=utf-8", body: current });
    const m = /^https:\/\/qs\.invalid\/font\/(\d+)$/.exec(u);
    if (m && job.faces[+m[1]]) return q.respond({ status: 200, contentType: "font/ttf", headers: { "Access-Control-Allow-Origin": "*" }, body: fs.readFileSync(job.faces[+m[1]].file) });
    if (!/favicon\.ico$/.test(u)) blocked.add(u.slice(0, 200));
    return q.abort();
  });
  const load = async (html, query = "") => {
    current = html;
    await view.goto(BASE + query, { waitUntil: "load", timeout: 120_000 });
    await view.evaluate(async () => {
      addEventListener("securitypolicyviolation", () => {});
      await Promise.all([...document.fonts].map((f) => f.load().catch(() => null)));
      await document.fonts.ready;
      await Promise.all([...document.images].map((i) => i.decode().catch(() => null)));
    });
  };
  /** 動きは最終の形に固定する（終わりの無い動きは外す）。画像にも PDF にも同じものを使う。 */
  const settle = () => view.evaluate(async () => {
    for (const a of document.getAnimations()) { try { a.finish(); } catch { a.cancel(); } }
    document.querySelectorAll("svg").forEach((s) => { try { s.setCurrentTime(1e4); s.pauseAnimations(); } catch { /* 動きの無い SVG */ } });
    await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
  });
  const show = (i, stop = null) => view.evaluate(async (k, stop) => {      // stop を省けば、最後の段
    document.querySelectorAll(".qs-page").forEach((p, n) => p.classList.toggle("qs-on", n === k));
    QSMotion.apply(document.querySelector(".qs-page.qs-on"), stop);
  }, i, stop).then(settle);
  const shoot = async () => `data:image/png;base64,${await view.screenshot({ type: "png", encoding: "base64" })}`;

  // 1 回目: 枠の無い地を見て、フッタ・ページ番号の色とロゴの置き場を決める
  const lg = job.chrome.logo;
  let decisions = pages.map((p) => (p.logo && !p.logo.off ? { logo: p.logo } : {}));
  pages.forEach((p, i) => { if (p.logo?.off) result.doc.push({ level: "info", rule: "logo", target: `${i + 1}枚目`, detail: "ロゴを置く空きが無いので載せていない", fix: "" }); });
  const plated = [];
  const wantsChrome = pages.some((p) => p.chrome) && (job.chrome.footer || job.chrome.page_numbers || lg);
  const needSlots = result.slots.length > 0;
  if (wantsChrome || needSlots) {
    await load(documentHtml(pages, taste, null, true));
    for (let i = 0; i < pages.length; i++) {
      await show(i);
      const at = await view.evaluate((hasLogo) => {
        const page = document.querySelector(".qs-page.qs-on"), sec = page.querySelector(":scope > section");
        const rect = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
        const c = {};
        for (const [k, q] of [["foot", ".qs-foot"], ["no", ".qs-no"]]) { const e = page.querySelector(q); if (e) c[k] = rect(e); }
        const slots = [...sec.querySelectorAll("img[data-slot]")].map((e) => ({ slot: e.getAttribute("data-slot"), rect: rect(e) }));
        const busy = [];
        if (hasLogo) {
          const w = document.createTreeWalker(sec, NodeFilter.SHOW_TEXT), g = document.createRange();
          for (let n = w.nextNode(); n; n = w.nextNode()) if (n.data.trim() && n.parentElement.checkVisibility({ visibilityProperty: true })) { g.selectNodeContents(n); busy.push(...[...g.getClientRects()].map((r) => [r.left, r.top, r.width, r.height])); }
          sec.querySelectorAll("img,image,path,line,rect,circle,ellipse,polyline,polygon").forEach((e) => { if (!e.closest("defs,clipPath,mask,marker,pattern,symbol")) busy.push(rect(e)); });
        }
        const s = getComputedStyle(page), probe = document.createElement("i"), col = {};
        page.append(probe);
        for (const v of ["--sub", "--ink", "--bg"]) { probe.style.color = `var(${v})`; col[v] = getComputedStyle(probe).color; }
        probe.remove();
        page.querySelector(".qs-chrome")?.style.setProperty("visibility", "hidden");
        return { c, slots, busy, col, padX: parseFloat(s.getPropertyValue("--pad-x")) || 120 };
      }, !!lg);
      for (const s of at.slots) { const o = result.slots.find((x) => x.page === pages[i].id && x.slot === s.slot); if (o) o.rect = s.rect.map(Math.round); }
      if (!pages[i].chrome || !wantsChrome) continue;
      const rects = { ...at.c };
      const cands = [];
      if (lg) for (const corner of lg.order) {
        const y = corner === "top-right" ? 60 - lg.h / 2 : 1080 - 46 - lg.h / 2, x = corner === "bottom-left" ? at.padX : 1920 - at.padX - lg.w;
        const box = [Math.round(x), Math.round(y), lg.w, lg.h];
        if (at.busy.some((b) => b[2] > 0 && b[3] > 0 && b[0] < box[0] + box[2] + 12 && b[0] + b[2] > box[0] - 12 && b[1] < box[1] + box[3] + 12 && b[1] + b[3] > box[1] - 12)) continue;
        cands.push({ corner, box }); rects[`logo${cands.length - 1}`] = [box[0] - 16, box[1] - 16, box[2] + 32, box[3] + 32];
        break;
      }
      const g = await tool.evaluate((q) => QSCheck.grounds(q), { png: await shoot(), rects });
      const d = decisions[i];
      const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
      const lumOf = (c) => { const m = c.startsWith("#") ? [1, 3, 5].map((k) => parseInt(c.slice(k, k + 2), 16)) : c.match(/[\d.]+/g).map(Number); return 0.2126 * lin(m[0]) + 0.7152 * lin(m[1]) + 0.0722 * lin(m[2]); };
      const ratio = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      for (const k of ["foot", "no"]) {
        if (!g[k]) continue;
        const worst = (c) => Math.min(ratio(lumOf(c), g[k].dark), ratio(lumOf(c), g[k].light));
        const tones = [["var(--sub)", at.col["--sub"]], ["var(--ink)", at.col["--ink"]], ["var(--bg)", at.col["--bg"]], ["#ffffff", "#ffffff"], ["#111111", "#111111"]];
        const pick = tones.slice(k === "foot" && pages[i].mode === "image" ? 1 : 0).find(([, c]) => worst(c) >= 4.7);   // 1 枚絵のフッタは控えめな色にしない
        d[k] = pick ? { css: `color:${pick[0]}` } : { css: "color:var(--ink);background:var(--bg)", plate: true };
      }
      if (lg && pages[i].mode !== "image") {                  // 1 枚絵のページの置き場は決まっている（絵が無いうちは、載せも知らせもしない）
        if (!cands.length) result.doc.push({ level: "info", rule: "logo", target: `${i + 1}枚目`, detail: "ロゴを置く空きが無いので載せていない", fix: "" });
        else {
          const ground = lumOf(g.logo0.main), c = cands[0];
          d.logo = { ...c, white: false, plate: null };
          if (lg.lum != null && ratio(lg.lum, ground) < 3) {
            if (lg.white && ratio(lg.white_lum, ground) >= 3) d.logo.white = true;
            else { d.logo.plate = ratio(lg.lum, 1) >= 3 ? "#ffffff" : "#000000"; plated.push(i + 1); }
          }
        }
      }
    }
  }

  if (plated.length && !lg.white) result.doc.push({ level: "warn", rule: "logo", target: `${plated.join("・")}枚目`, detail: "背景の色の上でロゴが見えないので、板を敷いて載せた", fix: "背景に直に載せるなら、白いロゴを渡す（deck.json かブランドの logo_white）" });

  if (job.want.slots_only) { fs.writeFileSync(process.argv[3], JSON.stringify(result)); }
  else {
    // 配る 1 枚
    if (job.out.html) { fs.writeFileSync(job.out.html, documentHtml(pages, taste, decisions, false)); result.outputs.html = job.out.html; }
    await load(documentHtml(pages, taste, decisions, true));
    const faces = await view.evaluate(() => [...document.fonts].map((f) => ({ family: f.family.replace(/^["']|["']$/g, ""), weight: f.weight, status: f.status })));
    for (const f of faces) if (f.status === "error") result.doc.push({ level: "error", rule: "missing-font", target: f.family, detail: `字体のファイルを読み込めない: ${f.family} ${f.weight}`, fix: "字体のファイルを確かめる" });
    const cdp = await view.createCDPSession();
    await cdp.send("DOM.enable"); await cdp.send("CSS.enable");
    const used = new Map();
    const look = async (last) => {                         // 今の画面を 1 回検査する
      const m = await view.evaluate((L, last) => QSCheck.measure(L, last), job.limits, last);
      const a = await shoot();
      await view.evaluate(() => QSCheck.hideText());
      const b = await shoot();
      await view.evaluate(() => QSCheck.restoreText());
      const px = await tool.evaluate((q) => QSCheck.pixels(q), { a, b, runs: m.runs, crossings: m.crossings, empties: m.images.filter((x) => x.empty).map((x) => x.rect), limits: job.limits, never: job.taste.never_flood });
      return { m, a, found: await tool.evaluate((m, px) => QSCheck.judge(m, px), { ...m, runs: m.runs.map((r) => ({ ...r, chars: null })) }, px) };
    };
    const save = (a, ...name) => { if (!job.out.shots) return; const f = path.join(job.out.shots, ...name); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, Buffer.from(a.slice(22), "base64")); };
    const only = pages.map((_, i) => i).filter((i) => !job.only || job.only.includes(i));       // 一部だけのとき、ほかのページの結果は呼んだ側が前の回から引き継ぐ
    for (const [n, i] of only.entries()) {
      process.stdout.write(`@page ${n + 1} ${only.length} ${i + 1}\n`);
      const rp = result.pages[i], no = String(i + 1).padStart(2, "0"), early = [];
      const stops = await view.evaluate((k) => { const p = document.querySelectorAll(".qs-page")[k]; return QSMotion.stops(p); }, i);
      for (let k = 0; k < stops.length - 1; k++) {         // 途中の段
        await show(i, k);
        const { a, found } = await look(false);
        save(a, "steps", `slide-${no}-${k}.png`);
        early.push({ stop: stops[k], findings: found });
      }
      await show(i);
      const { m, a, found } = await look(true);
      save(a, `slide-${no}.png`);
      if (stops.length > 1) save(a, "steps", `slide-${no}-${stops.length - 1}.png`);
      rp.findings.push(...found, ...(await tool.evaluate((f, e) => QSCheck.stages(f, e), found, early)));
      Object.assign(rp, { chars: m.chars, steps: m.steps, said: m.said });
      // 実際に描かれた字体
      const root = (await cdp.send("DOM.getDocument", { depth: 0 })).root.nodeId;
      for (let r = 0; r < m.runs.length; r++) {
        const want = m.runs[r].family.split(",")[0].trim().replace(/^["']|["']$/g, "");
        if (used.has(want)) continue;
        const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root, selector: `.qs-on [data-qs-run="${r}"]` });
        if (!nodeId) continue;
        const { fonts } = await cdp.send("CSS.getPlatformFontsForNode", { nodeId });
        if (fonts.length) used.set(want, fonts.sort((x, y) => y.glyphCount - x.glyphCount).map((f) => f.familyName));
      }
    }
    for (const p of result.pages) for (const f of p.findings) delete f.ref;
    result.fonts = Object.fromEntries(used);
    if (job.out.pdf) {
      process.stdout.write("@pdf\n");
      await load(documentHtml(pages, taste, decisions, true), "?print");
      await view.evaluate(() => document.querySelectorAll(".qs-page").forEach((p) => QSMotion.apply(p)));      // 字体が入ったあとの場所で、線と丸を引く
      await settle();
      await view.pdf({ path: job.out.pdf, width: "13.333in", height: "7.5in", scale: 2 / 3, printBackground: true, timeout: 180_000 });
      result.outputs.pdf = job.out.pdf;
    }
    for (const u of blocked) result.doc.push({ level: "error", rule: "external-ref", target: "", detail: `描くときに外を読みに行こうとした（断った）: ${u}`, fix: "ファイルを assets/ に置いて参照する" });
    fs.writeFileSync(process.argv[3], JSON.stringify(result));
  }
} finally {
  await browser.close();
}

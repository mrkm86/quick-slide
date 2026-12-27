// 時間の指定と発表の部品を、書き出した deck.html を開いて確かめる（test_motion）
//   node motion_probe.mjs <deck.html>          全部
//   node motion_probe.mjs <deck.html> check    検査の指摘を押した先と、枠の数だけ
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import url from "node:url";
const puppeteer = createRequire(import.meta.url)(path.join(process.env.HTML_SLIDE_NODE_MODULES, "puppeteer-core"));
const file = process.argv[2], u = url.pathToFileURL(file).href, out = { errors: [], asked: [] };
const b = await puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: true, args: ["--no-sandbox", "--mute-audio"] });
const open = async (q = "") => {
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 720 });
  await p.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "no-preference" }]);      // Windows のサーバは「動きを減らす」設定になっている
  p.on("pageerror", (e) => out.errors.push(e.message));
  p.on("request", (r) => { if (!/^(data|file|about|blob):/.test(r.url())) out.asked.push(r.url().slice(0, 100)); });
  await p.goto(u + q);
  await p.evaluate(() => document.fonts.ready);
  return p;
};
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
let p = await open();
if (process.argv[3] === "review") {                         // review の、段ごとの画面
  const at = () => p.evaluate(() => { const s = document.querySelector(".stage"); return [s.querySelector("img").src.split("/").pop().split("?")[0], s.classList.contains("at-step")]; });
  await p.evaluate(() => document.querySelectorAll("button[data-step-src]")[2].click());
  out.shown = [...await at(), await p.evaluate(() => document.querySelectorAll("button[data-step-src]")[2].getAttribute("aria-pressed"))];
  await p.evaluate(() => document.querySelectorAll("button[data-step-src]")[3].click());
  out.back = await at();
  out.wide = await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
  console.log(JSON.stringify(out)); await b.close(); process.exit(0);
}
if (process.argv[3] === "stop") {                           // ページの CSS が段の印で変わる（段 → 各要素の横の位置）。最後は、進めた動きと、戻したあと
  const xs = () => p.evaluate(() => { QSPlayer.pages[QSPlayer.page].getAnimations({ subtree: true }).forEach((a) => a.finish()); return [...QSPlayer.pages[QSPlayer.page].querySelectorAll(".b")].map((e) => new DOMMatrix(getComputedStyle(e).transform).m41); });
  out.xs = [];
  for (const k of [0, 1, 2]) { await p.evaluate((n) => QSPlayer.go(0, n), k); out.xs.push(await xs()); }
  await p.evaluate(() => QSPlayer.go(0, 1)); out.back = await xs();
  out.runs = await p.evaluate(() => { QSPlayer.next(); return QSPlayer.pages[0].getAnimations({ subtree: true }).length > 0; });
  await p.evaluate(() => QSPlayer.go(1, 0)); out.other = await xs();
  console.log(JSON.stringify(out)); await b.close(); process.exit(0);
}
if (process.argv[3] === "tempo") {                          // 動きの長さと、自動再生の段の長さ
  out.moves = await p.evaluate(() => {
    const got = {}, page = QSPlayer.pages[0];
    for (const k of [1, 2, 3, 4]) {
      QSMotion.apply(page, k, { play: true });
      const t = document.getAnimations().map((a) => a.effect.getTiming());
      got[k] = t.map((x) => Math.round(x.duration));
      if (k > 2) got[k + "wait"] = t.map((x) => Math.round(x.delay));
    }
    QSMotion.apply(page, 5, { play: true });
    return got;
  });
  await wait(1500);
  out.counted = await p.evaluate(() => QSPlayer.pages[0].querySelector("[data-count]").textContent === "1,200");
  out.times = await p.evaluate(() => QSStage.times.map((x) => (x.times || x)[0]));
  console.log(JSON.stringify(out)); await b.close(); process.exit(0);
}
if (process.argv[3] === "check") {
  out.went = await p.evaluate(async () => {
    const rep = await QSCheck.show(), rows = [...document.querySelectorAll("aside.qs-check button.row")], said = [];
    for (const r of rows) { r.click(); await new Promise((ok) => setTimeout(ok, 150)); said.push([r.textContent.match(/(\d+) 番目の動きで/)?.[1] ?? (/最初の画面で/.test(r.textContent) ? "0" : ""), location.hash, document.querySelectorAll(".qs-check-marks i").length]); }
    return { said, found: rep.pages.map((q) => q.findings.map((f) => [f.rule, f.stop ?? null, "ref" in f])) };
  });
  out.fly = await p.evaluate(async () => {                  // 行の中の飛ぶ要素: 飛んだときと、再生して戻ったときで、同じ組みになる
    const at = () => [...QSPlayer.pages[1].querySelectorAll("p,span")].map((e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width].map(Math.round).join(); }).join(" ");
    QSPlayer.go(1, 1); const a = at(); QSPlayer.go(1, 0); QSPlayer.next(); QSPlayer.go(1, 0); QSPlayer.go(1, 1); return [a, at()];
  });
  const q = await open("?print");                          // 印刷の並びでも、途中の段の指摘を押すと、そのページがその段の形になる
  out.paper = await q.evaluate(async () => {
    await QSCheck.show();
    const row = [...document.querySelectorAll("aside.qs-check button.row")].find((r) => /2 番目の動きで/.test(r.textContent)) || document.querySelector("aside.qs-check button.row");
    row.click();
    const p = [...document.querySelectorAll(".qs-page")].find((e) => QSMotion.at(e) !== QSMotion.stops(e).length - 1), now = p && QSMotion.at(p), n = p && p.querySelectorAll(".qs-check-marks i").length;
    QSCheck.hide();
    return [now, n, [...document.querySelectorAll(".qs-page")].every((e) => QSMotion.at(e) === QSMotion.stops(e).length - 1)];
  });
  console.log(JSON.stringify(out)); await b.close(); process.exit(0);
}
// 段の見た目は、来た道に依らない: 前から歩く・後ろから戻る・飛ぶ
const look = `(() => { const g = document.querySelector(".qs-page.qs-on"); document.getAnimations().forEach((a) => a.finish());
  return JSON.stringify([...g.querySelectorAll("*")].map((e) => { const s = getComputedStyle(e), r = e.getBoundingClientRect(); return [e.localName, e.getAttribute("d"), s.visibility, s.opacity, s.outlineWidth, s.textDecorationLine, r.x.toFixed(1), r.y.toFixed(1), e.children.length ? "" : e.textContent]; })); })()`;
const total = await p.evaluate(() => QSPlayer.stops(0));
const walk = [], back = [], leap = [];
await p.evaluate(() => QSPlayer.go(0, 0));
for (let i = 0; i < total; i++) { await p.evaluate(() => QSMotion.stop(QSPlayer.pages[0])); walk.push(await p.evaluate(look)); if (i < total - 1) await p.keyboard.press("ArrowRight"); }
for (let i = total - 1; i >= 0; i--) { back.unshift(await p.evaluate(look)); if (i) await p.keyboard.press("ArrowLeft"); }
for (let i = 0; i < total; i++) { const q = await open(`#1.${i}`); leap.push(await q.evaluate(look)); await q.close(); }
out.stops = total;
out.same = walk.map((w, i) => w === back[i] && w === leap[i]);
out.differ = new Set(walk).size;
// 途中で止めても、数字は書いたとおりに戻る。動きは次の段で消える
await p.evaluate(() => QSPlayer.go(1, 0));
await p.keyboard.press("ArrowRight");
await wait(200);
out.counting = await p.evaluate(() => document.querySelector(".qs-on [data-count]").textContent);
await p.keyboard.press("ArrowRight");
out.counted = await p.evaluate(() => document.querySelector(".qs-on [data-count]").textContent);
// 発表の部品
out.player = await p.evaluate(() => !!window.QSStage);
if (out.player) {
  await p.keyboard.press("o");
  out.over = await p.evaluate(() => ({ cards: document.querySelectorAll(".qs-card").length, names: [...document.querySelectorAll(".qs-over button")].every((b) => (b.getAttribute("aria-label") || b.textContent).trim()), at: location.hash }));
  await p.keyboard.press("ArrowRight");
  out.overHeld = (await p.evaluate(() => location.hash)) === out.over.at;
  await p.evaluate(() => document.querySelectorAll(".qs-card")[0].querySelectorAll(".qs-steps button")[2].click());
  out.jumped = await p.evaluate(() => [location.hash, document.querySelector(".qs-over").hidden]);
  await p.keyboard.press("n");
  out.notes = await p.evaluate(() => { const n = document.querySelector(".qs-notes"); return n.hidden ? null : n.textContent; });
  out.buttons = await p.evaluate(() => [...document.querySelectorAll(".qs-dock button")].map((b) => b.textContent));
  await p.keyboard.press("m");
  await p.keyboard.press("ArrowRight");
  await wait(300);
  out.sounds = await p.evaluate(() => QSStage.log.map((x) => x.name));
  await p.evaluate(() => { QSPlayer.go(0, 0); QSStage.play(true); });
  await wait(1500);
  out.auto = await p.evaluate(() => [QSPlayer.stop, QSStage.playing]);
  // 自動再生の途中で検査しても、終わったら続きから進む
  out.held = await p.evaluate(async () => { QSStage.play(false); QSPlayer.go(0, 0); QSStage.play(true); await new Promise((ok) => setTimeout(ok, 380)); await QSCheck.run(); const at = QSPlayer.stop; await new Promise((ok) => setTimeout(ok, 1300)); return [QSStage.playing, QSPlayer.stop, at]; });
  // ボタンを押して焦点が残っても、矢印で送れる
  await p.evaluate(() => { QSStage.play(false); QSPlayer.go(0, 0); });
  await p.mouse.move(300, 300); await p.mouse.move(320, 320);
  await wait(400);
  await (await p.evaluateHandle(() => [...document.querySelectorAll(".qs-dock button")].find((e) => e.textContent === "次へ"))).click();
  out.pressed = [await p.evaluate(() => location.hash)];
  await p.keyboard.press("ArrowRight");
  out.pressed.push(await p.evaluate(() => location.hash));
  // 一覧の縮めた絵にも、隠れているページのグラデーションが出る
  await p.keyboard.press("o");
  const card = (await p.$$(".qs-frame"))[1], shot = await card.screenshot({ encoding: "base64" });
  out.thumb = await p.evaluate(async (d) => { const i = new Image(); i.src = "data:image/png;base64," + d; await i.decode(); const c = document.createElement("canvas"); c.width = i.width; c.height = i.height; const g = c.getContext("2d"); g.drawImage(i, 0, 0); const q = g.getImageData(0, 0, c.width, c.height).data; for (let k = 0; k < q.length; k += 4) if (q[k] > 180 && q[k + 1] < 30 && q[k + 2] < 30) return true; return false; }, shot);
  await p.keyboard.press("o");
}
// 触れる部品は、次へ送らない
await p.evaluate(() => { QSPlayer.go(1, 0); if (window.QSStage) QSStage.play(false); });
out.touch = await p.evaluate(() => { const c = document.querySelector(".qs-on input"), at = location.hash; c.click(); return [c.checked, location.hash === at]; });
// 印刷では、部品が消えて最後の段がそろう
p = await open("?print");
out.print = await p.evaluate(() => ({ guide: !!document.querySelector(".qs-guide,.qs-dock"), wires: document.querySelectorAll(".qs-wires .qs-wire").length, wait: document.querySelectorAll(".qs-wait").length }));
// 開いた画面の上の検査も、段ごとに見る。終わったら元の段に戻る
p = await open("#1.1");
out.live = await p.evaluate(async () => { const r = await QSCheck.run(); return { rules: r.pages.map((q) => q.findings.filter((f) => f.level === "error").map((f) => [f.rule, f.stop ?? null])), at: [QSPlayer.stop, document.querySelector(".qs-on").dataset.qsStop] }; });
// 埋め込みの口
p = await b.newPage();
await p.setContent('<iframe sandbox="allow-scripts" style="width:900px;height:500px"></iframe>');
await p.evaluate((h) => { window.got = []; addEventListener("message", (e) => got.push(e.data)); document.querySelector("iframe").srcdoc = h; }, fs.readFileSync(file, "utf8"));
await wait(900);
const send = (m) => p.evaluate((m) => document.querySelector("iframe").contentWindow.postMessage({ namespace: "motion-slide", version: 1, ...m }, "*"), m);
await send({ type: "command", name: "next" });
await send({ type: "command", name: "goto", index: 99 });
await wait(150);
out.embed = await p.evaluate(() => got.filter((m) => m && m.namespace === "motion-slide").map((m) => [m.type, m.index ?? m.beats]));
console.log(JSON.stringify(out));
await b.close();

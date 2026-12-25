// deck.html を、手元の道具が無い場と同じ形で開き、画面の上の検査を確かめる（test_live）
//   node live_probe.mjs <deck.html> <画像の出力先>
// 小さい窓・サンドボックスの枠（自分の生まれを持たない）・通信なし。
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import url from "node:url";
const puppeteer = createRequire(import.meta.url)(path.join(process.env.HTML_SLIDE_NODE_MODULES, "puppeteer-core"));
const [file, shot] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: true, args: ["--no-sandbox"] });
const out = { asked: [] };
const open = async () => {
  const p = await b.newPage();
  await p.setViewport({ width: 1280, height: 640 });
  p.on("request", (q) => { if (!/^(data|file|about):/.test(q.url())) out.asked.push(q.url().slice(0, 100)); });
  return p;
};
let p = await open();
const u = url.pathToFileURL(file).href;
await p.goto(u + "#2");
out.quiet = await p.evaluate(() => !document.querySelector(".qs-check"));
out.rep = await p.evaluate(() => QSCheck.run());
out.back = await p.evaluate(() => document.querySelector(".qs-page.qs-on").dataset.id + document.querySelectorAll(".qs-wait").length + document.documentElement.className);
await p.goto(u + "?check");
await p.waitForSelector("aside.qs-check");
if (shot) await p.screenshot({ path: shot });
out.rows = await p.evaluate(() => document.querySelectorAll("aside.qs-check button.row").length);
out.marks = await p.evaluate(() => document.querySelectorAll(".qs-check-marks i").length);
await p.evaluate(() => { const e = [...document.querySelectorAll("aside.qs-check button.row")].at(-1); e?.click(); });
await new Promise((ok) => setTimeout(ok, 100));
out.moved = await p.evaluate(() => document.querySelector(".qs-page.qs-on").dataset.id);
await p.keyboard.down("Shift"); await p.keyboard.press("C"); await p.keyboard.up("Shift");
out.closed = await p.evaluate(() => !document.querySelector("aside.qs-check, .qs-check-marks"));
// 検査のあとは、動き・ページ・並び・スクロールが元に戻る。検査中のページ送りは受け付けない
p = await open();
await p.goto(u + "#check");
await p.waitForSelector("aside.qs-check");
out.hash = await p.evaluate(() => { QSCheck.hide(); return location.hash; });
out.held = await p.evaluate(async () => {
  const wait = QSCheck.run();
  dispatchEvent(new KeyboardEvent("keydown", { key: "End" }));
  await wait;
  const a = document.querySelector(".qs-page.qs-on").dataset.id;
  dispatchEvent(new KeyboardEvent("keydown", { key: "End" }));
  const last = document.querySelector(".qs-page.qs-on"), one = last.getAnimations({ subtree: true })[0];
  if (one) { one.pause(); one.currentTime = 10300; }
  await QSCheck.run();
  await new Promise((ok) => setTimeout(ok, 100));
  return { a, b: last.dataset.id, last: last.classList.contains("qs-on"), css: last.getAnimations({ subtree: true }).map((x) => [x.playState, x.currentTime]), svg: [...last.querySelectorAll("svg")].map((s) => !s.animationsPaused() && s.getCurrentTime() < 1000) };
});
p = await open();
await p.goto(u + "?print");
out.print = await p.evaluate(async () => { scrollTo(0, 1500); const y = scrollY, rep = await QSCheck.run(); return { rep, back: scrollY === y && y > 0 && document.documentElement.classList.contains("qs-print") }; });
// サンドボックスの枠の中
await p.goto(u + "?print&check");
await p.waitForSelector("aside.qs-check");
out.printed = await p.evaluate(() => [...document.querySelectorAll(".qs-page")].map((q) => q.querySelectorAll(".qs-check-marks i").length));
p = await open();
await p.setContent('<iframe sandbox="allow-scripts" style="width:900px;height:500px"></iframe>');
await p.evaluate((h) => { document.querySelector("iframe").srcdoc = h; }, fs.readFileSync(file, "utf8"));
await new Promise((ok) => setTimeout(ok, 500));
const f = p.frames().find((x) => x !== p.mainFrame());
await f.waitForSelector(".qs-page.qs-on");
out.boxed = await f.evaluate(() => QSCheck.run());
console.log(JSON.stringify(out));
await b.close();

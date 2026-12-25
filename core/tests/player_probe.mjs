// deck.html を開いて、キーでの送りと ?print を確かめる（test_build.t_player）
import { createRequire } from "node:module";
import path from "node:path";
import url from "node:url";
const puppeteer = createRequire(import.meta.url)(path.join(process.env.HTML_SLIDE_NODE_MODULES, "puppeteer-core"));
const b = await puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: true, args: ["--no-sandbox"] });
const p = await b.newPage();
await p.setViewport({ width: 960, height: 540 });
const u = url.pathToFileURL(process.argv[2]).href;
await p.goto(u);
const state = () => p.evaluate(() => { const g = document.querySelector(".qs-page.qs-on"); return g.dataset.id + [...g.querySelectorAll("[data-step]")].filter((e) => getComputedStyle(e).visibility === "visible").length; });
const seq = [await state()];
for (const k of ["ArrowRight", "ArrowRight", "ArrowRight", "ArrowLeft", "ArrowLeft"]) { await p.keyboard.press(k); seq.push(await state()); }
const scale = await p.evaluate(() => new DOMMatrix(getComputedStyle(document.getElementById("qs-stage")).transform).a);
await p.goto(u + "?print");
const print = await p.evaluate(() => [...document.querySelectorAll(".qs-page")].filter((e) => e.getBoundingClientRect().height === 1080).length);
console.log(JSON.stringify({ seq, scale, print }));
await b.close();

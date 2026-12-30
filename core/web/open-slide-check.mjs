// open-slide の 1 ページ表示を順に開き、撮って測る（docs/adr/0065）。呼ぶのは core/slidecore/open_slide_check.py だけ。
//
//   node open-slide-check.mjs   （標準入力の 1 行目に job の JSON。標準入力が閉じたら、Chrome を閉じて終わる）
//
// 経過は「@@ JSON」の行で 1 つずつ出す: {chrome}（起こした Chrome の PID）・{total} → {page, found} か {page, error} … → {done}。続けられないときは {fatal}。
// puppeteer-core と Chrome の在りかは、呼ぶ側（browser.py）が環境変数で渡す。
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import url from "node:url";

const HERE = path.dirname(url.fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const say = (msg) => new Promise((done) => process.stdout.write(`@@ ${JSON.stringify(msg)}\n`, done));
const oneLine = (e) => String((e && e.message) || e).split("\n")[0].slice(0, 160);

process.stdout.on("error", () => {});       // 親が先に終わっていても、後始末まで進む
const input = readline.createInterface({ input: process.stdin });
const job = JSON.parse(await new Promise((done) => input.once("line", done)));
const inPage = fs.readFileSync(path.join(HERE, "open-slide-check.js"), "utf8");
let puppeteer, browser = null, launching = null, stopping = false, launched = 0;
const chromes = [];       // 起こした Chrome のプロセス（起こし直した分も）

async function launch() {
  if (stopping) throw new Error("中断しました");
  // pipe: この node が落ちたら、Chrome も終わる。プロファイルは起こすたびに分ける（前の Chrome の錠を引き継がない）
  fs.mkdirSync(job.profile, { recursive: true, mode: 0o700 });
  launching = puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: true, pipe: true,
    userDataDir: path.join(job.profile, String(++launched)),
    handleSIGINT: false, handleSIGTERM: false, handleSIGHUP: false, protocolTimeout: job.page_ms,
    args: ["--no-sandbox", "--font-render-hinting=none", "--force-color-profile=srgb", "--disable-lcd-text", "--hide-scrollbars"] });
  browser = await launching;
  chromes.push(browser.process());
  await say({ chrome: browser.process().pid });      // 呼んだ側は、これが終わってからプロファイルを消す
}

/** 起こした Chrome を閉じる。閉じきれなければ強制終了する。 */
async function shut() {
  const b = browser;
  if (!b) return;
  browser = null;
  let timer;
  const late = new Promise((done) => { timer = setTimeout(() => { b.process()?.kill("SIGKILL"); done(); }, 5000); });
  await Promise.race([b.close().catch(() => {}), late]);
  clearTimeout(timer);
}

/** 起こした Chrome のプロセスが全部終わったか（5 秒まで待つ）。 */
async function ended() {
  const gone = chromes.map((p) => new Promise((done) => (p.exitCode !== null || p.signalCode !== null ? done() : p.once("exit", done))));
  return within(5000, Promise.all(gone), "終わりません").then(() => true, () => false);
}

/** 起こしかけの物も待って Chrome を閉じ、終了を確かめてから、この回のプロファイルを消す。 */
async function cleanup() {
  await launching?.catch(() => {});
  await shut();
  if (!(await ended())) return;             // 動いている Chrome の下は消さない。呼ぶ側が知らせる
  try {
    fs.rmSync(job.profile, { recursive: true, force: true, maxRetries: 5 });
  } catch { /* 消せなければ、呼ぶ側がもう一度消し、だめなら知らせる */ }
}

/** 頼まれて、または親が居なくなって、途中で終わる。 */
function abort() {
  if (stopping) return;
  stopping = true;
  cleanup().finally(() => process.exit(1));
}
input.once("close", abort);
for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) process.on(sig, abort);

async function within(ms, promise, why) {
  let timer;
  const late = new Promise((_, no) => { timer = setTimeout(() => no(Object.assign(new Error(why), { late: true })), ms); });
  try {
    return await Promise.race([promise, late]);
  } finally {
    clearTimeout(timer);
  }
}

/** preview を開き、ready か error が出るまで待つ。 */
async function open(tab, no) {
  await tab.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
  try {
    await tab.goto(`${job.base}/s/${job.id}/preview?p=${no}`, { timeout: job.open_ms });
  } catch (e) {
    throw new Error(`画面につながりません（${oneLine(e)}）。open-slide の画面は \`slide.py open-slide\` で開きます`);
  }
  let el;
  try {
    el = await tab.waitForSelector('[data-osd-preview="ready"], [data-osd-preview="error"]', { timeout: job.open_ms });
  } catch {
    throw new Error("ページの表示が時間内に出ません");
  }
  return el.evaluate((node) => {
    const why = document.querySelector("[data-osd-preview-error]");
    return { state: node.getAttribute("data-osd-preview"), page: Number(node.getAttribute("data-osd-preview-page")),
      total: Number(node.getAttribute("data-osd-preview-total")),
      why: (why || node).innerText.split("\n").slice(0, 2).join(" ").trim().slice(0, 160) };
  });
}

/** 開いた 1 ページを撮って測り、指摘の行を返す。 */
async function inspect(tab, no, info, total) {
  if (info.state !== "ready") throw new Error(info.why || "ページの描画に失敗しました");
  if (info.page !== no || info.total !== total) throw new Error(`ページ番号が合いません（${info.page}/${info.total}）`);
  const canvas = await tab.$("[data-osd-canvas]");
  const box = canvas && (await canvas.boundingBox());
  if (!box || [box.x, box.y, box.width, box.height].map(Math.round).join() !== "0,0,1920,1080") throw new Error("描画の枠が 1920×1080 でない");
  await tab.evaluate(inPage);
  await within(job.open_ms, tab.evaluate(() => document.fonts.ready.then(() => true)), "字体の読み込みが終わりません");
  const settle = () => tab.evaluate(() => window.__qsOpenSlide.settle());
  const layout = () => tab.evaluate(() => window.__qsOpenSlide.layout());
  const shoot = async () => Buffer.from(await tab.screenshot({ captureBeyondViewport: false }));

  await settle();
  const before = await layout();
  const shot = await shoot();
  fs.writeFileSync(path.join(job.out, `p${String(no).padStart(2, "0")}.png`), shot);
  const measured = await tab.evaluate((L) => window.__qsOpenSlide.measure(L), job.limits);
  await tab.evaluate(() => window.__qsOpenSlide.hideText());
  await settle();
  const bare = await shoot();
  if ((await layout()) !== before) throw new Error("撮る間に画面が動きました");
  const uri = (png) => `data:image/png;base64,${png.toString("base64")}`;
  const colors = await tab.evaluate((arg) => window.__qsOpenSlide.contrast(arg), { a: uri(shot), b: uri(bare), runs: measured.runs, L: job.limits });
  return [...measured.found, ...colors];
}

async function main() {
  puppeteer = require(path.join(process.env.HTML_SLIDE_NODE_MODULES, "puppeteer-core"));
  await launch();
  let total = null;
  for (let no = 1; no === 1 || no <= total; no++) {
    let tab = null;
    try {
      if (!browser || !browser.connected) await launch();
      const found = await within(job.page_ms, (async () => {
        tab = await browser.newPage();
        const info = await open(tab, no);
        if (total === null) {
          if (!Number.isInteger(info.total) || info.total < 1) {
            throw new Error(info.state === "error" && info.why ? info.why : "ページ数が読めません（open-slide の作りが変わったかもしれません）");
          }
          total = info.total;
          await say({ total });
        }
        return inspect(tab, no, info, total);
      })(), "時間内に測り終わりません");
      await say({ page: no, found });
    } catch (e) {
      if (total === null || stopping) throw e;       // ページ数が分からなければ、次へ進めない
      await say({ page: no, error: oneLine(e) });
      if (e.late) await shut();          // 固まった画面を次のページに持ち越さない
    }
    if (tab && browser) await within(5000, tab.close(), "閉じられません").catch(() => shut());
  }
  await say({ done: true });
}

try {
  await main();
} catch (e) {
  if (!stopping) await say({ fatal: oneLine(e) });
}
if (!stopping) {
  stopping = true;
  await cleanup();
  process.exit(0);
}

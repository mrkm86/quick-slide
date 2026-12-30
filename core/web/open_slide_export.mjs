// 起きている Chrome につなぎ、open-slide の画面の Download のメニューを押して書き出す（docs/adr/0060）。
//
//   node open_slide_export.mjs <job.json>
//
// job: { endpoint, url, timeoutMs, downloads, outputs: [{ format: "pdf"|"pptx"|"image-pptx", path }] }
// Chrome を起こすのも止めるのも呼ぶ側（open_slide_export.py）。puppeteer-core の在りかは環境変数で受け取る。
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { hookSource, ledger, overLimit, uiFont } from './open_slide_fonts.mjs';

const require = createRequire(import.meta.url);
const puppeteer = require(path.join(process.env.HTML_SLIDE_NODE_MODULES, 'puppeteer-core'));
const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const deadline = Date.now() + job.timeoutMs;
const left = () => Math.max(1, deadline - Date.now());
const ITEMS = { pdf: 'Export as PDF', pptx: 'Export as PPTX', 'image-pptx': 'Export as image PPTX' };
const WINDOW = { width: 1600, height: 1000 };          // 狭いと Download が別のメニューにまとまる
const PDF_LIMIT = 55_000;                              // open-slide は afterprint を 60 秒で打ち切る
const FONT_WAIT = 30_000;                              // フォントと CSS の配信元を待つ上限（残り時間の半分まで）
const FONT_LIMIT = 64 * 1024 * 1024;                   // 使うフォントの合計。画像 1 枚ごとに全部を埋め込む

let step = 'Chrome につなぐ';
let current = null;                                    // いまの画面のフォントと CSS の要求
const within = (promise) => {
  let timer;
  return Promise.race([promise, new Promise((_, no) => { timer = setTimeout(() => no(new Error('時間切れ')), left()); })])
    .finally(() => clearTimeout(timer));
};
const press = (page, name, role) => page.locator(`::-p-aria([name="${name}"][role="${role}"])`).setTimeout(left()).click();

async function main() {
  const browser = await within(puppeteer.connect({ browserWSEndpoint: job.endpoint, defaultViewport: WINDOW, protocolTimeout: job.timeoutMs }));
  const cdp = await browser.target().createCDPSession();
  const names = new Map();                             // ダウンロードの GUID → { done, fail }
  let waiting = null;
  cdp.on('Browser.downloadWillBegin', (e) => names.set(e.guid, e.suggestedFilename));
  cdp.on('Browser.downloadProgress', (e) => {
    if (!waiting || e.state === 'inProgress') return;
    if (e.state === 'completed') waiting.done(e.guid);
    else waiting.fail(new Error('ダウンロードが中断された'));
  });

  async function open(images = false) {       // images: 画像化をする 2 形式の画面。フォントの差し替えはここだけに入れる
    const page = await browser.newPage();
    page.setDefaultTimeout(left());
    await page.evaluateOnNewDocument(() => {
      localStorage.setItem('open-slide:locale', 'en');
      window.print = () => {
        window.__qsSavePdf().finally(() => window.dispatchEvent(new Event('afterprint')));
      };
    });
    if (images) await page.evaluateOnNewDocument(hookSource());
    return page;
  }

  // フォントと CSS の要求を見張る。応答しない・取れない配信元と、大きすぎるフォントは、作り始める前に断る
  function watch(page) {
    const seen = ledger();
    const font = (req) => ['font', 'stylesheet'].includes(req.resourceType()) && !req.url().startsWith('data:') && !uiFont(req.url());
    page.on('request', (req) => {
      if (req.isNavigationRequest() && req.frame() === page.mainFrame()) seen.navigated();
      if (font(req)) seen.start(req);
    });
    page.on('requestfailed', (req) => seen.end(req, req.url(), { error: req.failure()?.errorText }));
    page.on('requestfinished', async (req) => {
      if (!seen.pending.has(req)) return;
      const res = req.response();
      let size = 0;
      if (res && res.status() < 400 && req.resourceType() === 'font') {
        size = Number(res.headers()['content-length']) || 0;     // 大きい応答は buffer() が中身を持っていない
        if (!size) {
          try {
            size = (await res.buffer()).length;
          } catch { /* 画面が読み直された */ }
        }
      }
      seen.end(req, req.url(), { status: res?.status(), size });
    });
    return seen;
  }

  const named = (failed) => [...failed].slice(0, 3).map(([url, why]) => `${url}（${why}）`).join('・');
  const refuse = (why) => {
    const images = job.outputs.filter((o) => o.format !== 'pdf').map((o) => o.format);
    throw new Error(`${why}。${images.join('・')} は出せない（何も書き出していない）。代わりの手: --format pdf、またはデッキからこのフォントを外す`);
  };

  // 準備の画面を開き、落ち着くまで待つ。Vite の依存のまとめ直しと画面の読み直し、フォントと CSS の読み込み。
  // 返らない要求があるので上限を付ける。過ぎたら先へ進み、何が返らないかは seen に残る。
  // 読み直しは Chrome の側の networkidle0 で待つ（puppeteer の waitForNetworkIdle は、捨てられた要求を数え続ける）
  async function settle(page, seen) {
    const until = Date.now() + Math.min(FONT_WAIT, left() / 2);
    try {
      await page.goto(job.url, { waitUntil: 'networkidle0', timeout: Math.max(1, until - Date.now()) });
    } catch (e) {
      if (e.name !== 'TimeoutError') throw e;
    }
    let quiet = 0;
    while (quiet < 5 && Date.now() < until) {
      const busy = seen.pending.size || await page.evaluate(() => document.fonts.status !== 'loaded');
      quiet = busy ? 0 : quiet + 1;
      await new Promise((ok) => setTimeout(ok, 100));
    }
    return quiet >= 5;
  }

  async function checkFonts(page, seen, settled) {
    if (seen.failed.size) refuse(`フォントか CSS を取れない: ${named(seen.failed)}`);
    // 要求が全部返っていて document.fonts だけが終わらないのは、大きなフォントを読んでいる最中。断らない
    if (!settled && seen.pending.size) {
      refuse(`フォントの配信元が応答しない: ${[...seen.pending].map((req) => req.url()).slice(0, 3).join('・')}`);
    }
    const broken = await page.evaluate(() => [...document.fonts].filter((f) => f.status === 'error' && !/Geist Variable/.test(f.family)).map((f) => f.family));
    if (broken.length) refuse(`フォントを読み込めない: ${[...new Set(broken)].join('・')}`);
    const big = overLimit(seen.sizes, FONT_LIMIT);
    if (big) refuse(big);
  }

  // 初回は Vite が依存をまとめ直して画面を読み直すことがある。押す前に 1 度開いておく
  step = 'デッキの画面を開く';
  const warm = await open();
  await warm.exposeFunction('__qsSavePdf', () => {});
  const seen = watch(warm);
  current = seen;
  const settled = await settle(warm, seen);
  let blocked = [];                                    // 返らないフォントと CSS。PDF だけのときは、切って代わりの書体で出す
  if (job.outputs.some((o) => o.format !== 'pdf')) await checkFonts(warm, seen, settled);
  else {
    blocked = [...seen.failed.keys(), ...[...seen.pending].map((req) => req.url())];
    if (blocked.length) process.stdout.write(`警告: 取れないフォントか CSS があるので、PDF は代わりの書体になりうる: ${blocked.slice(0, 3).join('・')}\n`);
  }
  // 返らないフォントがある画面はボタンが長く出ない。切って書き出すときは待たない
  if (!blocked.length) await warm.locator('::-p-aria([name="Download"][role="button"])').setTimeout(left()).wait();
  await warm.close();

  for (const { format, path: out } of job.outputs) {
    step = `${ITEMS[format]} の書き出し`;
    const page = await open(format !== 'pdf');
    current = watch(page);
    if (blocked.length) {
      const net = await page.createCDPSession();
      await net.send('Network.enable');
      await net.send('Network.setBlockedURLs', { urls: blocked });
    }
    let saved;
    let failed;
    const printed = new Promise((ok, no) => { saved = ok; failed = no; });
    printed.catch(() => {});
    await page.exposeFunction('__qsSavePdf', async () => {
      try {
        await page.pdf({ path: out, preferCSSPageSize: true, printBackground: true, timeout: Math.min(left(), PDF_LIMIT) });
        saved();
      } catch (e) {
        failed(e);
      }
    });
    let download = null;
    if (format !== 'pdf') {
      const dir = path.join(job.downloads, format);
      fs.mkdirSync(dir, { recursive: true });
      await cdp.send('Browser.setDownloadBehavior', { behavior: 'allowAndName', downloadPath: dir, eventsEnabled: true });
      download = new Promise((done, fail) => { waiting = { done: (guid) => done(path.join(dir, guid)), fail }; });
      download.catch(() => {});
    }
    await page.goto(job.url, { waitUntil: 'load', timeout: left() });
    await press(page, 'Download', 'button');
    await press(page, ITEMS[format], 'menuitem');
    if (download) {
      fs.copyFileSync(await within(download), out);
      waiting = null;
    } else {
      await within(printed);
    }
    if (format !== 'pdf') {
      const problems = await within(page.evaluate(() => window.__qsFontCheck?.() ?? []));
      if (problems.length) throw new Error(problems[0]);
      // 準備の画面に出なかったページのフォント: 取れなかったもの・足すと上限を超えるもの。ここで失敗させれば公開されない
      if (current.failed.size) refuse(`フォントか CSS を取れない: ${named(current.failed)}`);
      const big = overLimit(new Map([...seen.sizes, ...current.sizes]), FONT_LIMIT);
      if (big) refuse(big);
    }
    if (!fs.statSync(out).size) throw new Error('書き出した中身が空');
    await page.close();
    process.stdout.write(`書き出した: ${format}\n`);
  }
  await within(browser.close());
}

try {
  await main();
  process.exit(0);
} catch (e) {
  const late = Date.now() >= deadline - 50 ? '（時間切れ。--timeout で延ばせる）' : '';
  const urls = [...(current?.pending ?? [])].map((req) => req.url()).slice(0, 3);
  const waited = late && urls.length ? `（待っていた: ${urls.join('・')}）` : '';
  process.stderr.write(`${step}で失敗した${late}${waited}: ${String(e?.message ?? e).split('\n')[0]}\n`);
  process.exit(1);
}

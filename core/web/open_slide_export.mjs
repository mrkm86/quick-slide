// 起きている Chrome につなぎ、open-slide の画面の Download のメニューを押して書き出す（docs/adr/0064）。
//
//   node open_slide_export.mjs <job.json>
//
// job: { endpoint, url, timeoutMs, downloads, outputs: [{ format: "pdf"|"pptx"|"image-pptx", path }] }
// Chrome を起こすのも止めるのも呼ぶ側（open_slide_export.py）。puppeteer-core の在りかは環境変数で受け取る。
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const puppeteer = require(path.join(process.env.HTML_SLIDE_NODE_MODULES, 'puppeteer-core'));
const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const deadline = Date.now() + job.timeoutMs;
const left = () => Math.max(1, deadline - Date.now());
const ITEMS = { pdf: 'Export as PDF', pptx: 'Export as PPTX', 'image-pptx': 'Export as image PPTX' };
const WINDOW = { width: 1600, height: 1000 };          // 狭いと Download が別のメニューにまとまる
const PDF_LIMIT = 55_000;                              // open-slide は afterprint を 60 秒で打ち切る

let step = 'Chrome につなぐ';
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

  async function open() {
    const page = await browser.newPage();
    page.setDefaultTimeout(left());
    await page.evaluateOnNewDocument(() => {
      localStorage.setItem('open-slide:locale', 'en');
      window.print = () => {
        window.__qsSavePdf().finally(() => window.dispatchEvent(new Event('afterprint')));
      };
    });
    return page;
  }

  // 初回は Vite が依存をまとめ直して画面を読み直すことがある。押す前に 1 度開いておく
  step = 'デッキの画面を開く';
  const warm = await open();
  await warm.exposeFunction('__qsSavePdf', () => {});
  await warm.goto(job.url, { waitUntil: 'networkidle0', timeout: left() });
  await warm.locator('::-p-aria([name="Download"][role="button"])').setTimeout(left()).wait();
  await warm.close();

  for (const { format, path: out } of job.outputs) {
    step = `${ITEMS[format]} の書き出し`;
    const page = await open();
    let saved;
    let failed;
    const printed = new Promise((ok, no) => { saved = ok; failed = no; });
    printed.catch(() => {});
    await page.exposeFunction('__qsSavePdf', async () => {
      const limit = Math.min(left(), PDF_LIMIT);
      try {
        await page.pdf({ path: out, preferCSSPageSize: true, printBackground: true, timeout: limit });
        saved();
      } catch (e) {
        // 55 秒の上限で切れたときは、--timeout を延ばしても変わらないと分かる文にする
        failed(e.name === 'TimeoutError' && limit === PDF_LIMIT
          ? new Error(`PDF の生成が上限の ${PDF_LIMIT / 1000} 秒を超えた（--timeout を延ばしても変わらない）`) : e);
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
  const late = Date.now() >= deadline - 50 ? '（時間切れ。--timeout で延ばせる。Web フォントを使うデッキは、フォントの埋め込みに時間がかかることがある）' : '';
  process.stderr.write(`${step}で失敗した${late}: ${String(e?.message ?? e).split('\n')[0]}\n`);
  process.exit(1);
}

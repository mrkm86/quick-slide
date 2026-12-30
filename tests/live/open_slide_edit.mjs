// 試験の中の「人の操作」: open-slide の画面で、2 ページ目のノートを書き換え、そのページを 4 番目へドラッグする。
//
//   node open_slide_edit.mjs <デッキの画面の URL> <index.tsx> <新しいノート>
//
// ソースは直接書き換えない。puppeteer-core と Chrome の在りかは環境変数で受け取る。
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const puppeteer = require(path.join(process.env.HTML_SLIDE_NODE_MODULES, 'puppeteer-core'));
const [url, index, note] = process.argv.slice(2);
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const until = async (what, probe) => {
  for (const end = Date.now() + 30_000; Date.now() < end; await sleep(200)) if (await probe()) return;
  throw new Error(`待ちきれない: ${what}`);
};
const order = () => fs.readFileSync(index, 'utf8').split('export default [')[1].split(']')[0].match(/\w+/g).join(',');

const browser = await puppeteer.launch({
  executablePath: process.env.HTML_SLIDE_CHROME, headless: true, args: ['--no-sandbox'],
  defaultViewport: { width: 1600, height: 1000 },
});
try {
  const page = await browser.newPage();
  await page.evaluateOnNewDocument(() => localStorage.setItem('open-slide:locale', 'en'));
  await page.goto(url, { waitUntil: 'networkidle0', timeout: 60_000 });
  const thumb = (n) => page.locator(`::-p-aria([name="Go to page ${n}"][role="button"])`).setTimeout(30_000);
  await thumb(2).click();

  if (!(await page.$('[data-notes-drawer] textarea'))) await page.click('[data-notes-drawer] > button');
  const box = await page.waitForSelector('[data-notes-drawer] textarea', { visible: true });
  await sleep(500);
  await box.click();
  await box.evaluate((e) => e.select());
  await page.keyboard.type(note);
  await box.evaluate((e) => e.blur());
  await until('Saved の表示', () => page.$eval('[data-notes-drawer] > button', (e) => e.textContent.includes('Saved')));
  await until('ノートがファイルに入る', () => fs.readFileSync(index, 'utf8').includes(note));

  const before = order();
  const at = async (n) => (await (await thumb(n).waitHandle()).boundingBox());
  const from = await at(2);
  const to = await at(4);
  const mid = (b) => [b.x + b.width / 2, b.y + b.height / 2];
  await page.mouse.move(...mid(from));
  await page.mouse.down();
  const [x, y] = mid(to);
  await page.mouse.move(x + (to.x > from.x ? 8 : 0), y + (to.y > from.y ? 8 : 0), { steps: 30 });
  await sleep(500);
  await page.mouse.up();
  await until('並びがファイルに入る', () => order() !== before);
  console.log(`before=${before} after=${order()}`);
} finally {
  await browser.close();
}

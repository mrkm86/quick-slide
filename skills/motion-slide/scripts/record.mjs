// 自動再生を、仮想の時計で 1 コマずつ撮って動画にする（motion_slide.py video が呼ぶ）。
//   node record.mjs <job.json> <result.json>
// job: {html, video, wav, fps, crf, page, stop, seconds, sound, times}。times なら時刻表だけを返して、撮らない。
// 時計（vclock.js）をページより先に差し込むので、資料を変えずにコマ落ちなく撮れる。音は、鳴らした記録から同じ音を作り直して 1 本にする。
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import url from "node:url";

const puppeteer = createRequire(import.meta.url)(path.join(process.env.HTML_SLIDE_NODE_MODULES, "puppeteer-core"));
const HERE = path.dirname(url.fileURLToPath(import.meta.url));
const job = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const done = (r) => fs.writeFileSync(process.argv[3], JSON.stringify(r));
const browser = await puppeteer.launch({ executablePath: process.env.HTML_SLIDE_CHROME, headless: true, protocolTimeout: 300_000, args: ["--no-sandbox", "--mute-audio", "--force-color-profile=srgb", "--hide-scrollbars"] });
try {
  const p = await browser.newPage();
  await p.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
  await p.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "no-preference" }]);      // 撮る機械が「動きを減らす」設定でも、動画には動きを入れる
  await p.evaluateOnNewDocument(fs.readFileSync(path.join(HERE, "vclock.js"), "utf8"));
  await p.goto(url.pathToFileURL(job.html).href, { waitUntil: "load" });
  await p.evaluate(async () => { await document.fonts.ready; __vt.advance(1000); });
  const times = await p.evaluate(() => window.QSStage ? QSStage.times.map((t, i) => ({ title: QSPlayer.pages[i].getAttribute("aria-label"), times: t })) : null);
  if (!times) done({ error: "自動再生の部品が入っていない資料（motion のページが無い）" });
  else if (job.times) done({ times });
  else if (!times[job.page]?.times[job.stop]) done({ error: `--from が資料の外（${times.length} 枚）` });
  else {
    const before = times.slice(0, job.page).reduce((a, x) => a + x.times.reduce((p, q) => p + q, 0), 0) + times[job.page].times.slice(0, job.stop).reduce((p, q) => p + q, 0);
    const total = times.reduce((a, x) => a + x.times.reduce((p, q) => p + q, 0), 0), seconds = job.seconds || (total - before) / 1000 + 1.5;
    await p.addStyleTag({ content: ".qs-dock,.qs-notes{display:none!important}*{cursor:none!important}" });
    await p.evaluate((q) => { if (q.sound === false) QSStage.sound(false); QSPlayer.go(q.page, q.stop, true); QSStage.log.length = 0; }, job);
    const t0 = await p.evaluate(() => { const t = __vt.now; QSStage.play(true, true); return t; });
    const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(job.fps), "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", String(job.crf), "-preset", "medium", job.video], { stdio: ["pipe", "inherit", "inherit"] });
    const ended = new Promise((ok, no) => { ff.on("close", (c) => (c ? no(new Error(`ffmpeg が ${c} で終わった`)) : ok())); ff.on("error", no); });
    ended.catch(() => {});
    ff.stdin.on("error", () => {});
    const cdp = await p.createCDPSession(), n = Math.max(1, Math.round(seconds * job.fps));
    for (let i = 0; i < n; i++) {
      const { data } = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 92 });
      if (!ff.stdin.write(Buffer.from(data, "base64"))) await Promise.race([new Promise((ok) => ff.stdin.once("drain", ok)), ended]);
      await p.evaluate((ms) => __vt.advance(ms), 1000 / job.fps);
      if (i && i % (job.fps * 30) === 0) console.log(`  ${i / job.fps} / ${Math.round(seconds)} 秒`);      // stdout は進みだけ（video.py が stderr へ直接流す）
    }
    ff.stdin.end();
    await ended;
    const log = (await p.evaluate(() => QSStage.log)).map((x) => ({ name: x.name, t: x.t - t0 })).filter((x) => x.t >= 0);
    if (log.length) {                                       // 音は本物の時計で作る（仮想の時計のページの外）
      const q = await browser.newPage();
      await q.goto(url.pathToFileURL(job.html).href, { waitUntil: "load" });
      const pcm = Buffer.from(await q.evaluate((l, s) => QSStage.mix(l, s), log, seconds), "base64"), head = Buffer.alloc(44);
      head.write("RIFF", 0); head.writeUInt32LE(36 + pcm.length, 4); head.write("WAVEfmt ", 8); head.writeUInt32LE(16, 16); head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22);
      head.writeUInt32LE(44100, 24); head.writeUInt32LE(88200, 28); head.writeUInt16LE(2, 32); head.writeUInt16LE(16, 34); head.write("data", 36); head.writeUInt32LE(pcm.length, 40);
      fs.writeFileSync(job.wav, Buffer.concat([head, pcm]));
    }
    done({ frames: n, seconds, start: before / 1000, sounds: log.length });
  }
} finally {
  await browser.close();
}

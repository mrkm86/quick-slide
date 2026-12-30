// 試験用（NODE_OPTIONS=--require で差す）。puppeteer の起こし方は変えない。
//   QS_TEST_HOLD=<ファイル>   最初の newPage の前にそのファイルを作って 30 秒止まる（その間に外から止める）
//   QS_TEST_FAULT=goto-timeout  goto の制限値だけを 1ms にする（puppeteer の本物の TimeoutError）
//   QS_TEST_FAULT=pdf-path      page.pdf の出力先を無いフォルダにする（本物の書き込みの失敗）
const M = require('module');
const fs = require('fs');
const { QS_TEST_HOLD: HOLD, QS_TEST_FAULT: FAULT } = process.env;
const orig = M._load;
let held = false, wrapped;
function browser(b) {
  const newPage = b.newPage.bind(b);
  b.newPage = async (...a) => {
    if (HOLD && !held) {
      held = true;
      fs.writeFileSync(HOLD, String(process.pid));
      await new Promise((ok) => setTimeout(ok, 30000));
    }
    const p = await newPage(...a);
    if (FAULT === 'goto-timeout') { const goto = p.goto.bind(p); p.goto = (u, o) => goto(u, { ...o, timeout: 1 }); }
    if (FAULT === 'pdf-path') { const pdf = p.pdf.bind(p); p.pdf = (o) => pdf({ ...o, path: `${o.path}.d/none/x.pdf` }); }
    return p;
  };
  return b;
}
M._load = function (request, ...rest) {
  const x = orig.call(this, request, ...rest);
  if (!String(request).endsWith('puppeteer-core')) return x;
  if (!wrapped) {
    wrapped = { ...x };      // ESM の名前空間は書き換えられないので、写しに差し替える
    for (const name of ['launch', 'connect']) wrapped[name] = async (...a) => browser(await x[name](...a));
  }
  return wrapped;
};

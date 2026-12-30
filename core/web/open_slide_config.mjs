// 写した作業場所の open-slide.config.ts を Vite の読み方で読み、置き場の 3 つを JSON で書く。
//
//   node open_slide_config.mjs <@open-slide/core の package.json> <作業場所> <結果.json>
//
// open-slide の dev が起動で読むのと同じ読み方（loadConfigFromFile）。関数の形の設定も、ここで呼ばれる。
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [core, root, out] = process.argv.slice(2);
try {
  const vite = await import(pathToFileURL(createRequire(core).resolve('vite')).href);
  const got = await vite.loadConfigFromFile({ command: 'serve', mode: 'development' }, path.join(root, 'open-slide.config.ts'), root, 'silent');
  const config = got?.config ?? {};
  fs.writeFileSync(out, JSON.stringify({
    slidesDir: config.slidesDir ?? 'slides',
    themesDir: config.themesDir ?? 'themes',
    assetsDir: config.assetsDir ?? 'assets',
  }));
} catch (e) {
  process.stderr.write(`${String(e?.message ?? e).split('\n').slice(0, 5).join('\n')}\n`);
  process.exit(1);
}
process.exit(0);

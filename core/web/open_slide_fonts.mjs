// open-slide の画像化（html-to-image）に渡るフォントの CSS を、画面が実際に読み込んだ面だけに減らす（docs/adr/0060）。
//
// html-to-image は、@import や別の場所の <link> の CSS を見つけると、中の url() を使う使わないに関係なく全部取って
// data URL にし、画面の stylesheet に足す。呼ぶたびに・@import の数だけ積み上がるので、細かく分かれた日本語の Web
// フォントでは終わらない。そこで、その CSS を取りに来た fetch に空を返し、代わりに document.fonts が読み込んだ面だけを、
// 専用の stylesheet に 1 度だけ足す。画面の表示に使う CSS と要求には触らない。
//
// 関数はどれも、自分と下の名前だけで動く（hookSource() が文字にして画面へ渡す）。

/** CSS の中の @font-face。url() は base から解決する。 */
export function parseFaces(css, base) {
  const faces = [];
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, '');
  for (const [, body] of plain.matchAll(/@font-face\s*\{([^}]*)\}/gi)) {
    const got = {};
    for (const [, name, value] of body.matchAll(/([a-z-]+)\s*:\s*((?:url\([^)]*\)|"[^"]*"|'[^']*'|[^;"'])*)/gi)) {
      got[name.toLowerCase()] = value.trim();
    }
    if (!got['font-family'] || !got.src) continue;
    const urls = [];
    const src = got.src.replace(/url\(\s*(["']?)([^"')]+)\1\s*\)/g, (all, _, url) => {
      if (url.startsWith('data:')) return all;
      const full = new URL(url, base).href;
      urls.push(full);
      return `url("${full}")`;
    });
    faces.push({
      family: got['font-family'], weight: got['font-weight'], style: got['font-style'], range: got['unicode-range'],
      body: Object.entries({ ...got, src }).map(([k, v]) => `${k}:${v}`).join(';'), urls,
    });
  }
  return faces;
}

/** 同じ面かを比べる鍵。CSS の書き方と FontFace の値（"U+0-FF" など）の揺れをそろえる。 */
export function faceKey({ family, weight, style, range, unicodeRange }) {
  const word = { normal: '400', bold: '700' };
  const ranges = String(range ?? unicodeRange ?? 'U+0-10FFFF').split(',').map((part) => {
    const [from, to] = part.trim().replace(/^u\+/i, '').split('-');
    return `${parseInt(from.replace(/\?/g, '0'), 16)}-${parseInt(to ?? from.replace(/\?/g, 'f'), 16)}`;
  });
  return [
    String(family).trim().replace(/^["']|["']$/g, '').toLowerCase(),
    String(weight || 'normal').trim().split(/\s+/).map((w) => word[w] ?? w).join(' '),
    String(style || 'normal').trim(),
    ranges.join(','),
  ].join('|');
}

/** faces のうち、used（読み込んだ面の鍵）にあるもの。 */
export function pickFaces(faces, used) {
  return faces.filter((face) => used.has(faceKey(face)));
}

/**
 * 同じ中身の面のうち、文字にして返す 1 つ（代表）かを答える関数を返す。何度聞いても答えは同じ。
 * 代表が画面から外れていたら（alive が false）、聞かれた側が次の代表になる。
 */
export function firstOnly(alive) {
  const first = new Map();
  return (key, rule) => {
    const held = first.get(key);
    if (held && held !== rule && alive(held)) return false;
    first.set(key, rule);
    return true;
  };
}

/**
 * @font-face の cssText を読むのは、html-to-image の埋め込み。使っていない面と、ページごとの <style> が持つ同じ面の
 * 2 つ目からは空を返す。画面の表示は変わらない。
 */
function thinRuleText(loadedKeys, skipped) {
  const real = Object.getOwnPropertyDescriptor(CSSRule.prototype, 'cssText').get;
  const isFirst = firstOnly((rule) => !!rule.parentStyleSheet?.ownerNode?.isConnected);
  let used = null;                         // 規則を続けて読む間だけ覚える
  Object.defineProperty(CSSFontFaceRule.prototype, 'cssText', {
    configurable: true,
    get() {
      if (!used) {
        used = loadedKeys();
        queueMicrotask(() => { used = null; });
      }
      const get = (name) => this.style.getPropertyValue(name);
      const key = faceKey({ family: get('font-family'), weight: get('font-weight'), style: get('font-style'), range: get('unicode-range') || undefined });
      if (!used.has(key)) {
        skipped.add(key);                  // この回の画像には入らない。あとで読み込まれたら、書き出しを失敗にする
        return '';
      }
      return isFirst(`${key}|${get('src')}`, this) ? real.call(this) : '';
    },
  });
}

/**
 * 大きなフォントを埋め込んだ SVG は、decode() が終わっても中のフォントを読み終えておらず、最初の drawImage で字が抜ける。
 * 初めて見るフォントの組のときだけ、下描きしてから待つ。
 */
function settleSvgFonts(onImage) {
  const real = HTMLImageElement.prototype.decode;
  const ready = new Map();                 // 埋め込んだ @font-face の量 → 待ちの約束
  HTMLImageElement.prototype.decode = async function decode() {
    await real.call(this);
    if (!this.src.startsWith('data:image/svg')) return;
    onImage();
    const size = (this.src.match(/%40font-face[\s\S]*?%7D/g) ?? []).reduce((sum, face) => sum + face.length, 0);
    if (!size) return;
    if (!ready.has(size)) {
      document.createElement('canvas').getContext('2d').drawImage(this, 0, 0, 1, 1);
      ready.set(size, new Promise((ok) => setTimeout(ok, 500 + size / 20_000)));
    }
    await ready.get(size);
  };
}

/** 使うフォント（URL → バイト数）の合計が上限を超えるときは、その説明。超えなければ null。 */
export function overLimit(sizes, limit) {
  const total = [...sizes.values()].reduce((a, b) => a + b, 0);
  if (total <= limit) return null;
  const mb = (n) => Math.round(n / 1048576);
  const [url, size] = [...sizes].sort((a, b) => b[1] - a[1])[0];
  return `使うフォントが合計 ${mb(total)} MB で、上限の ${mb(limit)} MB を超える（最大は ${url} の ${mb(size)} MB）`;
}

/** open-slide の画面（UI）が自分で使う書体。デッキの字ではないので、取れなくても断らない。 */
export const uiFont = (url) => /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/.*\/@fontsource-variable\/geist\//.test(url);

/**
 * 1 つの画面の、フォントと CSS の要求の帳簿。failed は URL → 理由、sizes は URL → バイト数。
 * 画面が読み直されたら全部捨て（前の要求は終わりが届かない）、あとで成功した URL は failed から外す。
 */
export function ledger() {
  const pending = new Set();
  const failed = new Map();
  const sizes = new Map();
  return {
    pending, failed, sizes,
    navigated() {
      pending.clear();
      failed.clear();
      sizes.clear();
    },
    start(req) { pending.add(req); },
    end(req, url, { error, status, size } = {}) {
      if (!pending.delete(req)) return;
      if (error === 'net::ERR_ABORTED') return;
      if (error || status >= 400) failed.set(url, error ?? status);
      else {
        failed.delete(url);
        if (size) sizes.set(url, size);
      }
    },
  };
}

/**
 * 読み込んだ面の鍵のうち、対象の CSS の書体なのに埋め込んでいないもの。
 * targets は対象の CSS の書体名、embedded は足した面の鍵、local は画面の側で読める @font-face の鍵（そのまま埋め込まれる）。
 */
export function missingFaces(used, targets, embedded, local) {
  return [...used].filter((key) => targets.has(key.split('|')[0]) && !embedded.has(key) && !local.has(key));
}

/** 画面の側。新しい文書ごとに、ほかのスクリプトより先に動く。 */
function installFontHook() {
  // stylesheet に規則を足した直後は、読み込み済みの面も一時的に loaded でなくなる。一度でも読み込まれた面を覚えておく
  const everLoaded = new Set();
  const loadedKeys = () => {
    for (const face of document.fonts) if (face.status === 'loaded') everLoaded.add(faceKey(face));
    return everLoaded;
  };
  document.fonts.addEventListener('loadingdone', loadedKeys);
  const skipped = new Set();           // まだ読み込まれていないので、埋め込みから外した面の鍵
  thinRuleText(loadedKeys, skipped);
  // 画像を作る時点でまだ読み込み中の面は、その画像に入っていない。画像化の器は終わると捨てられ、面も document.fonts から
  // 消えるので、書き出しの終わりに調べるだけでは気づけない
  const lost = new Set();
  settleSvgFonts(() => {
    const used = loadedKeys();
    for (const face of document.fonts) {
      if (face.status !== 'loading') continue;
      const key = faceKey(face);
      if (!used.has(key) && !embedded.has(key)) lost.add(key);
    }
  });
  const real = window.fetch.bind(window);
  const problems = [];                 // 画像に字が入らない恐れ。html-to-image は失敗を握りつぶすので、書き出し役が読む
  const added = new Map();             // 足した面 → 終わりの約束
  const fetched = new Map();           // CSS の URL → 文
  const targets = new Set();           // 代わりに空を返した CSS にある書体名
  const embedded = new Set();          // 足した面の鍵
  let own = null;

  const ownSheet = () => {
    if (!own) {
      own = document.createElement('style');
      own.setAttribute('data-qs-fonts', '');
      (document.head || document.documentElement).appendChild(own);
    }
    return own.sheet;
  };
  document.addEventListener('DOMContentLoaded', ownSheet);      // html-to-image が stylesheet を並べる前に置く

  const imported = () => {
    const urls = new Set();
    const walk = (sheet) => {
      let rules;
      try {
        rules = sheet.cssRules;
      } catch {
        if (sheet.href) urls.add(sheet.href);                 // 読めない <link>。html-to-image はこれを取りに来る
        return;
      }
      for (const rule of rules) if (rule.type === CSSRule.IMPORT_RULE) urls.add(new URL(rule.href, document.baseURI).href);
    };
    for (const sheet of document.styleSheets) walk(sheet);
    return urls;
  };

  const get = async (url) => {
    const res = await real(url, { signal: AbortSignal.timeout(20_000) });
    if (!res.ok) throw new Error(`${res.status} ${url}`);
    return res;
  };
  const text = (url) => {
    if (!fetched.has(url)) fetched.set(url, get(url).then((r) => r.text()));
    return fetched.get(url);
  };
  const facesOf = async (url, seen = new Set()) => {
    if (seen.has(url)) return [];
    seen.add(url);
    const css = await text(url);
    const faces = parseFaces(css, url);
    for (const [, , next] of css.matchAll(/@import\s+(?:url\(\s*)?(["']?)([^"')\s;]+)\1/gi)) {
      faces.push(...(await facesOf(new URL(next, url).href, seen)));
    }
    return faces;
  };
  const dataUrl = async (url) => {
    const blob = await (await get(url)).blob();
    return new Promise((ok, no) => {
      const reader = new FileReader();
      reader.onload = () => ok(reader.result);
      reader.onerror = () => no(reader.error);
      reader.readAsDataURL(blob);
    });
  };
  const add = async (face) => {
    let body = face.body;
    for (const url of face.urls) body = body.replace(`url("${url}")`, `url("${await dataUrl(url)}")`);
    const sheet = ownSheet();
    sheet.insertRule(`@font-face{${body}}`, sheet.cssRules.length);
  };

  // html-to-image が CSS を取りに来た呼び出しか。同じ URL でも、デッキ自身の fetch はそのまま通す
  const fromImager = () => /^\s*at (?:async )?fetchCSS \(.*html-to-image/m.test(String(new Error().stack));

  const localKeys = () => {
    const keys = new Set();
    for (const sheet of document.styleSheets) {
      if (sheet === own?.sheet) continue;
      let rules;
      try {
        rules = sheet.cssRules;
      } catch {
        continue;
      }
      for (const rule of rules) {
        if (rule.type !== CSSRule.FONT_FACE_RULE) continue;
        const get = (name) => rule.style.getPropertyValue(name);
        keys.add(faceKey({ family: get('font-family'), weight: get('font-weight'), style: get('font-style'), range: get('unicode-range') || undefined }));
      }
    }
    return keys;
  };

  // 書き出しの終わりに呼ばれる。あとから読み込まれた面は画像に入っていないので、ここで足さずに問題にする
  window.__qsFontCheck = async () => {
    await document.fonts.ready;
    const used = loadedKeys();
    // 画面の側に書かれた面（<style> の @font-face）は、外したあとで読み込まれたもの
    const late = [...skipped].filter((key) => used.has(key) && !targets.has(key.split('|')[0]) && !key.startsWith('geist variable|'));
    const loading = [...lost].filter((key) => !key.startsWith('geist variable|'));
    const missing = [...new Set([...missingFaces(used, targets, embedded, localKeys()), ...late, ...loading])];
    if (!missing.length) return problems;
    const named = missing.slice(0, 3).map((key) => key.split('|').slice(0, 2).join(' '));
    return [...problems, `画像に埋め込んでいない書体の面がある（画像にし始めたあとで読み込まれた）: ${named.join('・')}`];
  };

  window.fetch = async (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input.url ?? String(input), document.baseURI).href;
    if (!fromImager() || !imported().has(url)) return real(input, init);
    try {
      await document.fonts.ready;                             // 画像化の前に、全ページは置かれている
      const faces = await facesOf(url);
      const broken = [...document.fonts].filter((f) => f.status === 'error' && !/Geist Variable/.test(f.family)).map((f) => f.family);
      if (broken.length) problems.push(`フォントを読み込めていない: ${[...new Set(broken)].join('・')}（${url}）`);
      const used = loadedKeys();
      const picked = pickFaces(faces, used);
      for (const face of faces) targets.add(faceKey(face).split('|')[0]);
      for (const face of picked) embedded.add(faceKey(face));
      await Promise.all(picked.map((face) => {
        const key = `${faceKey(face)}|${face.urls.join(' ')}`;
        if (!added.has(key)) added.set(key, add(face));
        return added.get(key);
      }));
    } catch (e) {
      problems.push(`フォントを取れない: ${String(e?.message ?? e)}（${url}）`);
    }
    return new Response('', { headers: { 'content-type': 'text/css' } });
  };
}

/** evaluateOnNewDocument に渡す文。 */
export const hookSource = () => `${[parseFaces, faceKey, pickFaces, firstOnly, thinRuleText, settleSvgFonts, missingFaces, installFontHook].join('\n')}\ninstallFontHook();`;

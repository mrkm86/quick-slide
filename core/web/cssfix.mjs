// ページの CSS を、そのページの中だけに効く形へ書き直す（ADR 0002）。ブラウザを使わない純粋な関数だけ。
//
// - 入れ子の数を数えて規則に分ける。閉じ忘れ（{・括弧・引用符）は閉じ、余った } と ) は捨てる（@scope の外へ抜けられない）
// - 残りの規則は @scope（ページの外枠。フッタなどの枠は除く）の中へ。:scope・:root・html・body と一番外の & は、一番外の section の印に読み替える
//   （@scope の中の選択子は「根の子孫」にしか当たらない。根を section にすると、section{…} や #id が section 自身に効かない）
// - 段の印（.qs-page[data-qs-stop="2"]）も、同じ印の付いた section に読み替える
// - @keyframes・@font-face・@property は外へ出し、名前（動き・字体・変数）はページごとに変える。@import・@page・@charset・@namespace は落とす
// - #id と url(#id) はページごとの id（ctx.ids の対応）に、vw・vh は舞台の px に直す（画面の大きさで組みが変わらないように）
// - url() と image-set() の参照は onUrl(参照) の返り値に置き換える
const TOKEN = /\/\*[\s\S]*?(?:\*\/|$)|"(?:\\[\s\S]|[^"\\\n])*"?|'(?:\\[\s\S]|[^'\\\n])*'?|url\(\s*(?:\\[\s\S]|[^"'()\\\s])*\s*\)|[{}();,:!]|@[-\w]+|#(?:\\[\s\S]|[-\w\u0080-\uffff])+|[-+]?(?:\d*\.)?\d+(?:%|[a-zA-Z]+)?|(?:\\[\s\S]|[-\w\u0080-\uffff])+|\s+|[\s\S]/g;

export const tokenize = (css) => css.match(TOKEN) || [];

/** 規則の木。{type:"rule", prelude:[...], body:[...]} か {type:"decl", tokens:[...]} の列。 */
export function parse(css) {
  const CLOSE = { "(": ")", "[": "]" }, whole = /^(?:"(?:\\[\s\S]|[^"\\\n])*"|'(?:\\[\s\S]|[^'\\\n])*')$/;
  const t = tokenize(css).filter((k) => k !== "\\").map((k) => (/^["']/.test(k) && !whole.test(k) ? k + k[0] : k));      // 引用符の閉じ忘れは、その行の終わりで閉じる
  let i = 0;
  function block(top) {
    const out = [];
    let cur = [], open = [];
    const close = () => { while (open.length) cur.push(open.pop()); };
    const flush = () => { close(); if (cur.some((x) => x.trim() && !x.startsWith("/*"))) out.push({ type: "decl", tokens: cur }); cur = []; };
    while (i < t.length) {
      const k = t[i++];
      if (k.startsWith("/*")) continue;
      if (CLOSE[k]) open.push(CLOSE[k]);
      else if (k === ")" || k === "]") { if (open[open.length - 1] !== k) continue; open.pop(); }
      if (k === "{") { close(); const prelude = cur; cur = []; out.push({ type: "rule", prelude, body: block(false) }); }
      else if (k === "}") { flush(); if (!top) return out; }
      else if (k === ";" && !open.length) flush();
      else cur.push(k);
    }
    flush();
    return out;
  }
  return block(true);
}

const unquote = (s) => s.replace(/^["']|["']$/g, "").replace(/\\([0-9a-fA-F]{1,6})\s?/g, (_, h) => String.fromCodePoint(Math.min(parseInt(h, 16) || 0xfffd, 0x10ffff)))
  .replace(/\\([\s\S])/g, "$1");
const plain = (word) => (word.includes("\\") ? unquote(word) : word);

/** 値の中の参照・id・画面の単位を直す。onUrl(参照, 種類) は置き換える文字（null なら空の参照にする）。 */
export function fixValue(tokens, ctx) {
  const out = [];
  let fn = [];                                  // いま中にいる関数の名前
  for (let i = 0; i < tokens.length; i++) {
    const k = tokens[i];
    const um = /^url\(\s*([\s\S]*?)\s*\)$/i.exec(k);
    if (um) { out.push(fixUrl(um[1], ctx)); continue; }
    if (k === "(") { fn.push(plain((tokens[i - 1] || "").trim()).toLowerCase()); out.push(k); continue; }
    if (k === ")") { fn.pop(); out.push(k); continue; }
    if (/^["']/.test(k)) {
      const f = fn[fn.length - 1] || "";
      if (f === "url" || f === "src") {         // url( "…" ) は関数名ごと組み直す
        while (out.length && out[out.length - 1] !== "(") out.pop();
        out.pop(); out.pop();
        out.push(fixUrl(unquote(k), ctx));
        while (i + 1 < tokens.length && tokens[i + 1] !== ")") i++;
        i++; fn.pop();
        continue;
      }
      if (/image-set$/.test(f)) { out.push(fixUrl(unquote(k), ctx)); continue; }
      out.push(k); continue;
    }
    const vm = /^([-+]?(?:\d*\.)?\d+)([sld]?)v(w|h|i|b|min|max)$/i.exec(k);
    if (vm) {
      const per = { w: 19.2, i: 19.2, h: 10.8, b: 10.8, min: 10.8, max: 19.2 }[vm[3].toLowerCase()];
      out.push(`${+(parseFloat(vm[1]) * per).toFixed(3)}px`); continue;
    }
    out.push(k);
  }
  return out.join("");
}

function fixUrl(ref, ctx) {
  ref = plain(ref.trim());
  if (ref.startsWith("#")) return `url("#${mapId(ref.slice(1), ctx)}")`;
  const to = ctx.onUrl ? ctx.onUrl(ref) : ref;
  return to == null ? 'url("data:,")' : `url("${String(to).replace(/["\\\n]/g, (c) => "\\" + c.charCodeAt(0).toString(16) + " ")}")`;
}

const mapId = (id, ctx) => (ctx.ids && ctx.ids.has(id) ? ctx.ids.get(id) : id);

const at = (n) => plain((n.type === "rule" ? n.prelude : n.tokens).find((x) => x.trim()) || "").toLowerCase();
const nameOf = (n) => unquote(n.prelude.join("").trim().replace(/^@[-\w\\]+\s*/, ""));
const KEYFRAMES = /^@(-webkit-)?keyframes$/;

/** 字体の名前。引用符なしの 2 語以上（My Face）は、空白 1 つでつないだ名前と同じ。 */
const family = (tokens) => { const w = tokens.filter((x) => x.trim() && !x.startsWith("/*")); return w.length === 1 ? (/^["']/.test(w[0]) ? unquote(w[0]) : plain(w[0])) : w.map(plain).join(" "); };

/** ページの中で決めた名前（ほかのページと混ざらないように変えるもの）。全部の <style> を先に見てから渡す。 */
export function collectNames(css, names = { frames: new Set(), fonts: new Set(), props: new Set() }) {
  const walk = (ns) => ns.forEach((n) => {
    if (n.type !== "rule") return;
    const a = at(n);
    if (KEYFRAMES.test(a)) names.frames.add(nameOf(n));
    else if (a === "@property") names.props.add(nameOf(n));
    else if (a === "@font-face") for (const k of n.body) { const d = k.type === "decl" && splitDecl(k.tokens); if (d && d.prop === "font-family") names.fonts.add(family(d.value)); }
    else walk(n.body);
  });
  walk(parse(css));
  return names;
}
/** 値の中の、ページで決めた字体・変数・動きの名前を変える。 */
function rename(prop, value, ctx) {
  const N = ctx.names;
  if (!N) return value;
  const custom = prop.startsWith("--");
  const face = prop === "font-family" || prop === "font" || custom;
  // 引用符なしの字体名は、名前の始まり（先頭・, の後・font の大きさの後）から , か終わりまでの語の並びで見つけ、引用符つきにする
  const bare = face ? [...N.fonts].map((f) => f.split(" ")) : [];
  const starts = (k) => !k || k === "," || k === ")" || /^[-+.\d]/.test(k) || /^((x{1,3}-)?(small|large)|medium|smaller|larger|normal)$/i.test(k);
  const from = value;
  value = [];
  for (let i = 0; i < from.length; i++) {
    let hit = null;
    if (from[i].trim() && starts(value.findLast((x) => x.trim()))) for (const words of bare) {
      let j = i, n = 0;
      while (j < from.length && n < words.length && !/^["']/.test(from[j]) && (from[j].trim() ? plain(from[j]) === words[n] : n > 0)) { if (from[j].trim()) n++; j++; }
      const next = from.slice(j).find((x) => x.trim());
      if (n === words.length && (!next || next === "," || next === "!")) { hit = [words.join(" "), j]; break; }
    }
    if (hit) { value.push(JSON.stringify(hit[0])); i = hit[1] - 1; } else value.push(from[i]);
  }
  return value.map((k) => {
    const w = /^["']/.test(k) ? unquote(k) : plain(k);
    if (N.props.has(w)) return `--${ctx.prefix}${w.slice(2)}`;
    if ((/^(-webkit-)?animation(-name)?$/.test(prop) || custom) && N.frames.has(w)) return ctx.prefix + w;
    if (face && /^["']/.test(k) && N.fonts.has(w)) return `"${ctx.prefix}${w}"`;
    return k;
  });
}

function splitDecl(tokens) {
  const c = tokens.indexOf(":");
  if (c < 0) return null;
  return { prop: plain(tokens.slice(0, c).join("").trim()).toLowerCase(), rawProp: tokens.slice(0, c).join("").trim(), value: tokens.slice(c + 1) };
}

/** 一番外の <section> の印。:scope と同じ強さ（0,1,0）になる。 */
export const SECTION = "[data-qs-section]";

/** [name="…"] の値か。資料では name の頭にページの印が付くので、頭から比べる指定にも同じ印を付ける（$= と *= は、付けなくても当たる）。 */
function field(before, value, names) {
  const m = /\[\s*name\s*([~^|]?)=\s*$/i.exec(before);
  return !!m && (/[\^|]/.test(m[1]) ? value && [...names].some((x) => x.startsWith(value)) : names.has(value));
}

/** 選択子を直す。top は一番外の段（& が根を指す）、own はページの中の @scope の中（:scope はその根のまま）。 */
function fixPrelude(tokens, ctx, top = false, own = false) {
  let s = "";
  for (let i = 0; i < tokens.length; i++) {
    const k = tokens[i], prev = tokens[i - 1] || "";
    if (k[0] === "#" && k.length > 1) s += "#" + (ctx.ids && ctx.ids.has(plain(k.slice(1))) ? ctx.ids.get(plain(k.slice(1))) : k.slice(1));
    else if (!own && /^(root|scope)$/i.test(k) && prev === ":" && tokens[i - 2] !== ":") s = s.slice(0, -1) + SECTION;
    else if (!own && k === "qs-page" && prev === "." && tokens[i + 1] === "[" && tokens[i + 2] === "data-qs-stop") s = s.slice(0, -1) + SECTION;      // 外枠は範囲の根なので選べない。段の印は section にも付く
    else if (!own && /^(html|body)$/i.test(k) && !/[.\]:-]$/.test(prev)) s += SECTION;
    else if (top && !own && k === "&") s += SECTION;
    else if (ctx.fields && /^["']|^[-\w\u0080-\uffff]/.test(k) && field(s, unquote(k), ctx.fields)) s += JSON.stringify(ctx.prefix + unquote(k));      // [name="…"]
    else s += k;
  }
  // 「html body .x」は同じ印が 2 つ続くと何にも当たらないので 1 つにまとめる
  return s.trim().replace(/(\[data-qs-section\])(?:\s*>?\s*\[data-qs-section\])+/g, "$1").replace(/(\[data-qs-section\]\[data-qs-stop[^\]]*\])\s*>\s*section(?![-\w])/g, "$1");
}

/** 宣言の列（style="" の中身）。 */
export function fixInline(css, ctx) {
  return parse(css).filter((n) => n.type === "decl").map((n) => decl(n.tokens, ctx, "style 属性")).filter(Boolean).join("; ");
}

function decl(tokens, ctx, where) {
  const d = splitDecl(tokens);
  if (!d) return "";
  if (/^(-moz-binding|behavior)$/.test(d.prop)) return "";
  if (ctx.onDecl) ctx.onDecl(where, d.prop, d.value.join("").trim());
  const name = ctx.names?.props.has(d.rawProp) ? `--${ctx.prefix}${d.rawProp.slice(2)}` : d.rawProp;
  return `${name}:${fixValue(rename(d.prop, d.value, ctx), ctx)}`;
}

const GROUP = /^@(media|supports|container|layer|scope|starting-style)$/i;

/** ページの <style> の中身 → そのページの中だけに効く CSS。scope はページの外枠の選択子（null なら囲わない＝テイスト）。 */
export function scopeCss(css, scope, ctx) {
  const tree = parse(css);
  const hoisted = [], notes = [];
  const emit = (ns, where, top = false, own = false) => ns.map((n) => {
    const a = at(n);
    if (n.type === "decl") {
      if (a[0] === "@") {
        if (a === "@layer") return n.tokens.join("") + ";";
        notes.push({ at: a, text: n.tokens.join("").trim() });
        return "";
      }
      const s = decl(n.tokens, ctx, where);
      return s ? s + ";" : "";
    }
    if (KEYFRAMES.test(a)) {
      const name = nameOf(n);
      hoisted.push(`@keyframes ${scope ? ctx.prefix : ""}${name}{${n.body.map((k) => (k.type === "rule" ? `${k.prelude.join("")}{${emit(k.body, "@keyframes " + name)}}` : "")).join("")}}`);
      return "";
    }
    if (a === "@font-face" || a === "@property") {
      const head = a === "@property" && scope ? `@property --${ctx.prefix}${nameOf(n).slice(2)}` : n.prelude.join("").trim();
      hoisted.push(`${head}{${n.body.map((k) => { const d = k.type === "decl" && splitDecl(k.tokens); return d ? `${d.rawProp}:${fixValue(rename(d.prop, d.value, ctx), ctx)};` : ""; }).join("")}}`);
      return "";
    }
    if (a[0] === "@" && !GROUP.test(a)) { notes.push({ at: a, text: n.prelude.join("").trim() }); return ""; }
    const group = a[0] === "@", raw = n.prelude.join("").trim();
    const sel = scope && (!group || a === "@scope") ? fixPrelude(n.prelude, ctx, top, own) : raw;
    return `${sel}{${emit(n.body, group ? where : raw, top && group, own || a === "@scope")}}\n`;
  }).join("");
  const body = emit(tree, "", true);
  return { css: hoisted.join("\n") + (hoisted.length ? "\n" : "") + (body.trim() ? (scope ? `@scope (${scope}) to (:scope>.qs-chrome){\n${body}}\n` : body) : ""), notes };
}

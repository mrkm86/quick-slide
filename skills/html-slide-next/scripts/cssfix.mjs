// ページの CSS を、そのページの中だけに効く形へ書き直す（ADR 0002）。ブラウザを使わない純粋な関数だけ。
//
// - 入れ子の数を数えて規則に分ける。閉じ忘れは閉じ、余った } は捨てる（@scope の外へ抜けられない）
// - 残りの規則は @scope (#p-<id>) の中へ。:root・html・body は :scope に読み替える
// - @keyframes・@font-face・@property は外へ出し、@keyframes の名前はページごとに変える。@import・@page・@charset・@namespace は落とす
// - #id と url(#id) はページの接頭辞つきの id に、vw・vh は舞台の px に直す（画面の大きさで組みが変わらないように）
// - url() と image-set() の参照は onUrl(参照) の返り値に置き換える
const TOKEN = /\/\*[\s\S]*?(?:\*\/|$)|"(?:\\[\s\S]|[^"\\\n])*"?|'(?:\\[\s\S]|[^'\\\n])*'?|url\(\s*(?:\\[\s\S]|[^"'()\\\s])*\s*\)|[{}();,:!]|@[-\w]+|#(?:\\[\s\S]|[-\w\u0080-\uffff])+|[-+]?(?:\d*\.)?\d+(?:%|[a-zA-Z]+)?|(?:\\[\s\S]|[-\w\u0080-\uffff])+|\s+|[\s\S]/g;

export const tokenize = (css) => css.match(TOKEN) || [];

/** 規則の木。{type:"rule", prelude:[...], body:[...]} か {type:"decl", tokens:[...]} の列。 */
export function parse(css) {
  const t = tokenize(css);
  let i = 0;
  function block(top) {
    const out = [];
    let cur = [], depth = 0;
    const flush = () => { if (cur.some((x) => x.trim() && !x.startsWith("/*"))) out.push({ type: "decl", tokens: cur }); cur = []; };
    while (i < t.length) {
      const k = t[i++];
      if (k.startsWith("/*")) continue;
      if (k === "(" || k === "[") depth++;
      else if (k === ")" || k === "]") depth = Math.max(0, depth - 1);
      if (k === "{") { depth = 0; const prelude = cur; cur = []; out.push({ type: "rule", prelude, body: block(false) }); }
      else if (k === "}") { flush(); depth = 0; if (!top) return out; }
      else if (k === ";" && depth === 0) flush();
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

const mapId = (id, ctx) => (ctx.ids && ctx.ids.has(id) ? `${ctx.prefix}${id}` : id);

function splitDecl(tokens) {
  const c = tokens.indexOf(":");
  if (c < 0) return null;
  return { prop: plain(tokens.slice(0, c).join("").trim()).toLowerCase(), rawProp: tokens.slice(0, c).join("").trim(), value: tokens.slice(c + 1) };
}

function fixPrelude(tokens, ctx) {
  let s = "";
  for (let i = 0; i < tokens.length; i++) {
    const k = tokens[i], prev = tokens[i - 1] || "";
    if (k[0] === "#" && k.length > 1) s += "#" + (ctx.ids && ctx.ids.has(plain(k.slice(1))) ? ctx.prefix : "") + k.slice(1);
    else if (/^root$/i.test(k) && prev === ":") s = s.slice(0, -1) + ":scope";
    else if (/^(html|body)$/i.test(k) && !/[.\]:-]$/.test(prev)) s += ":scope";
    else s += k;
  }
  // 「html body .x」は :scope が 2 つ続くと何にも当たらないので 1 つにまとめる
  return s.trim().replace(/:scope(?:\s*>?\s*:scope)+/g, ":scope");
}

/** 宣言の列（style="" の中身）。 */
export function fixInline(css, ctx) {
  return parse(css).filter((n) => n.type === "decl").map((n) => decl(n.tokens, ctx, "style 属性")).filter(Boolean).join("; ");
}

function decl(tokens, ctx, where) {
  const d = splitDecl(tokens);
  if (!d) return "";
  if (/^(-moz-binding|behavior)$/.test(d.prop)) return "";
  let value = d.value;
  if (/^(-webkit-)?animation(-name)?$/.test(d.prop) && ctx.frames) value = value.map((k) => (ctx.frames.has(plain(k)) ? ctx.prefix + plain(k) : k));
  if (ctx.onDecl) ctx.onDecl(where, d.prop, d.value.join("").trim());
  return `${d.rawProp}:${fixValue(value, ctx)}`;
}

const GROUP = /^@(media|supports|container|layer|scope|starting-style)$/i;

/** ページの <style> の中身 → そのページの中だけに効く CSS。scope は "#p-<id>"（null なら囲わない＝テイスト）。 */
export function scopeCss(css, scope, ctx) {
  const tree = parse(css);
  ctx.frames = new Set();
  const walk = (ns, f) => ns.forEach((n) => { f(n); if (n.type === "rule") walk(n.body, f); });
  const at = (n) => plain((n.type === "rule" ? n.prelude : n.tokens).find((x) => x.trim()) || "").toLowerCase();
  if (scope) walk(tree, (n) => { if (n.type === "rule" && /^@(-webkit-)?keyframes$/.test(at(n))) ctx.frames.add(unquote(n.prelude.join("").trim().replace(/^@[-\w\\]+\s*/, ""))); });
  const hoisted = [], notes = [];
  const emit = (ns, where) => ns.map((n) => {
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
    if (/^@(-webkit-)?keyframes$/.test(a)) {
      const name = unquote(n.prelude.join("").trim().replace(/^@[-\w\\]+\s*/, ""));
      hoisted.push(`@keyframes ${scope ? ctx.prefix : ""}${name}{${n.body.map((k) => (k.type === "rule" ? `${k.prelude.join("")}{${emit(k.body, "@keyframes " + name)}}` : "")).join("")}}`);
      return "";
    }
    if (a === "@font-face" || a === "@property") { hoisted.push(`${n.prelude.join("").trim()}{${n.body.map((k) => (k.type === "decl" ? (splitDecl(k.tokens) ? `${splitDecl(k.tokens).rawProp}:${fixValue(splitDecl(k.tokens).value, ctx)};` : "") : "")).join("")}}`); return ""; }
    if (a[0] === "@" && !GROUP.test(a)) { notes.push({ at: a, text: n.prelude.join("").trim() }); return ""; }
    const sel = a[0] === "@" ? n.prelude.join("").trim() : scope ? fixPrelude(n.prelude, ctx) : n.prelude.join("").trim();
    return `${sel}{${emit(n.body, a[0] === "@" ? where : n.prelude.join("").trim())}}\n`;
  }).join("");
  const body = emit(tree, "");
  return { css: hoisted.join("\n") + (hoisted.length ? "\n" : "") + (body.trim() ? (scope ? `@scope (${scope}){\n${body}}\n` : body) : ""), notes };
}

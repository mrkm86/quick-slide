// ページの断片を、無害で、ほかのページと混ざらない形に組み直す（ADR 0002）。ブラウザの中（about:blank）で動く。
// cssfix.mjs の関数（scopeCss・fixInline・fixValue・tokenize）が window.CSSFIX にあること。
//
// 2 回呼ぶ: 1 回目は map 無しで参照の一覧を集め（refs）、2 回目は Node が読んだ data URI の対応（map）で書き換える。
// DOMParser で読むので、スクリプトは動かず、何も読みに行かない。
export function composeInPage({ page, map, gen }) {
  const { scopeCss, collectNames, fixInline, fixValue, tokenize } = window.CSSFIX;
  const SVG = "http://www.w3.org/2000/svg", XLINK = "http://www.w3.org/1999/xlink";
  const findings = [], refs = new Set(), literals = [], slots = [];
  const bad = (rule, target, detail, fix) => findings.push({ level: "error", rule, target, detail, fix });
  const doc = new DOMParser().parseFromString(`<!doctype html><body>${page.html}</body>`, "text/html");
  const name = (el) => { const c = (el.getAttribute("class") || "").trim().split(/\s+/)[0]; return el.localName + (el.id ? `#${el.id}` : c ? `.${c}` : ""); };
  const say = (el) => { const t = (el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 16); return name(el) + (t ? `「${t}」` : ""); };

  let section = doc.body.querySelector(":scope > section");
  const extra = [...doc.body.children].filter((e) => e !== section && !["style", "link", "script", "meta", "title"].includes(e.localName));
  if (!section) {
    section = doc.createElement("section");
    while (doc.body.firstChild) section.append(doc.body.firstChild);
    findings.push({ level: "info", rule: "page-root", target: "section", detail: "ページの一番外側に <section> が無いので、包んで描いた", fix: "ページの中身は <section> 1 つに入れる" });
  } else {
    if (extra.length) bad("page-root", say(extra[0]), `<section> の外に要素が ${extra.length} 個ある（描いていない）`, "ページの中身は <section> 1 つの中に入れる。2 ページにするならファイルを分ける");
    section.prepend(...doc.querySelectorAll("head > style, body > style"));                // 書いた順のまま
    for (const e of [...doc.querySelectorAll("head > *, body > *")]) if (e !== section && ["script", "link", "meta"].includes(e.localName)) section.append(e);
  }

  // --- 参照 ---
  const missing = [];
  const onRef = (ref, el, kind) => {
    const r = ref.trim();
    if (!r || /^data:,?$/i.test(r)) return "data:,";
    if (/^data:(image|font|audio|video|application\/(font|x-font|octet-stream))/i.test(r)) return r;
    refs.add(r);
    if (!map) return "data:,";
    const got = map[r];
    if (got && got.data) return got.data;
    if (got && !missing.includes(r)) {
      missing.push(r);
      if (got.why === "outside") bad("external-ref", say(el), `${kind}が外を参照している: ${r.slice(0, 120)}`, "ファイルを資料の assets/ に置き、assets/… で書く（配る 1 枚で完結させるため）");
      else bad("missing-asset", say(el), `${kind}のファイルが読めない: ${r.slice(0, 120)}（${got.why}）`, "資料の assets/ にファイルがあるか、名前とつづりを確かめる");
    }
    return null;
  };

  // --- 禁止するもの（安全） ---
  const DROP = { script: "スクリプト", iframe: "埋め込みの枠", frame: "埋め込みの枠", frameset: "埋め込みの枠", object: "埋め込み", embed: "埋め込み", applet: "埋め込み", portal: "埋め込み", base: "base 要素", meta: "meta 要素", link: "外部の読み込み（link）", noscript: "noscript" };
  const purge = (root) => {
    for (const el of [...root.querySelectorAll("*")]) {
      if (el.localName === "template") {
        if ([...el.attributes].some((a) => /^shadowroot/i.test(a.name))) { bad("script", name(el), "影の DOM（shadowrootmode）は使えない（検査が中を見られない。取り除いて描いた）", "中身を <section> の中に、そのまま書く"); el.remove(); continue; }
        purge(el.content);
      }
      if (DROP[el.localName]) {
        const src = el.getAttribute("src") || el.getAttribute("href") || el.getAttribute("content") || "";
        bad(el.localName === "link" ? "external-ref" : "script", name(el), `${DROP[el.localName]}は使えない${src ? `: ${src.slice(0, 100)}` : ""}（取り除いて描いた）`,
          el.localName === "link" ? "字体はテイストの変数、CSS は <style> に書く" : "動きは data-step だけで付ける。図形は HTML と SVG で描く");
        el.remove(); continue;
      }
      if (/^(animate|animateTransform|animateMotion|set|animatetransform|animatemotion)$/.test(el.localName) && /^(xlink:)?href$|^on/i.test(el.getAttribute("attributeName") || "")) { bad("script", name(el), "参照や動作を書き換えるアニメーションは使えない（取り除いて描いた）", "外す"); el.remove(); continue; }
      for (const a of [...el.attributes]) {
        const v = a.value.replace(/[\u0000-\u0020]/g, "");
        if (/^on/i.test(a.name)) { bad("script", say(el), `${a.name} 属性は使えない（取り除いて描いた）`, "動きは data-step だけで付ける"); el.removeAttributeNode(a); }
        else if (a.name === "srcdoc" || a.name === "ping") el.removeAttributeNode(a);
        else if (/^(javascript|vbscript|data:text\/html)/i.test(v) && /^(href|xlink:href|src|action|formaction|data|to|from|values)$/i.test(a.name)) { bad("script", say(el), `${a.name} にスクリプトの URL がある（取り除いて描いた）`, "外す"); el.removeAttributeNode(a); }
      }
    }
  };
  for (const a of [...section.attributes]) if (/^on/i.test(a.name)) { bad("script", "section", `${a.name} 属性は使えない（取り除いて描いた）`, "動きは data-step だけで付ける"); section.removeAttributeNode(a); }
  purge(section);

  // --- id をページごとに分ける ---
  const prefix = `${page.id}--`;
  const all = [section, ...section.querySelectorAll("*")];
  const ids = new Map(all.map((e) => e.id).filter(Boolean).map((x) => [x, prefix + x]));
  if (section.id) ids.set(section.id, `p-${page.id}`);        // 一番外の id は舞台用の id になる
  const names = { frames: new Set(), fonts: new Set(), props: new Set() };
  section.querySelectorAll("style").forEach((s) => collectNames(s.textContent, names));
  const fields = new Set([...section.querySelectorAll("input[name],details[name]")].map((e) => e.getAttribute("name")).filter(Boolean));
  const ctx = { ids, names, prefix, fields, onUrl: null, onDecl: null };
  const fixId = (v) => v.split(/\s+/).map((x) => ids.get(x) || x).join(" ");

  // --- テイストの変数から来ていない値（警告の材料） ---
  const COLOR = /^(color|background|background-color|background-image|border(-\w+)*|outline(-color)?|fill|stroke|box-shadow|text-shadow|stop-color|flood-color|-webkit-text-fill-color|text-decoration(-color)?|column-rule(-color)?|accent-color)$/;
  const NAMED = /^(black|white|red|green|blue|gray|grey|yellow|orange|purple|pink|brown|navy|teal|silver|gold|cyan|magenta|lime|maroon|olive|aqua|fuchsia|indigo|violet|crimson|coral|salmon|tomato|beige|ivory|khaki|(?:dark|light|medium|deep|pale|dim|slate|hot|royal|sky|steel|midnight|dodger|cornflower|sea|forest)[a-z]+)$/i;
  const onDecl = (where, prop, value) => {
    const v = value.replace(/var\((?:[^()]|\([^()]*\))*\)/g, "").replace(/url\([^)]*\)/g, "");
    if (COLOR.test(prop) && (/#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i.test(v) || v.split(/[\s,()/]+/).some((w) => NAMED.test(w)))) literals.push({ kind: "color", where, text: `${prop}: ${value}`.slice(0, 80) });
    else if (prop === "font-family" && v.replace(/\b(inherit|initial|unset|sans-serif|serif|monospace)\b|[\s,]/g, "")) literals.push({ kind: "font", where, text: `${prop}: ${value}`.slice(0, 80) });
    else if (prop === "font-size" && /\d(px|pt|rem|cm|mm|in)\b/i.test(v) && !/var\(/.test(value)) literals.push({ kind: "size", where, text: `${prop}: ${value}`.slice(0, 80) });
  };

  // --- 属性 ---
  const PRESENT = /^(fill|stroke|filter|mask|clip-path|marker|marker-start|marker-mid|marker-end|cursor)$/;
  let auto = 0;
  const slotNames = new Set();
  for (const el of all) {
    if (el.id) el.id = ids.get(el.id);
    if (fields.has(el.getAttribute("name"))) el.setAttribute("name", prefix + el.getAttribute("name"));      // 同じ名前の選択は、資料の中で 1 つしか印が付かない
    for (const k of ["for", "headers", "list", "aria-labelledby", "aria-describedby", "aria-controls", "aria-owns", "aria-details"]) if (el.hasAttribute(k)) el.setAttribute(k, fixId(el.getAttribute(k)));
    ctx.onUrl = (r) => onRef(r, el, "CSS の画像");
    ctx.onDecl = (w, p, v) => onDecl(say(el), p, v);
    for (const k of ["data-from", "data-to"]) { const v = (el.getAttribute(k) || "").trim(); if (v.startsWith("#") && ids.has(v.slice(1))) el.setAttribute(k, "#" + ids.get(v.slice(1))); }      // 時間の指定（motion.js）の相手
    if (el.hasAttribute("style")) el.setAttribute("style", fixInline(el.getAttribute("style"), ctx));
    if (el.namespaceURI === SVG) for (const a of [...el.attributes]) {
      if (PRESENT.test(a.name) || a.name === "font-size" || a.name === "font-family" || a.name === "stop-color") ctx.onDecl("", a.name, a.name === "font-size" && /^[\d.]+$/.test(a.value) ? a.value + "px" : a.value);
      if (PRESENT.test(a.name) && /url\(|\\/i.test(a.value)) a.value = fixValue(tokenize(a.value), ctx);
    }
    // href
    for (const a of [...el.attributes]) {
      if (a.name !== "href" && a.name !== "xlink:href") continue;
      const v = a.value.trim();
      if (v.startsWith("#")) { a.value = "#" + (ids.get(v.slice(1)) || v.slice(1)); continue; }
      if (el.localName === "a") { if (!/^(https?:|mailto:|tel:)/i.test(v)) { if (v) bad("external-ref", say(el), `リンク先が使えない: ${v.slice(0, 100)}`, "https の URL か、#<ページの id> にする"); a.value = "#"; } else { el.setAttribute("rel", "noopener noreferrer"); el.setAttribute("target", "_blank"); } continue; }
      if (el.localName === "image" || el.localName === "feimage" || el.localName === "feImage") { const to = onRef(v, el, "SVG の画像"); a.value = to || "data:,"; if (!to) el.setAttribute("data-qs-lost", ""); continue; }
      bad("external-ref", say(el), `${el.localName} が外を参照している: ${v.slice(0, 100)}`, "形をこのページの SVG の中に書き、#id で参照する");
      el.removeAttributeNode(a);
    }
    // 絵の層: 役（background＝背景・object＝透過の部品）。持ち込みの絵にも付けられる
    const role = (el.getAttribute("data-gen-role") || "").trim();
    if (el.hasAttribute("data-gen-role") && (el.localName !== "img" || !/^(background|object)$/.test(role))) {
      bad("slot", say(el), el.localName === "img" ? `data-gen-role「${role}」は無い` : "data-gen-role は <img> に付ける", "background（背景）か object（透過の部品）にする。1 枚で済む絵には付けない");
      el.removeAttribute("data-gen-role");
    }
    // 絵の枠
    if (el.localName === "img" && (el.hasAttribute("data-gen") || el.hasAttribute("data-gen-scene"))) {      // 場面に入れた持ち込みの絵は、ほかの部品の画風の見本になる
      auto++;
      const get = (k) => (el.getAttribute(k) || "").trim();
      const slot = get("data-slot") || `image${auto}`;
      if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,40}$/.test(slot)) bad("slot", `img[data-slot=${slot.slice(0, 40)}]`, `絵の枠の名前「${slot.slice(0, 40)}」が使えない`, "data-slot は英数字とハイフンで書く（person・desk など）");
      if (slotNames.has(slot)) bad("slot", `img[data-slot=${slot}]`, `絵の枠の名前「${slot}」が、このページに 2 つある`, "data-slot を別の名前にする");
      slotNames.add(slot);
      el.setAttribute("data-slot", slot);
      const own = !!get("src");
      const clear = role === "object" || el.hasAttribute("data-gen-clear");
      slots.push({ page: page.id, slot, prompt: get("data-gen") || (own ? get("alt") : ""), src: own ? get("src") : "", space: get("data-space"), look: get("data-look"), aspect: get("data-aspect"), role, scene: get("data-gen-scene"), clear, own });
      if (!own) {
        const g = gen && gen[`${page.id}/${slot}`];
        if (g) el.setAttribute("src", g);
        else {
          const m = /^(\d+(?:\.\d+)?)\s*[:/x×]\s*(\d+(?:\.\d+)?)$/.exec(get("data-aspect")), w = 1600, h = m && +m[1] && +m[2] ? Math.round((w * m[2]) / m[1]) : 900;
          el.setAttribute("data-qs-empty", ""); el.classList.add("qs-slot");
          el.setAttribute("src", `data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}'/%3E`);
          findings.push({ level: "warn", rule: "empty-slot", target: `img[data-slot=${slot}]`, detail: `絵がまだ無いので、仮の面で描いた: ${get("data-gen").slice(0, 40)}`, fix: `fill で描くか、assets/gen/${page.id}-${slot}.png を置く` });
        }
      }
      for (const k of ["data-gen", "data-space", "data-look", "data-gen-scene", "data-gen-clear"]) el.removeAttribute(k);   // 描く指示は、配る HTML に残さない
    }
    for (const k of ["src", "poster", "background"]) {
      if (!el.hasAttribute(k) || el.hasAttribute("data-qs-empty")) continue;
      const to = onRef(el.getAttribute(k), el, el.localName === "img" ? "画像" : el.localName);
      el.setAttribute(k, to || "data:,");
      if (!to) el.setAttribute("data-qs-lost", "");
    }
    if (el.hasAttribute("srcset")) {
      const parts = el.getAttribute("srcset").trim().split(/,\s+|\s*,\s*(?=[^\s,]+\s+[\d.]+[wx])/).map((x) => x.trim().split(/\s+/));
      el.setAttribute("srcset", parts.map(([u, d]) => { const to = onRef(u, el, "画像"); return to ? `${to} ${d || ""}`.trim() : ""; }).filter(Boolean).join(", "));
    }
    el.removeAttribute("loading");
    if (el.localName === "video" || el.localName === "audio") findings.push({ level: "warn", rule: "media", target: say(el), detail: "動画・音声は PDF と画像には止まった形でしか出ない", fix: "止めた 1 枚の絵にする" });
  }

  // --- <style> ---
  let css = "";
  for (const s of [...section.querySelectorAll("style")]) {
    ctx.onUrl = (r) => onRef(r, s, "CSS の参照");
    ctx.onDecl = onDecl;
    const got = scopeCss(s.textContent, `.qs-page[data-id="${page.id}"]`, ctx);
    css += got.css;
    for (const n of got.notes) {
      if (n.at === "@import") bad("external-ref", "style", `@import は使えない: ${n.text.slice(0, 100)}`, "必要な CSS をこのページの <style> に書く");
      else findings.push({ level: "info", rule: "css-dropped", target: "style", detail: `${n.at} は使わないので落とした`, fix: "外す" });
    }
    s.remove();
  }
  section.id = `p-${page.id}`;
  section.setAttribute("data-qs-section", "");
  const chrome = section.getAttribute("data-chrome") !== "none";
  return { html: section.outerHTML, css, refs: [...refs], findings, literals, slots, chrome };
}

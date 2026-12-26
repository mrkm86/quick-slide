// 画面は状態（/api/state）を映すだけ。変わるのを待って（長い待ち）、変わった所だけを書き直す。押したことは /api/… に送り、結果は状態で返ってくる。
"use strict";
const $ = (id) => document.getElementById(id);
const frame = $("frame");
let state = null, shown = {}, overlay = false, shownUrl = "", failed = "", going = 0;      // going: 枠に開かせた、まだ着いていないページ
let note = "", editing = null;                                                                // note: 次に状態が変わるまで出す案内。editing: スライドの上で開いている欄

function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  e.append(...kids.filter((x) => x != null));
  return e;
}

async function send(path, body) {
  try {
    const r = await fetch("/api/" + path, { method: "POST", headers: { "Content-Type": "application/json", "X-Slide": "1" }, body: JSON.stringify(body || {}) });
    const got = await r.json();
    failed = r.ok ? "" : got.error;
  } catch { failed = "画面のサーバにつながらない。止まっていれば、もう一度起こす"; }
  line();
  return !failed;
}

/** 中身が前と同じなら書き直さない（入力の途中や、押そうとしているボタンを消さない）。 */
function part(name, data, draw) {
  const now = JSON.stringify(data);
  if (shown[name] === now) return;
  shown[name] = now;
  draw(data);
}

function line() {
  const s = state;
  $("say").textContent = failed || note || (s ? (s.busy && s.say ? s.say : s.say || (s.deck ? "資料を開いている" : "どんな資料を作るかを書く")) + (s.waiting ? `（順番待ち ${s.waiting} つ）` : "") : "つないでいる");
  $("stop").hidden = !(s && s.busy);
}

const now = () => state.deck && state.deck.pages.find((p) => p.id === state.deck.page);

function place() {
  const d = state.deck, p = now();
  if (editing && !editing.sent) return;                                  // 書いている途中は、読み直さない（閉じたら映す）
  if (!p || !d.url) { frame.hidden = true; shownUrl = ""; close(); return; }
  frame.hidden = false;
  const base = new URL(`${d.url}?v=${d.stamp}&edit=1${overlay ? "&check=marks" : ""}`, location.href).href, to = `${base}#${p.no}${d.stop ? "." + d.stop : ""}`;
  if (to === shownUrl) return;
  going = p.no;
  if (shownUrl.split("#")[0] === base) frame.contentWindow.location.replace(to);      // 同じ資料の中の移動は、読み直さない
  else frame.src = to;
  shownUrl = to;
}

function pagesList(d) {
  $("pages").replaceChildren(...d.pages.map((p) => el("button", { type: "button", "aria-label": `${p.no} ページ目を開く: ${p.title}`, "aria-current": p.id === d.page ? "page" : null, onclick: () => send("page", { page: p.id }) },
    el("span", { class: "no" }, String(p.no)),
    p.image ? el("img", { src: p.image, alt: "" }) : el("span", { class: "m" }, "まだ描いていない"),
    el("span", { class: "t" }, p.title),
    el("span", { class: "m" }, p.mode_name, p.errors ? el("span", { class: "bad" }, `・誤り ${p.errors} 件`) : null))));
}

function findings(p) {
  if (!p.checked) return $("findings").replaceChildren(el("li", {}, `${p.no} ページ目は、まだ検査していない`));
  $("findings").replaceChildren(...(p.findings.length ? p.findings.map((f) => el("li", { class: f.level }, (f.level === "error" ? "誤り。" : "注意。") + f.text)) : [el("li", { class: "ok" }, `${p.no} ページ目に、検査の誤りと注意は無い`)]));
}

const NAMES = { text: "文字", figure: "図の文字", picture: "絵の中の文字" };
const label = (i) => `${NAMES[i.layer]} ${i.no} 番${i.head ? "（見出し）" : ""}`;
/** 文字の直しの道は、これ 1 本。 */
const asked = (p, i) => `${p.no} ページ目の${label(i)}を書き換える`;
const rewrite = (p, i, to) => send("op", { op: { do: "words", page: p.id, layer: i.layer, item: i.no, was: i.lines, to }, label: asked(p, i) });

function tip(text) { note = text; line(); }

function close() {
  editing = null;
  $("editor").hidden = true;
  $("editor").replaceChildren();
}

async function commit() {
  const e = editing;
  if (!e || e.sent) return;
  if (e.box.value.trim() === e.item.lines) { close(); place(); return; }
  e.sent = state.v;                                                      // 描き直るまで、書いた文字を見せておく
  e.told = JSON.stringify(state.told);
  e.box.readOnly = true;
  if (!await rewrite(e.page, e.item, e.box.value) && editing === e) unlock();
}

function unlock() {
  editing.sent = 0;
  editing.box.readOnly = false;
}

/** 送った直しが片付いたかを、返ってきた答えで見る。当たらなかったら（会話の側が同じ文字を先に直した、など）、書いた文字を残す。 */
function settle() {
  const e = editing, s = state;
  if (!e) return;
  if (!s.deck || s.deck.key !== e.deck) { close(); return; }
  if (!e.sent) return;
  if (s.deck.page !== e.page.id) { close(); return; }                    // ほかのページへ移った。欄を次のページに重ねたままにしない
  if (s.busy || s.waiting || JSON.stringify(s.told) === e.told) return;
  const mine = [...s.told].reverse().find((t) => t.asked === e.asked);
  if (!mine) return;
  const p = s.deck.pages.find((x) => x.id === e.page.id), i = p && p.items.find((x) => x.layer === e.item.layer && x.no === e.item.no);
  if (mine.ok || (i && i.lines === e.box.value.trim())) close();           // 描くのに失敗しても、直しが入っていれば閉じる
  else unlock();
}

/** 押された場所の文字が、何番の文字か。枠の中の文字の並びと、状態の文字の並びが同じときだけ答える。 */
function pressed(m) {
  const d = state.deck, p = d.pages.find((x) => x.id === m.id);
  if (!p) return tip("この資料は描き直しの途中。少し待ってもう一度押す");
  if (p.id !== d.page) {                                                  // 枠に見えているページが正しい。画面の番号を合わせる
    send("page", { page: p.id });
    if (p.mode === "image") return tip("もう一度押す");
    d.page = p.id;
  }
  if (p.mode === "image") {
    const first = $("items").querySelector("textarea");
    tip(first ? "絵の中の文字は、下の「このページの文字」の欄で書き換える（絵を描き直す）" : "型で書いた絵の文字は、ここでは書き換えられない。言葉で頼む");
    if (first) first.focus();
    return;
  }
  const flat = (t) => t.replace(/\s+/g, "");
  if (m.hit < 0) return tip(m.art ? "絵や図の形の中にある文字は、押して書き換えられない。言葉で頼む" : "そこに、押して書き換えられる文字は無い（飾りの文字・フッタ・ページ番号は、言葉で頼む）");
  if (m.nodes.map((n) => flat(n.t)).join("") !== p.items.map((i) => flat(i.text)).join("")) return tip("この文字は、いまは書き換えられない（描き直しか動きの途中なら、少し待ってもう一度押す。だめなら言葉で頼む）");
  const at = flat(m.nodes.slice(0, m.hit).map((n) => n.t).join("")).length;
  let from = 0, item = null, to = 0;
  for (const i of p.items) { to = from + flat(i.text).length; if (at < to) { item = i; break; } from = to; }
  if (!item) return;
  let pos = 0;
  const mine = m.nodes.filter((n) => { const a = pos; pos += flat(n.t).length; return a >= from && a < to; });
  open(p, item, m.nodes[m.hit], mine.flatMap((n) => n.rects));
}

function open(page, item, font, rects) {
  close();
  if (!rects.length) return;
  const x = Math.min(...rects.map((r) => r[0])), y = Math.min(...rects.map((r) => r[1])), right = Math.max(...rects.map((r) => r[0] + r[2]));
  const form = $("editor"), wide = frame.clientWidth, width = Math.min(wide, Math.max(right - x + 48, 320));
  const box = el("textarea", { "aria-label": label(item), rows: item.lines.split("\n").length, spellcheck: "false" });
  box.value = item.lines;
  Object.assign(box.style, { fontSize: `${Math.max(16, Math.min(font.px, 56))}px`, fontFamily: font.family, fontWeight: font.weight });
  box.onkeydown = (e) => {
    if (e.isComposing || e.keyCode === 229) return;                       // かな漢字変換を決める Enter は、確定にしない
    if (e.key === "Escape") { e.preventDefault(); close(); place(); }
    else if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commit(); }
  };
  form.replaceChildren(box, el("div", { class: "row" }, el("button", { type: "submit" }, `${NAMES[item.layer]} ${item.no} 番を書き換える`), el("button", { type: "button", onclick: () => { close(); place(); } }, "やめる")));
  form.setAttribute("aria-label", label(item));
  Object.assign(form.style, { width: `${width}px`, left: `${frame.clientLeft + Math.max(0, Math.min(x - 11, wide - width))}px`, top: `${frame.clientTop + Math.max(0, y - 9)}px` });
  form.hidden = false;
  editing = { deck: state.deck.key, page, item, box, sent: 0, asked: asked(page, item) };
  window.focus();
  box.focus({ preventScroll: true });
  box.select();
}

function items(p) {
  const drawn = p.mode === "image";                                      // 絵の中の文字は、場所が分からないので、欄で書き換える
  $("pictured").hidden = !drawn;
  $("how").hidden = drawn;
  $("items-title").textContent = `${p.no} ページ目の文字`;
  const rows = (drawn ? p.items : []).map((i) => {
    const id = `item-${i.layer}-${i.no}`;
    const box = el("textarea", { id, rows: i.lines.split("\n").length });
    box.value = i.lines;
    return el("form", { "aria-label": label(i), onsubmit: (e) => { e.preventDefault(); if (box.value.trim() !== i.lines) rewrite(p, i, box.value); } },
      el("label", { for: id }, label(i)), box, el("button", { type: "submit" }, `${NAMES[i.layer]} ${i.no} 番を書き換える（絵を描き直す）`));
  });
  $("items").replaceChildren(...(rows.length ? rows : [el("p", {}, p.words.length ? `型で書いた絵なので、ここでは書き換えられない。言葉で頼む。いまの文字: ${p.words.join(" / ")}` : "書き換えられる文字は無い")]));
}

function ideas(x) {
  $("ideas").hidden = !x;
  if (!x) return;
  $("ideas").replaceChildren(el("h2", {}, `直しの案: ${x.asked}`), ...x.options.map((o) => el("button", { type: "button", "aria-pressed": String(o.no === x.chosen), onclick: () => send("pick", { no: o.no }) },
    el("span", { class: "no" }, String(o.no)), el("span", {}, `番の案にする: ${o.title}${o.no === x.chosen ? "（いま入っている）" : ""}`))));
}

function draw() {
  const s = state, d = s.deck, p = now(), empty = !d || !d.pages.length;
  line();
  $("title").textContent = d ? d.title : `作業フォルダ「${s.work}」`;
  document.title = d ? `${d.title} — スライドの画面` : "スライドの画面";
  $("room").classList.toggle("empty", empty);
  $("view").hidden = empty;
  $("tools").hidden = empty;
  part("plan", s.plan, (x) => { $("plan").hidden = !x.length; $("plan").replaceChildren(...x.map((t, i) => el("li", {}, `${i + 1}. ${t}`))); });
  part("decks", s.decks, (x) => $("decks").replaceChildren(...(x.length ? x.map((k) => el("li", {}, el("button", { type: "button", "aria-current": k.open ? "true" : null, onclick: () => send("open", { deck: k.key }) }, `資料 ${k.no} を開く: ${k.title}`))) : [el("li", {}, "まだ資料が無い")])));
  part("told", s.told, (x) => $("told").replaceChildren(...[...x].reverse().map((t) => el("li", { class: t.ok ? "" : "ng" }, el("b", {}, t.asked), t.said))));
  $("hands").textContent = `文を考える手: ${s.writer || "無し"}。絵を描く手: ${s.painter}。書き込みは作業フォルダの中だけ。`;
  if (d && d.wrong) failed = failed || `資料が読めない: ${d.wrong}`;
  else if (failed.startsWith("資料が読めない")) failed = "";
  line();
  if (empty) { close(); place(); return; }
  part("pages", { pages: d.pages.map(({ id, no, title, image, mode_name, errors }) => ({ id, no, title, image, mode_name, errors })), page: d.page }, pagesList);
  part("ideas", d.ideas, ideas);
  part("findings", { no: p.no, findings: p.findings, checked: p.checked }, findings);
  part("items", { id: p.id, no: p.no, mode: p.mode, items: p.items, words: p.words }, items);
  part("where", [p.no, d.pages.length, d.stop, d.stops], ([no, n, stop, stops]) => { $("where").textContent = `${n} ページ中 ${no} ページ目${stops > 1 ? `（${stops} 段中 ${stop + 1}）` : ""}`; $("prev").disabled = no === 1; $("next").disabled = no === n; $("step").hidden = stops < 2; $("step").textContent = stop < stops - 1 ? "次の段を出す" : "最初の段に戻す"; });
  part("undo", d.undo, (x) => { $("undo").disabled = !x; $("undo").replaceChildren("元に戻す", el("small", {}, x ? `戻るもの: ${x}` : "戻せる直しは無い")); });
  part("fill", d.empty, (x) => { $("fill").hidden = !x.length; $("fill").textContent = `描いていない絵を描く（${x.join("・")} ページ目）`; });
  part("modes", [p.id, p.no, p.mode, p.title], () => $("modes").replaceChildren(...s.modes.map((m) => el("button", { type: "button", "aria-pressed": String(m.name === p.mode),
    onclick: () => { if (m.name !== p.mode) m.name === "html" ? send("op", { op: { do: "mode", page: p.id, value: "html" }, label: `${p.no} ページ目を図解にする` }) : send("say", { text: m.name === "image" ? `${p.no} ページ目を絵にして` : `${p.no} ページ目を順に出るようにして` }); } }, `${m.title}にする`))));
  part("tastes", d.taste, (x) => $("tastes").replaceChildren(...s.tastes.map((t) => el("button", { type: "button", "aria-pressed": String(t.name === x), onclick: () => t.name !== x && send("op", { op: { do: "set", key: "taste", value: t.name }, label: `テイストを ${t.name} にする` }) }, `${t.name}（${t.title}）にする`))));
  part("brand", d.brand, (x) => { $("brand").value = x; });
  part("files", d.files, (x) => $("files").replaceChildren(...x.map((f) => el("li", {}, el("a", { href: f.url, target: "_blank", rel: "noopener" }, f.name === "deck.html" ? "1 枚の HTML を開く（deck.html）" : `${f.name} を開く`)))));
  settle();
  place();
}

async function watch() {
  for (;;) {
    try {
      const r = await fetch(`/api/state?since=${state ? state.v : 0}`);
      const got = await r.json();
      if (!r.ok) throw new Error(got.error);
      if (!state) failed = "";
      if (failed.startsWith("画面のサーバに")) failed = "";
      const was = state && state.deck && state.deck.key;
      if (!state || got.v !== state.v) note = "";
      state = got;
      draw();
      if (got.deck && got.deck.key !== was) scrollTo(0, 0);          // 新しい資料が開いたら、上から見せる
    } catch {
      failed = "画面のサーバにつながらない。止まっていれば、もう一度起こす";
      line();
      state = state && { ...state, v: 0 };
      await new Promise((ok) => setTimeout(ok, 1500));
    }
  }
}

const move = (by) => { const d = state.deck, i = d.pages.findIndex((p) => p.id === d.page) + by; if (d.pages[i]) send("page", { page: d.pages[i].id }); };
$("editor").onsubmit = (e) => { e.preventDefault(); commit(); };
// 画面のほかのボタンを押したら、書いていた分を決めてから、そのボタンを動かす。窓を行き来しただけでは決めない
addEventListener("click", (e) => { if (editing && !editing.sent && e.target.closest("button") && !$("editor").contains(e.target)) commit(); }, true);
frame.addEventListener("load", () => { if (editing && editing.sent) close(); });
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
$("step").onclick = () => { const d = state.deck; send("page", { page: d.page, stop: d.stop < d.stops - 1 ? d.stop + 1 : 0, stops: d.stops }); };
$("overlay").onclick = () => { overlay = !overlay; $("overlay").setAttribute("aria-pressed", String(overlay)); $("overlay").textContent = overlay ? "検査を消す" : "検査を重ねて見る"; place(); };
$("stop").onclick = () => send("stop");
$("undo").onclick = () => send("undo");
$("fill").onclick = () => send("fill");
$("exports").onclick = (e) => { const f = e.target.closest("[data-format]"); if (f) send("export", { format: f.dataset.format }); };
$("brand-form").onsubmit = (e) => { e.preventDefault(); const v = $("brand").value.trim(); send("op", { op: { do: "set", key: "brand", value: v || null }, label: v ? `ブランドの色を ${v} にする` : "ブランドの色を外す" }); };
$("ask").onsubmit = async (e) => { e.preventDefault(); if (await send("say", { text: $("ask-text").value })) $("ask-text").value = ""; };
$("new-form").onsubmit = async (e) => { e.preventDefault(); if (await send("new", { text: $("new-text").value, material: $("new-material").value })) { $("new-text").value = ""; $("new-material").value = ""; } };
addEventListener("message", (e) => {                                   // 資料の中で送ったページ（押す・矢印）を、画面とサーバに知らせる
  const d = state && state.deck, m = e.data;
  if (!d || e.source !== frame.contentWindow || !m) return;
  if (m.qs === "press") {                                              // ほかを押したら、書いていた分は決める
    if (editing && !editing.sent) commit(); else close();
    if (!editing || editing.sent) pressed(m);
    return;
  }
  if (m.qs !== "move") return;
  if (going && m.page !== going) return;                                // 開かせる前の場所の知らせ（読み込みの直後など）。利用者が送ったのではない
  going = 0;
  const p = d.pages[m.page - 1];
  if (p && (p.id !== d.page || m.stop !== d.stop || m.stops !== d.stops)) { shownUrl = shownUrl.split("#")[0] + `#${m.page}${m.stop ? "." + m.stop : ""}`; send("page", { page: p.id, stop: m.stop, stops: m.stops }); }
});
watch();

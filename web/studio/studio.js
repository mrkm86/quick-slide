// 画面は状態（/api/state）を映すだけ。変わるのを待って（長い待ち）、変わった所だけを書き直す。押したことは /api/… に送り、結果は状態で返ってくる。
"use strict";
const $ = (id) => document.getElementById(id);
// どの画面かは URL で決まる。/ はトップ、/slides はすべての資料、/slides/<名前> はその資料（末尾の #4 で 4 ページ目）
const KEY = location.pathname.startsWith("/slides/") ? decodeURIComponent(location.pathname.slice(8).replace(/\/$/, "")) : "";
const ALL = !KEY && location.pathname.startsWith("/slides");
const KINDS = { html: "HTML", image: "PITCH", motion: "MOTION" };       // カードの札の文字（呼び名を替えるのは、ここだけ）
const RECENT = 10, PER = 24;                                       // トップに並べる数と、すべての資料の 1 ページの数
const address = (key) => `/slides/${key.split("/").map(encodeURIComponent).join("/")}`;
let asked = Number(/^#(\d+)$/.exec(location.hash)?.[1] || 0);
history.scrollRestoration = "manual";                              // 開く位置は、URL の #番号か、覚えているページ
const query = new URLSearchParams(location.search);
let find = query.get("q") || "", skip = Number(query.get("offset")) || 0, typing = 0, withArchived = query.get("archived") === "1";
let state = null, shown = {}, failed = "";
let cur = "", jumped = null, later = 0, noted = "", told = "", viewed = "";                             // cur: 中央で見ているページ（非表示スライドもある）。jumped: 自分で移した先（そこでは追いかけない）
let overlay = false, opened = "";                                   // opened: 引き出しの中身（history か checks）
let pending = null, drag = null, dragged = false, showing = null, note = "", wanted = null;             // wanted: 選んだ書き出し {format, n}。出来たら、帯の下に入口を出す。note: 次に何かの作業が起きるまで出す 1 行（ページを送っただけでは消さない）。pending: 送ったがまだ返っていない並び
const sheets = new Map(), stopAt = new Map();                       // id → 中央の 1 枚。id → 出している段
const thumbs = new Map();                                                                     // id → 小さな絵。描き直しの間は、前の絵を残す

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
  let got = null;
  try {
    const r = await fetch("/api/" + path, { method: "POST", headers: { "Content-Type": "application/json", "X-Slide": "1", ...(KEY && { "X-Deck": encodeURIComponent(KEY) }) }, body: JSON.stringify(body || {}) });
    got = await r.json();
    failed = r.ok ? "" : got.error;
  } catch { failed = "画面のサーバにつながらない。止まっていれば、もう一度起こす"; }
  line();
  return !failed && got;
}

/** 中身が前と同じなら書き直さない（入力の途中や、押そうとしているボタンを消さない）。 */
function part(name, data, draw) {
  const now = JSON.stringify(data);
  if (shown[name] === now) return;
  shown[name] = now;
  draw(data);
}

/** 裏で動いている事を、利用者に通じる言い方にする。 */
function doing(s) {
  const label = s.busy, at = s.say || "", head = "作業中: ";
  let m;
  if ((m = /^(.+) を書き出す$/.exec(label))) return `${head}${named(FORMATS[m[1].toLowerCase()] || m[1])}書き出しています…`;
  if ((m = /絵を (\d+) 枚中 (\d+) 枚描いた/.exec(at))) return `${head}絵を描いています（${m[1]} 枚中 ${m[2]} 枚できた）…`;
  if ((m = /絵を (\d+) 枚描いている/.exec(at))) return `${head}絵を描いています（${m[1]} 枚）…`;
  if (label === "元に戻す") return `${head}元に戻しています…`;
  if ((m = /(\d+ ページ中 \d+ ページ目)を確かめている/.exec(at))) return `${head}描き直しています（${m[1]}）…`;
  if (label === "資料のファイルが変わった" || /一覧を作っている|絵の枠を見ている|できた。/.test(at)) return `${head}描き直しています…`;
  if (/(考えている|読んでいる|直している)/.test(at)) return `${head}${at}…`;
  return `${head}資料を修正しています…`;
}

/** 帯のすぐ下の 1 行。動いている間は何をしているか、終わったら結果。何も起きていなければ空。 */
function line() {
  const s = state, d = s && s.deck, last = s && s.told[s.told.length - 1], waiting = s && s.waiting ? `（順番待ち ${s.waiting} つ）` : "";
  let text = failed || note, bad = Boolean(failed), alerts = "";
  if (!s) text = text || "つないでいる";
  else if (!text && (s.busy || s.waiting)) text = (s.busy ? doing(s) : "作業中: 順番を待っています…") + waiting;
  else if (!text && last) {
    text = last.said.replace(/。検査の誤りは無い/, "").replace(/^書き出した: [^。]*?\/out\/[^。]*?(\.\w+|\/)(?=。|$)/, "書き出した");      // ファイルの場所は出さない
    bad = !last.ok;
  }
  if (d && (d.errors || d.warnings)) alerts = [d.errors && `検査の誤り ${d.errors} 件`, d.warnings && `注意 ${d.warnings} 件`].filter(Boolean).join("・");
  if (shown.say !== text) { shown.say = text; $("say").textContent = text; $("drawer-say").textContent = text; }      // 同じ文は書き直さない（読み上げが繰り返さないように）
  $("alerts").hidden = !alerts;
  $("alerts").textContent = alerts;
  $("say").classList.toggle("ng", bad);
  $("note").classList.toggle("busy", Boolean(s && (s.busy || s.waiting)));
  $("stop").hidden = !(s && s.busy);
  $("show").disabled = !(d && d.url) || Boolean(s.busy) || s.waiting > 0;      // 描き直しの前の資料には、隠したページが残っている
  $("export-menu").disabled = !(d && d.pages.length);
  document.querySelector('[data-format="html"]').disabled = !(d && d.url);
  document.querySelector('[data-format="mp4"]').hidden = !(d && d.video);
}

/** きらめきの印（待てば AI が作る所に添える）。 */
function spark() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", "M10 4c.8 5 2 6.2 7 7-5 .8-6.2 2-7 7-.8-5-2-6.2-7-7 5-.8 6.2-2 7-7zM18.5 3v5M16 5.5h5");
  svg.append(path);
  return svg;
}
/** 絵の無い所の中身。待てば出るとき（drawing）だけ、印を添えて「生成中」。出ないものは、そう言わない。 */
const blankParts = (drawing, said) => (drawing ? [spark(), el("span", {}, said || "生成中")] : [said || "プレビューなし"]);
const blankOf = (drawing, said) => el("span", { class: drawing ? "blank making" : "blank" }, ...blankParts(drawing, said));

function thumb(x) {
  const drawing = state.deck.drawing;
  if (!x.image && !thumbs.has(x.id)) return blankOf(drawing, x.hidden && !drawing ? "非表示スライド" : "");
  if (!thumbs.has(x.id)) thumbs.set(x.id, el("img", { alt: "", draggable: "false", loading: "lazy" }));
  const img = thumbs.get(x.id);
  if (x.image && img.getAttribute("src") !== x.image) img.src = x.image;
  return img;
}

function pagesList() {
  const d = state.deck, was = document.activeElement, held = $("pages").contains(was) && was.closest("li").dataset.id;
  let no = 0;
  $("pages").replaceChildren(el("ol", {}, ...d.order.map((x) => {
    const n = x.hidden ? 0 : ++no;
    const memo = x.memos.length, label = (x.hidden ? `非表示スライド: ${x.title}` : `${n} ページ目を開く: ${x.title}`) + (memo ? `（メモ ${memo} 件）` : "");
    return el("li", { "data-id": x.id, class: x.hidden ? "off" : "" },
      el("button", { type: "button", class: "thumb", "aria-label": label, "aria-current": x.id === cur ? "page" : null, "aria-keyshortcuts": "ArrowUp ArrowDown Alt+ArrowUp Alt+ArrowDown Shift+F10", "aria-describedby": "how", onclick: () => { choose(x.id); showList(false); } },
        el("span", { class: "no" }, n ? String(n) : ""), thumb(x), memo ? el("span", { class: "memos-n" }, `メモ ${memo}`) : null));
  })));
  if (held) focusPage(held);
}

function focusPage(id) {
  const li = [...$("pages").querySelectorAll("li")].find((x) => x.dataset.id === id);
  if (!li) return;
  li.querySelector("button").focus({ preventScroll: true });
  li.scrollIntoView({ block: "nearest" });
}

const visible = (id) => state.deck.pages.find((p) => p.id === id);
const entry = (id) => state.deck.order.find((x) => x.id === id);

/** 中央の 1 枚。同じページの間は使い回して、替わった物だけ書き換える（読んだ画像を読み直さない）。 */
function sheet(id) {
  let x = sheets.get(id);
  if (x) return x;
  const img = el("img", { loading: "lazy", draggable: "false" }), blank = blankOf(false), marks = el("div", { class: "marks", "aria-hidden": "true" });
  const tag = el("span", { class: "tag" }, "非表示スライド");
  const more = el("button", { type: "button", class: "more", "aria-haspopup": "menu", onclick: () => openPageMenu(more, ...below(more), true) }, "⋮");
  const row = Live.row(id), memo = memoBox(id);
  x = { li: el("li", { "data-id": id }, el("div", { class: "paper" }, img, blank, marks, tag, more), row.box, memo.box), img, blank, marks, tag, more, row, memo };
  sheets.set(id, x);
  return x;
}

function fill(x, item, no) {
  const p = item.hidden ? null : visible(item.id), steps = p ? p.steps : [], stop = Live.at(item.id, steps.length);
  const src = (steps.length ? steps[stop] : p ? p.image : item.image) || "";
  if (Live.holds(item.id) && x.img.getAttribute("src")) { /* 枠の用意ができるまで、押す前の絵のまま */ }
  else if (src && x.img.getAttribute("src") !== src) x.img.src = src;
  else if (!src && !state.busy && !state.waiting && !state.deck.drawing) x.img.removeAttribute("src");      // 描き直しの間だけ前の絵を残す。止めた・失敗したあとは、古い絵を正しい絵に見せない
  x.img.hidden = !x.img.getAttribute("src");
  x.blank.hidden = !x.img.hidden;
  const drawing = Boolean(state.deck.drawing);
  if (x.blank.classList.contains("making") !== drawing) {      // 同じ間は書き直さない（明滅を頭に戻さない）
    x.blank.classList.toggle("making", drawing);
    x.blank.replaceChildren(...blankParts(drawing));
  }
  x.img.alt = item.hidden ? `非表示スライド: ${item.title}` : `${no} ページ目: ${item.title}`;
  x.more.setAttribute("aria-label", item.hidden ? `非表示スライド「${item.title}」の操作` : `${no} ページ目の操作`);
  x.li.classList.toggle("off", item.hidden);
  x.tag.hidden = !item.hidden;
  Live.fill(x, item.id, p, no);
  x.memo.show(item.memos);
  const rows = overlay && p && p.checked ? p.findings.filter((f) => f.rect && (!steps.length || f.at === stop)) : [];
  x.marks.replaceChildren(...rows.map((f) => {
    const m = el("i", { class: f.level }), [left, top, w, h] = f.rect;
    Object.assign(m.style, { left: `${(left - 6) / 19.2}%`, top: `${(top - 6) / 10.8}%`, width: `${(w + 12) / 19.2}%`, height: `${(h + 12) / 10.8}%` });
    return m;
  }));
}

// 見ているページの、帯の下からの位置。帯の高さ・窓の幅・ページの大きさが変わっても、ここへ戻す
let held = 0;
const fromHead = (li) => li.getBoundingClientRect().top - $("top").offsetHeight;
function hold() { const li = sheets.get(cur)?.li; if (li?.isConnected) held = fromHead(li); }
function nudge(by) { if (Math.abs(by) >= 1) { scrollBy(0, by); jumped = scrollY; } }
new ResizeObserver(() => { const li = sheets.get(cur)?.li; if (li?.isConnected) nudge(fromHead(li) - held); }).observe($("deck-pages"));

/** 中央に、全部のページを順に並べる。並べ替え・非表示の前後で、見ているページの画面の上の位置を変えない。 */
function render() {
  const d = state.deck, list = $("deck-pages"), kept = sheets.get(cur)?.li, was = kept?.isConnected ? fromHead(kept) : null;
  let no = 0;
  const rows = d.order.map((item) => { const x = sheet(item.id); fill(x, item, item.hidden ? 0 : ++no); x.li.classList.toggle("on", item.id === cur); return x.li; });
  for (const li of [...list.children]) if (!rows.includes(li)) { li.remove(); sheets.delete(li.dataset.id); }
  rows.forEach((li, i) => {
    if (list.children[i] === li) return;
    Live.moving(li.dataset.id);                        // 枠は、DOM の中で動かすと読み直される。位置は stopAt に残る
    list.insertBefore(li, list.children[i] || null);
  });
  if (was !== null && kept.isConnected) nudge(fromHead(kept) - was);
  Live.sync();
  hold();
}

/** 見ているページを決める。jump なら、中央をそのページまで動かす。 */
function choose(id, jump = true) {
  cur = id;
  if (jump) {
    const li = sheets.get(id)?.li;
    document.documentElement.style.setProperty("--head", `${$("top").offsetHeight}px`);
    if (li && !li.previousElementSibling) scrollTo(0, 0); else li?.scrollIntoView({ block: "start" });      // 先頭は、いちばん上
    jumped = scrollY;
    hold();
  }
  follow();
}

/** 左の一覧の印・隅の番号・URL・サーバが覚えるページを、見ているページに合わせる。 */
function follow() {
  const d = state.deck, item = entry(cur), p = visible(cur);
  if (!item) return;
  for (const [id, x] of sheets) x.li.classList.toggle("on", id === cur);
  if (!drag?.on) {
    const moved = shown.at !== cur;                    // 見ているページが、一覧の見えない所にあれば、そこだけ追いかける
    part("pages", { order: d.order, page: cur, drawing: d.drawing }, pagesList);
    shown.at = cur;
    if (moved) { const li = $("pages").querySelector("[aria-current]")?.closest("li"), box = $("pages"); if (li && (li.offsetTop < box.scrollTop || li.offsetTop + li.offsetHeight > box.scrollTop + box.clientHeight)) box.scrollTop = li.offsetTop - box.clientHeight / 3; }
  }
  $("where").textContent = p ? `${p.no} / ${d.pages.length}` : "非表示スライド";
  const at = `${cur} ${p?.no} ${stopAt.get(cur) || 0}`;
  if (at === noted) return;
  noted = at;                                          // 状態が届くたびには延ばさない（描き直しの間も、覚える）
  clearTimeout(later);
  later = setTimeout(remember, 300);                   // 動かし終わってから、1 回だけ
}

function remember() {
  const d = state?.deck, p = d && visible(cur);
  if (!d || !entry(cur)) return;
  // 非表示スライドは出力に無いので番号は動かさない。見ていることは、サーバに知らせる
  if (p && location.hash !== `#${p.no}`) history.replaceState(null, "", `#${p.no}`);
  const stops = Math.max(1, p?.steps.length || 0), stop = p ? Live.at(p.id, stops) : 0;
  const now = `${d.key} ${cur} ${stop} ${stops}`;
  if (now === told) return;
  told = now;
  const page = `${d.key} ${cur}`, turned = page !== viewed;      // 開いたときと、ページを切り替えたとき
  viewed = page;
  if (p) Object.assign(d, { page: p.id, stop, stops });
  send("page", { page: cur, stop, stops, ...(turned && { viewed: true }) });
}

/** いま読んでいる位置のページ。判定の線は、上の端（先頭）から下の端（末尾）へ、送った割合で動く（最初と最後のページも選べる）。 */
function locate() {
  const rows = [...$("deck-pages").children], max = document.documentElement.scrollHeight - innerHeight;
  if (!rows.length || max <= 0) return;
  const head = $("top").offsetHeight, at = head + (innerHeight - head) * Math.min(1, scrollY / max);
  const li = rows.filter((x) => x.getBoundingClientRect().top <= at).pop() || rows[0];
  if (li.dataset.id !== cur) { choose(li.dataset.id, false); hold(); }
}
let waiting = false;
addEventListener("scroll", () => {
  hold();
  if (jumped !== null && Math.abs(scrollY - jumped) < 2) return;
  jumped = null;
  if (waiting || !state?.deck) return;
  waiting = true;
  requestAnimationFrame(() => { waiting = false; locate(); });
}, { passive: true });

// ページのメモ。画面は集めるだけで、直すのは会話
/** 中央の 1 枚の下に置く、付けたメモと入力欄。入力欄は使い回すので、状態が届いても書きかけは消えない。 */
function memoBox(id) {
  const list = el("ul"), input = el("input", { maxlength: "500", placeholder: "直したいことを短く" }), ok = el("button", { type: "submit" }, "付ける");
  const close = () => { form.hidden = true; input.value = ""; };
  const form = el("form", { hidden: true, onsubmit: async (e) => {
    e.preventDefault();
    if (!input.value.trim() || ok.disabled) return;
    ok.disabled = true;                                   // 2 回押しても、1 件
    if (await send("memo", { page: id, text: input.value })) close();
    ok.disabled = false;
  } }, input, ok, el("button", { type: "button", onclick: close }, "やめる"));
  input.addEventListener("keydown", (e) => {
    if (e.isComposing || e.keyCode === 229) { if (e.key === "Enter") e.preventDefault(); return; }      // 変換の確定では送らない
    if (e.key === "Escape") { e.stopPropagation(); close(); }
  });
  let was = "[]";
  const show = (memos) => {
    const item = entry(id), name = item.hidden ? `非表示スライド「${item.title}」` : `${visible(id)?.no} ページ目`;
    input.setAttribute("aria-label", `${name}へのメモ`);
    const now = JSON.stringify(memos);
    if (now === was) return;
    was = now;
    list.replaceChildren(...memos.map((m) => el("li", {}, el("span", {}, m.text), el("button", { type: "button", "aria-label": `メモ「${m.text}」を消す`, onclick: () => send("memo", { done: m.id }) }, "消す"))));
  };
  return { box: el("div", { class: "memo" }, list, form), form, input, show };
}

/** そのページの下に、入力欄を出す。 */
function openMemo(id) {
  for (const [other, x] of sheets) if (other !== id && !x.memo.input.value) x.memo.form.hidden = true;
  const m = sheets.get(id)?.memo;
  if (!m) return;
  m.form.hidden = false;
  m.input.focus({ preventScroll: true });
  m.form.scrollIntoView({ block: "nearest" });
}
$("memo-add").onclick = () => openMemo(cur);
$("page-memo").onclick = () => {
  const id = marked, away = id !== cur;
  closePageMenu(false);
  showList(false);
  if (away) choose(id);
  openMemo(id);
};

const hide = (x, value) => send("op", { op: { do: "page-set", page: x.id, key: "hidden", value }, label: `「${x.title}」を${value ? "非表示スライドに設定" : "表示"}` });

/** 並びの at 番目（動かすページを抜いた並びで数える）へ動かす。書き込みは並べ替え（move）の 1 本。 */
async function reorder(id, at) {
  const d = state.deck, rest = d.order.filter((x) => x.id !== id), moving = d.order.find((x) => x.id === id);
  if (at < 0 || at > rest.length || d.order.indexOf(moving) === at) return;
  const after = at ? rest[at - 1].id : 0;
  rest.splice(at, 0, moving);
  const mine = pending = { key: d.key, ids: rest.map((x) => x.id), n: Infinity };
  draw();
  const got = await send("op", { op: { do: "move", page: id, after }, label: `「${moving.title}」を動かす` });
  if (got) mine.n = got.n; else { pending = null; shown = {}; }
}

const shift = (id, by) => reorder(id, state.deck.order.findIndex((x) => x.id === id) + by);

/** 送った並びが返るまでは、その並びで見せる。 */
function arrange(s) {
  const d = s.deck;
  if (!pending || !d || d.key !== pending.key || s.done >= pending.n) { pending = null; return; }   // その頼みが終わるまで
  const at = (x) => pending.ids.indexOf(x.id);
  d.order.sort((a, b) => at(a) - at(b));
  d.pages.sort((a, b) => at(a) - at(b));
  d.pages.forEach((p, i) => { p.no = i + 1; });
}

// 上の帯の高さは幅で変わる。一覧は、そのすぐ下に残す
new ResizeObserver(() => document.documentElement.style.setProperty("--head", `${$("top").offsetHeight}px`)).observe($("top"));

// 一覧の中の ↑↓ はページを送り、Alt を押しながらなら並べ替える
$("pages").addEventListener("keydown", (e) => {
  const by = { ArrowUp: -1, ArrowDown: 1 }[e.key], li = e.target.closest("li");
  if (!by || !li || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  const id = li.dataset.id;
  if (e.altKey) { shift(id, by); focusPage(id); return; }
  const order = state.deck.order, to = order[order.findIndex((x) => x.id === id) + by];
  if (to) { choose(to.id); focusPage(to.id); }
});

// つまんで動かす
$("pages").addEventListener("pointerdown", (e) => {
  const t = e.target.closest(".thumb");
  if (t && e.button === 0) drag = { id: t.closest("li").dataset.id, y: e.clientY, on: false, at: null };
});
addEventListener("pointermove", (e) => {
  if (!drag) return;
  if (!drag.on && Math.abs(e.clientY - drag.y) < 8) return;
  drag.on = true;
  e.preventDefault();
  const box = $("pages").getBoundingClientRect(), rows = [...$("pages").querySelectorAll("li")];
  if (e.clientY < box.top + 40) $("pages").scrollTop -= 20; else if (e.clientY > box.bottom - 40) $("pages").scrollTop += 20;
  const rest = rows.filter((x) => x.dataset.id !== drag.id);
  const at = rest.findIndex((x) => { const r = x.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
  drag.at = at < 0 ? rest.length : at;
  rows.forEach((x) => x.classList.remove("before", "after"));
  if (at < 0) rest[rest.length - 1]?.classList.add("after"); else rest[at].classList.add("before");
});
function drop(keep) {
  const g = drag;
  drag = null;
  if (!g || !g.on) return;
  $("pages").querySelectorAll("li").forEach((x) => x.classList.remove("before", "after"));
  dragged = true;                                       // 離した直後の click は、押したことにしない
  setTimeout(() => { dragged = false; });
  if (keep) reorder(g.id, g.at);
  delete shown.pages;
  draw();
}
addEventListener("pointerup", () => drop(true));
addEventListener("pointercancel", () => drop(false));
addEventListener("click", (e) => { if (dragged) { e.preventDefault(); e.stopPropagation(); } }, true);

// ページの操作のメニュー。小さな絵では右クリック（キーボードはメニューキーか Shift+F10。長押しで contextmenu を出すブラウザでは長押しも）、中央では右上の ⋮
let marked = "", opener = null;                              // メニューを開いているページの id と、開いた物
function openPageMenu(button, x, y, all) {
  drop(false);                                              // 長押し・Ctrl+クリックは、つまむ動きにしない
  marked = button.closest("li").dataset.id;
  opener = button;
  const page = entry(marked), box = $("page-menu");
  box.setAttribute("aria-label", `「${page.title}」の操作`);
  $("copy").hidden = $("save").hidden = !all;               // 右クリックは、非表示の切り替えだけ
  $("page-hide").textContent = page.hidden ? "スライドを表示" : "非表示スライドに設定";
  box.hidden = false;
  box.style.left = `${Math.max(4, Math.min(x, document.documentElement.clientWidth - box.offsetWidth - 4))}px`;
  box.style.top = `${Math.max(4, Math.min(y, innerHeight - box.offsetHeight - 4))}px`;
  box.querySelector("button:not([hidden])").focus({ preventScroll: true });
}
/** back なら、開いた所へ焦点を戻す。 */
function closePageMenu(back) {
  if ($("page-menu").hidden) return;
  $("page-menu").hidden = true;
  if (!back) return;
  if (opener?.classList.contains("thumb")) focusPage(marked); else opener?.focus({ preventScroll: true });
}
const below = (button) => { const r = button.getBoundingClientRect(); return [r.left + 24, r.top + 24]; };
$("pages").addEventListener("contextmenu", (e) => {
  const t = e.target.closest(".thumb");
  if (!t) return;                                           // ブラウザのメニューを止めるのは、小さな絵の上だけ
  e.preventDefault();
  openPageMenu(t, ...(e.clientX || e.clientY ? [e.clientX, e.clientY] : below(t)), false);
});
$("pages").addEventListener("keydown", (e) => {
  const t = e.target.closest(".thumb");
  if (!t || !(e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey))) return;
  e.preventDefault();                                       // 止めないと、ブラウザによっては contextmenu がもう一度来る
  openPageMenu(t, ...below(t), false);
});
$("page-hide").onclick = () => {
  const x = entry(marked);
  closePageMenu(true);
  if (x) hide(x, !x.hidden);
};
$("page-menu").addEventListener("keydown", (e) => {
  const all = [...$("page-menu").querySelectorAll("button:not([hidden])")], by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (by) { e.preventDefault(); all[(all.indexOf(document.activeElement) + by + all.length) % all.length].focus(); }
  else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePageMenu(true); }
});
$("page-menu").addEventListener("focusout", (e) => { if (!$("page-menu").contains(e.relatedTarget)) closePageMenu(false); });
$("page-menu").addEventListener("contextmenu", (e) => e.preventDefault());
addEventListener("pointerdown", (e) => { if (!$("page-menu").contains(e.target)) closePageMenu(false); }, true);
for (const name of ["blur", "resize", "wheel"]) addEventListener(name, () => closePageMenu(false));

// 右から出る引き出し（操作の履歴・検査の結果）
const when = (at) => at.replace(/^\d{4}-(\d\d)-(\d\d)T(\d\d:\d\d).*/, "$1/$2 $3");
/** そのページを、印を出せる段にする（いまの段に指摘が無ければ、最初の指摘の段）。 */
function toMarked(p) {
  const at = Live.at(p.id, Math.max(1, p.steps.length)), rows = p.findings.filter((f) => f.rect);
  if (p.steps.length && rows.length && !rows.some((f) => f.at === at)) stopAt.set(p.id, rows[0].at);
}
function historyBody(rows) {
  return [el("p", { class: "hint" }, "戻せるのは、いちばん新しい直しから 1 つずつ。戻した直しは、やり直せない。ファイルを直接書き換えた分は載らない。"),
    rows.length ? el("ol", {}, ...rows.map((h, i) => el("li", {}, el("time", { datetime: h.at }, when(h.at)), el("span", {}, h.say),
      i ? null : el("button", { type: "button", id: "undo", onclick: () => send("undo") }, "元に戻す")))) : el("p", {}, "直しはまだ無い。")];
}
function checksBody(pages) {
  const rows = pages.filter((p) => p.checked && p.findings.length);
  return [el("button", { type: "button", id: "overlay", "aria-pressed": String(overlay), onclick: () => { overlay = !overlay; if (overlay) rows.forEach(toMarked); delete shown.drawer; render(); drawer(); $("overlay").focus(); } }, overlay ? "検査の印を消す" : "検査の印を表示"),
    ...rows.map((p) => el("section", {}, el("h3", {}, el("button", { type: "button", onclick: () => { $("drawer").close(); if (overlay) { toMarked(p); render(); } choose(p.id); } }, `${p.no} ページ目: ${p.title}`)),
      el("ul", {}, ...p.findings.map((f) => el("li", { class: f.level }, (f.level === "error" ? "誤り。" : "注意。") + f.text))))),
    rows.length ? null : el("p", {}, "このページの検査の結果は無い。")];
}
function drawer() {
  const d = state?.deck;
  if (!$("drawer").open || !d) return;
  $("drawer-h").textContent = opened === "history" ? "操作の履歴" : "検査の結果";
  part("drawer", [opened, overlay, opened === "history" ? d.history : d.pages.map((p) => [p.id, p.no, p.checked, p.findings])],
    () => {
      const had = $("drawer-body").contains(document.activeElement);
      $("drawer-body").replaceChildren(...(opened === "history" ? historyBody(d.history) : checksBody(d.pages)).filter(Boolean));
      if (had) ($("undo") || $("drawer-close")).focus();           // 続けて戻せるように
    });
}
function openDrawer(kind) {
  opened = kind;
  delete shown.drawer;
  $("drawer").showModal();
  drawer();
  $("drawer-close").focus();
}
$("open-history").onclick = () => openDrawer("history");
$("alerts").onclick = () => openDrawer("checks");
$("drawer-close").onclick = () => $("drawer").close();
$("drawer").addEventListener("click", (e) => { if (e.target === $("drawer")) $("drawer").close(); });       // 外側（幕）を押した

// 狭い幅では、左の一覧は畳んで、帯のボタンで出す
function showList(open) {
  $("pages").classList.toggle("open", open);
  $("list-open").setAttribute("aria-expanded", String(open));
  if (open) focusPage(cur);
}
$("list-open").onclick = () => showList(!$("pages").classList.contains("open"));
addEventListener("keydown", (e) => { if (e.key === "Escape" && $("pages").classList.contains("open")) { showList(false); $("list-open").focus(); } });
addEventListener("pointerdown", (e) => { if (!e.target.closest("#pages, #list-open, #page-menu")) showList(false); });

const day = (sec) => new Date(sec * 1000).toLocaleDateString("sv-SE");           // 2026-01-31 の形
const cardItem = (text, run) => el("button", { type: "button", role: "menuitem", tabindex: "-1", onclick: (e) => { const box = e.target.closest("li"); openMenu(box, false); box.querySelector(".more").focus(); run(); } }, text);
const onCard = (k, what, value) => send("card", { do: what, deck: k.key, value });

/** カードの右上の ⋮。開いた中身は、そのカードの中に持つ。 */
function cardMenu(k) {
  return [
    el("button", { type: "button", class: "more", "aria-label": `「${k.title}」の操作`, "aria-haspopup": "menu", "aria-expanded": "false", onclick: (e) => { const box = e.target.closest("li"); openMenu(box, box.querySelector(".menu").hidden); } }, "⋮"),
    el("div", { class: "menu", role: "menu", "aria-label": `「${k.title}」の操作`, hidden: true },
      cardItem("題名の変更", () => retitle(k)),
      k.alone ? null : cardItem("複製", async () => { const got = await onCard(k, "copy"); if (got) location.assign(address(got.key)); }),
      cardItem(k.pinned ? "ピン留めを解除" : "ピン留め", () => onCard(k, "pin", !k.pinned)),
      cardItem(k.archived ? "アーカイブから戻す" : "アーカイブ", () => onCard(k, "archive", !k.archived)),
      k.alone ? null : cardItem("削除", () => remove(k)))];
}

function setMenu(box, open) {
  box.querySelector(".menu").hidden = !open;
  box.querySelector(".more").setAttribute("aria-expanded", String(open));
}
/** 開くのは 1 枚だけ。box が null なら全部閉じる。 */
function openMenu(box, open) {
  for (const x of document.querySelectorAll(".decks li")) setMenu(x, open && x === box);
  if (open) box.querySelector('[role="menuitem"]').focus();
}

/** 確かめの窓を開き、「決める」で閉じたときだけ then を呼ぶ。 */
function confirmIn(dialog, then) {
  dialog.returnValue = "";
  dialog.onclose = () => { if (dialog.returnValue === "ok") then(); };
  dialog.showModal();
}
function retitle(k) {
  $("rename-to").value = k.title;
  confirmIn($("rename"), () => onCard(k, "rename", $("rename-to").value));
  $("rename-to").select();
}
function remove(k) {
  $("remove-title").textContent = `「${k.title}」`;
  confirmIn($("remove"), () => onCard(k, "trash"));
}

function cards(list, rows) {
  list.replaceChildren(...rows.map((k) => el("li", {}, el("a", { href: address(k.key) },
    k.image ? el("img", { src: k.image, alt: "", loading: "lazy" }) : blankOf(k.drawing),
    el("b", {}, k.title), el("span", { class: "foot" }, el("span", {}, `${day(k.updated)}・${k.pages} ページ${k.archived ? "・アーカイブ" : ""}`),
      KINDS[k.kind] ? el("span", { class: "kind", "data-kind": k.kind }, KINDS[k.kind]) : null)), ...cardMenu(k))));
}

/** 一覧。トップはピン留めと、ほかの新しい順の 10 件。すべての資料は題名・名前で絞って 24 件ずつ。 */
function list() {
  const all = state.decks, word = find.trim().toLowerCase();
  const live = all.filter((k) => !k.archived || (ALL && withArchived)), pins = ALL ? [] : live.filter((k) => k.pinned);
  const hit = ALL ? live.filter((k) => !word || `${k.title}\n${k.key}`.toLowerCase().includes(word)) : live.filter((k) => !k.pinned);
  skip = Math.max(0, Math.min(skip, Math.floor((hit.length - 1) / PER) * PER));
  const rows = hit.slice(ALL ? skip : 0, ALL ? skip + PER : RECENT);
  part("pins", pins, (x) => cards($("pins"), x));
  $("pinned").hidden = !pins.length;
  $("recent-h").hidden = ALL || !rows.length;
  part("decks", rows, (x) => cards($("decks"), x));
  $("none").hidden = rows.length > 0 || pins.length > 0 || (!ALL && all.length > 0);
  $("none").textContent = all.length ? "条件に合う資料は無い。" : "会話で「資料を作って」と頼む。";
  $("all").hidden = ALL || !all.length;
  $("tools-all").hidden = !ALL;
  $("total").textContent = `${hit.length} 件${hit.length ? `（${skip + 1}–${skip + rows.length} 件目）` : ""}`;
  $("paging").hidden = !ALL || hit.length <= PER;
  $("before").disabled = !skip;
  $("after").disabled = skip + PER >= hit.length;
  $("page-of").textContent = `${skip / PER + 1} / ${Math.ceil(hit.length / PER)} ページ`;
}

/** 絞り込みと位置は URL に残す（開き直しても同じ一覧になる）。 */
function relist() {
  const p = new URLSearchParams({ ...(find && { q: find }), ...(withArchived && { archived: 1 }), ...(skip && { offset: skip }) }).toString();
  history.replaceState(null, "", `/slides${p ? `?${p}` : ""}`);
  if (state) list();
}

function draw() {
  arrange(state);
  const s = state, d = s.deck, empty = !d || !d.pages.length;
  line();
  $("title").textContent = d ? d.title : KEY || (ALL ? "すべての資料" : "");
  document.title = d ? `${d.title} - Quick Slide` : "Quick Slide";
  document.querySelector("header").hidden = !KEY && !ALL;                      // トップは、挿絵の欄が顔
  $("room").classList.toggle("empty", empty);
  $("view").hidden = empty;
  $("list-open").hidden = !KEY || empty;
  $("room").classList.toggle("home", !KEY);
  $("home").hidden = Boolean(KEY);
  $("hero").hidden = Boolean(KEY) || ALL;
  $("back").hidden = !KEY && !ALL;
  if (!KEY) list();
  if (d && d.wrong) failed = failed || `資料が読めない: ${d.wrong}`;
  else if (failed.startsWith("資料が読めない")) failed = "";
  line();
  $("bar").hidden = !KEY;
  if (empty) { $("memo-next").hidden = true; wanted = null; got(); return; }
  const first = !cur;
  if (!entry(cur)) cur = (asked && d.pages[Math.min(asked, d.pages.length) - 1]?.id) || d.page;
  asked = 0;
  render();
  const memos = d.order.reduce((n, x) => n + x.memos.length, 0);
  $("memo-next").hidden = !memos;
  part("memos", memos, (n) => { $("memo-next").textContent = `メモ ${n} 件。会話で「メモを直して」と言う`; });
  if (first) choose(cur); else follow();
  part("fill", d.empty, (x) => { $("fill").hidden = !x.length; $("fill").textContent = `描いていない絵を描く（${x.join("・")} ページ目）`; });
  drawer();
  got();
}

const FORMATS = { pdf: "PDF", pptx: "PPTX", html: "HTML", mp4: "動画" };
const named = (label) => `${label}${/[A-Z]$/.test(label) ? " " : ""}を`;       // 「PDF を」「動画を」

/** 選んだ形式が出来ていれば、開く・保存の入口を出す。 */
function got() {
  const s = state, d = s.deck;
  if (wanted && (!d || d.key !== wanted.key)) wanted = null;
  const file = wanted && s.done >= wanted.n && d.files.find((f) => f.name === `deck.${wanted.format}`);
  const label = file && FORMATS[wanted.format];
  part("got", file ? [file.url, label, d.title, d.stamp] : null, (x) => $("got").replaceChildren(...(x
    ? [el("a", { href: `${x[0]}?v=${x[3]}`, target: "_blank", rel: "noopener" }, `${named(x[1])}開く`), el("a", { href: `${x[0]}?v=${x[3]}`, download: `${x[2]}.${x[0].split(".").pop()}` }, `${named(x[1])}保存する`)] : [])));
}

/** 出来ていて古くなければそのまま渡し、無ければ書き出してから渡す。 */
async function give(format) {
  const d = state.deck, key = d.key;
  if (!state.busy && !state.waiting && d.files.some((f) => f.name === `deck.${format}`)) { wanted = { key, format, n: 0 }; got(); return tell(`${FORMATS[format]} はできている`); }
  const mine = wanted = { key, format, n: Infinity };
  got();
  if (format === "html") { mine.n = 0; return got(); }
  const r = await send("export", { format });
  if (r) mine.n = r.n;
}

/** 無い名前の URL。一覧へ戻る道を出して、待つのをやめる。 */
function missing(text) {
  $("missing").hidden = false;
  $("missing").firstChild.textContent = `${text}。`;
  $("room").className = "empty home";
  for (const id of ["view", "home", "hero"]) $(id).hidden = true;
  $("back").hidden = false;
  $("title").textContent = "資料が無い";
  document.title = "Quick Slide";
  $("say").replaceChildren();
}

async function watch() {
  for (;;) {
    try {
      const r = await fetch(`/api/state?since=${state ? state.v : 0}${KEY && `&deck=${encodeURIComponent(KEY)}`}`);
      const got = await r.json();
      if (r.status === 404 && KEY) return missing(got.error);
      if (!r.ok) throw new Error(got.error);
      if (KEY && got.deck?.key !== KEY) return missing(`資料「${KEY}」が無い`);
      if (!KEY) got.deck = null;
      if (!state) failed = "";
      if (failed.startsWith("画面のサーバに")) failed = "";
      const was = state && state.deck && state.deck.key;
      if (!state || got.busy || got.done !== state.done) note = "";
      state = got;
      draw();
      if (got.deck && was && got.deck.key !== was) { cur = ""; scrollTo(0, 0); }          // 別の資料が開いたら、上から
    } catch {
      failed = "画面のサーバにつながらない。止まっていれば、もう一度起こす";
      line();
      state = state && { ...state, v: 0 };
      await new Promise((ok) => setTimeout(ok, 1500));
    }
  }
}

/** 開くボタンと項目の並び。矢印で選び、Esc で閉じる。閉じる・開く の関数を返す。 */
function dropdown(button, list) {
  const box = button.parentElement, items = () => [...list.querySelectorAll('[role="menuitem"]:not(:disabled)')].filter((x) => !x.closest("[hidden]"));
  const set = (open) => {
    list.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    if (open) items()[0]?.focus();
  };
  button.onclick = () => set(list.hidden);
  box.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    const all = items(), at = all.indexOf(document.activeElement), by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (by) { e.preventDefault(); all[(at + by + all.length) % all.length].focus(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); set(false); button.focus(); }
  });
  box.addEventListener("focusout", (e) => { if (e.relatedTarget && !box.contains(e.relatedTarget)) set(false); });
  addEventListener("click", (e) => { if (!box.contains(e.target)) set(false); });
  addEventListener("blur", () => set(false));                                       // 枠（スライド）を押したときも閉じる
  return set;
}
const appMenu = dropdown($("app-menu"), $("app-list"));
// 「エクスポート」は、その場で下に開く（狭い幅でもはみ出さない）
function exports(open) {
  $("exports").hidden = !open;
  $("export-menu").setAttribute("aria-expanded", String(open));
}
$("export-menu").onclick = () => { exports($("exports").hidden); if (!$("exports").hidden) $("exports").querySelector("button").focus(); };
$("app-list").addEventListener("keydown", (e) => {
  if (e.key === "ArrowRight" && e.target === $("export-menu")) { e.preventDefault(); if ($("exports").hidden) $("export-menu").click(); }
  else if ((e.key === "ArrowLeft" || e.key === "Escape") && !$("exports").hidden) { e.preventDefault(); e.stopPropagation(); exports(false); $("export-menu").focus(); }
});
$("app-menu").addEventListener("click", () => exports(false));
$("app-list").addEventListener("click", (e) => { const x = e.target.closest('[role="menuitem"]'); if (x && x !== $("export-menu")) { appMenu(false); $("app-menu").focus(); } });

function tell(text) { note = text; line(); }
/** メニューを閉じて、そのページの画像（書き出しと同じ絵）を返す。まだ無ければ、そう言って null。 */
function picture() {
  const d = state.deck, item = entry(marked), p = visible(marked);
  closePageMenu(true);
  const url = p ? p.image : item?.image;
  if (!url || (p && !p.checked)) { tell(p ? "描き直しの途中なので、終わってからもう一度選ぶ" : "このページの画像が無い"); return null; }
  return { url, label: p ? `${p.no} ページ目` : "非表示スライド", file: `${d.title}-${p?.no || item.id}.png` };
}
const download = (href, name) => el("a", { href, download: name }).click();
function savePage() {
  const x = picture();
  if (!x) return;
  download(x.url, x.file);
  tell(`${x.label}の画像を保存した`);
}
/** クリップボードへ。許されない場では、画像を保存する。 */
async function copyPage() {
  const x = picture();
  if (!x) return;
  const png = fetch(x.url).then((r) => { if (!r.ok) throw new Error("画像が無い"); return r.blob(); });
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);        // 押した直後に呼ぶ（待ってからだと、断るブラウザがある）
    tell(`${x.label}の画像をコピーした`);
  } catch {
    try {
      const url = URL.createObjectURL(await png);
      download(url, x.file);
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      tell(`このブラウザではコピーできないので、${x.label}の画像を保存した`);
    } catch { tell(`${x.label}の画像をコピーも保存もできなかった。少し待ってもう一度選ぶ`); }
  }
}
$("save").onclick = savePage;
$("copy").onclick = copyPage;
$("stop").onclick = () => send("stop");

/** 書き出した 1 枚の HTML を、いまのページから全画面で開く。再生の仕組みは、資料の中の物をそのまま使う。 */
function startShow() {
  const d = state.deck, at = d.order.findIndex((x) => x.id === cur);            // 非表示スライドを見ているときは、次の表示するページから
  const next = [...d.order.slice(at), ...d.order.slice(0, at).reverse()].find((x) => !x.hidden);
  const p = next && visible(next.id);
  if (showing || !p || !d.url) return;
  const f = el("iframe", { title: "スライドショー", sandbox: "allow-scripts", allow: "fullscreen" });
  f.src = `${d.url}?v=${d.stamp}&show=1#${p.out}`;
  Live.drop();
  render();
  showing = { frame: f, at: p.out };
  $("showing").prepend(f);
  $("showing").hidden = false;
  $("showing").requestFullscreen?.().catch(() => { /* 全画面にできない場では、窓いっぱいに出す */ });
  f.onload = () => { f.blur(); f.focus(); };             // 読み込みのあとに当て直さないと、キーが枠に届かない
}
function endShow() {
  if (!showing) return;
  const { frame: f, at } = showing;
  showing = null;
  if (document.fullscreenElement) document.exitFullscreen();
  f.remove();
  $("showing").hidden = true;
  const p = state.deck?.pages.find((x) => x.out === at);
  if (p) choose(p.id);                                    // 終えたページへ
  $("app-menu").focus();
}
$("show").onclick = startShow;                  // 押した直後に呼ぶ（全画面は、利用者の操作からだけ）
$("leave").onclick = endShow;
addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) endShow(); });
addEventListener("keydown", (e) => { if (e.key === "Escape") endShow(); });
$("fill").onclick = () => send("fill");
$("exports").onclick = (e) => { const f = e.target.closest("[data-format]"); if (f) give(f.dataset.format); };
$("search").value = find;
$("with-archived").setAttribute("aria-pressed", String(withArchived));
$("with-archived").onclick = () => { withArchived = !withArchived; $("with-archived").setAttribute("aria-pressed", String(withArchived)); skip = 0; relist(); };
for (const d of [$("rename"), $("remove")]) d.querySelector('button[type="button"]').onclick = () => d.close();
$("home").addEventListener("keydown", (e) => {                      // ⋮ の中は矢印で選び、Esc で閉じる
  const box = e.target.closest(".decks li"), list = box?.querySelector(".menu");
  if (!list || list.hidden) return;
  const all = [...list.querySelectorAll('[role="menuitem"]')], by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (by) { e.preventDefault(); all[(all.indexOf(document.activeElement) + by + all.length) % all.length].focus(); }
  else if (e.key === "Escape") { e.preventDefault(); openMenu(box, false); box.querySelector(".more").focus(); }
});
$("home").addEventListener("focusout", (e) => { const box = e.target.closest(".decks li"); if (box && e.relatedTarget && !box.contains(e.relatedTarget)) setMenu(box, false); });
addEventListener("click", (e) => { if (!e.target.closest(".decks li > .more, .decks .menu")) openMenu(null, false); });
$("search").oninput = () => { clearTimeout(typing); typing = setTimeout(() => { find = $("search").value; skip = 0; relist(); }, 250); };
$("before").onclick = () => { skip -= PER; relist(); };
$("after").onclick = () => { skip += PER; relist(); };
addEventListener("message", (e) => {                                   // スライドショーの中で送ったページと、終える合図
  const m = e.data;
  if (!showing || !m || e.source !== showing.frame.contentWindow) return;
  if (m.qs === "move") showing.at = m.page;
  if (m.qs === "leave") endShow();
});
addEventListener("hashchange", () => {
  const n = Number(/^#(\d+)$/.exec(location.hash)?.[1] || 0), p = n && state?.deck?.pages[n - 1];
  if (p) choose(p.id);
});
watch();

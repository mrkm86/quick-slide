// 画面は状態（/api/state）を映すだけ。変わるのを待って（長い待ち）、変わった所だけを書き直す。押したことは /api/… に送り、結果は状態で返ってくる。
"use strict";
const $ = (id) => document.getElementById(id);
const frame = $("frame");
// どの画面かは URL で決まる。/ はトップ、/slides はすべての資料、/slides/<名前> はその資料（末尾の #4 で 4 ページ目）
const KEY = location.pathname.startsWith("/slides/") ? decodeURIComponent(location.pathname.slice(8).replace(/\/$/, "")) : "";
const ALL = !KEY && location.pathname.startsWith("/slides");
const RECENT = 10, PER = 24;                                       // トップに並べる数と、すべての資料の 1 ページの数
const address = (key) => `/slides/${key.split("/").map(encodeURIComponent).join("/")}`;
let asked = Number(/^#(\d+)$/.exec(location.hash)?.[1] || 0);
const query = new URLSearchParams(location.search);
let find = query.get("q") || "", skip = Number(query.get("offset")) || 0, typing = 0, withArchived = query.get("archived") === "1";
let state = null, shown = {}, overlay = false, shownUrl = "", shownKey = "", failed = "", going = 0;      // going: 枠に開かせた、まだ着いていないページ
let want = null;                                                                              // 画面で最後に開いたページ。サーバが追いつくまで、届いた古い状態で戻さない
let peek = null, peekKey = "";                                                                // 隠したページを見ている間の id（サーバの「いまのページ」は、出るページのまま）
let pending = null, drag = null, dragged = false, showing = null, note = "", wanted = null;             // wanted: 選んだ書き出し {format, n}。出来たら、帯の下に入口を出す。note: 次に状態が変わるまで出す 1 行                                             // pending: 送ったがまだ返っていない並び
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
    if (d && (d.errors || d.warnings)) alerts = [d.errors && `検査の誤り ${d.errors} 件`, d.warnings && `注意 ${d.warnings} 件`].filter(Boolean).join("・");
  }
  const now = JSON.stringify([text, alerts]);
  if (shown.say !== now) { shown.say = now; $("say").replaceChildren(text, ...(alerts ? [el("strong", {}, ` ${alerts}`)] : [])); }      // 同じ文は書き直さない（読み上げが繰り返さないように）
  $("say").classList.toggle("ng", bad);
  $("note").classList.toggle("busy", Boolean(s && (s.busy || s.waiting)));
  $("stop").hidden = !(s && s.busy);
  $("show").disabled = !(d && d.url) || Boolean(s.busy) || s.waiting > 0;      // 描き直しの前の資料には、隠したページが残っている
  $("export-menu").disabled = !(d && d.pages.length);
  document.querySelector('[data-format="html"]').disabled = !(d && d.url);
  document.querySelector('[data-format="mp4"]').hidden = !(d && d.video);
}

const now = () => state.deck && state.deck.pages.find((p) => p.id === state.deck.page);

function place() {
  const d = state.deck, p = now();
  if (p && !d.url && shownUrl && shownKey === d.key && (state.busy || state.waiting)) return;          // 作り直しの間（書き出し・直し）は、前の表示を残す
  if (!p || !d.url) { frame.hidden = true; shownUrl = ""; return; }
  shownKey = d.key;
  frame.hidden = false;
  const base = new URL(`${d.url}?v=${d.stamp}&frame=1${overlay ? "&check=marks" : ""}`, location.href).href, to = `${base}#${p.out}${d.stop ? "." + d.stop : ""}`;
  if (to === shownUrl) return;
  going = p.out;
  if (shownUrl.split("#")[0] === base) frame.contentWindow.location.replace(to);      // 同じ資料の中の移動は、読み直さない
  else frame.src = to;
  shownUrl = to;
}

function thumb(x) {
  if (!x.image && !thumbs.has(x.id)) return el("span", { class: "blank" }, x.hidden ? "隠したページ" : "まだ描いていない");
  if (!thumbs.has(x.id)) thumbs.set(x.id, el("img", { alt: "", draggable: "false" }));
  const img = thumbs.get(x.id);
  if (x.image && img.getAttribute("src") !== x.image) img.src = x.image;
  return img;
}

function pagesList() {
  const d = state.deck, was = document.activeElement, held = $("pages").contains(was) && was.closest("li").dataset.id;
  let no = 0;
  const sel = peek || d.page;
  $("pages").replaceChildren(el("ol", {}, ...d.order.map((x) => {
    const n = x.hidden ? 0 : ++no;
    return el("li", { "data-id": x.id, class: x.hidden ? "off" : "" },
      el("button", { type: "button", class: "thumb", "aria-label": x.hidden ? `隠したページ: ${x.title}` : `${n} ページ目を開く: ${x.title}`, "aria-current": x.id === sel ? "page" : null, "aria-keyshortcuts": "ArrowUp ArrowDown Alt+ArrowUp Alt+ArrowDown Shift+F10", "aria-describedby": "how", onclick: () => choose(x) },
        el("span", { class: "no" }, n ? String(n) : ""), thumb(x)));
  })));
  if (held) focusPage(held);
}

function focusPage(id) {
  const li = [...$("pages").querySelectorAll("li")].find((x) => x.dataset.id === id);
  if (!li) return;
  li.querySelector("button").focus({ preventScroll: true });
  li.scrollIntoView({ block: "nearest" });
}

/** 返事を待たずに、見ているページを移す（続けて押しても、進む）。 */
function go(id) {
  const d = state.deck, was = peek;
  peek = null;
  if (id !== d.page || was) { if (id !== d.page) { d.page = id; d.stop = 0; d.stops = 1; } draw(); }
  const mine = want = { id };
  send("page", { page: id }).then(() => setTimeout(() => { if (want === mine) want = null; }, 1000));
}

/** 一覧で選ぶ。隠したページは出力の HTML に無いので、控えの絵を中央に出すだけにする。 */
function choose(x) {
  if (!x.hidden) return go(x.id);
  peek = x.id;
  draw();
}
const selected = () => state.deck.order.find((x) => x.id === (peek || state.deck.page));

/** 並びで from から by の向きにある、次の出るページ。 */
function beside(from, by) {
  const order = state.deck.order;
  for (let i = order.findIndex((x) => x.id === from) + by; order[i]; i += by) if (!order[i].hidden) return order[i];
  return null;
}

const hide = (x, value) => send("op", { op: { do: "page-set", page: x.id, key: "hidden", value }, label: `「${x.title}」を${value ? "隠す" : "出す"}` });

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
  if (to) { choose(to); focusPage(to.id); }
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

// 小さな絵の右クリック（キーボードはメニューキーか Shift+F10。長押しで contextmenu を出すブラウザでは長押しも）: 隠す・出す
let marked = "";                                            // メニューを開いているページの id
function openPageMenu(button, x, y) {
  drop(false);                                              // 長押し・Ctrl+クリックは、つまむ動きにしない
  marked = button.closest("li").dataset.id;
  const page = state.deck.order.find((p) => p.id === marked), box = $("page-menu");
  box.setAttribute("aria-label", `「${page.title}」の操作`);
  $("page-hide").textContent = page.hidden ? "このページを出す" : "このページを隠す";
  box.hidden = false;
  box.style.left = `${Math.max(4, Math.min(x, document.documentElement.clientWidth - box.offsetWidth - 4))}px`;
  box.style.top = `${Math.max(4, Math.min(y, innerHeight - box.offsetHeight - 4))}px`;
  $("page-hide").focus({ preventScroll: true });
}
/** back なら、開いた小さな絵へ焦点を戻す。 */
function closePageMenu(back) {
  if ($("page-menu").hidden) return;
  $("page-menu").hidden = true;
  if (back) focusPage(marked);
}
const below = (button) => { const r = button.getBoundingClientRect(); return [r.left + 24, r.top + 24]; };
$("pages").addEventListener("contextmenu", (e) => {
  const t = e.target.closest(".thumb");
  if (!t) return;                                           // ブラウザのメニューを止めるのは、小さな絵の上だけ
  e.preventDefault();
  openPageMenu(t, ...(e.clientX || e.clientY ? [e.clientX, e.clientY] : below(t)));
});
$("pages").addEventListener("keydown", (e) => {
  const t = e.target.closest(".thumb");
  if (!t || !(e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey))) return;
  e.preventDefault();                                       // 止めないと、ブラウザによっては contextmenu がもう一度来る
  openPageMenu(t, ...below(t));
});
$("page-hide").onclick = () => {
  const x = state.deck.order.find((p) => p.id === marked);
  closePageMenu(true);
  if (x) hide(x, !x.hidden);
};
$("page-menu").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePageMenu(true); } });
$("page-menu").addEventListener("focusout", (e) => { if (!$("page-menu").contains(e.relatedTarget)) closePageMenu(false); });
$("page-menu").addEventListener("contextmenu", (e) => e.preventDefault());
addEventListener("pointerdown", (e) => { if (!$("page-menu").contains(e.target)) closePageMenu(false); }, true);
for (const name of ["blur", "resize", "wheel"]) addEventListener(name, () => closePageMenu(false));

function findings(p) {
  const rows = p.checked ? p.findings : [];
  $("checks").hidden = !rows.length;
  $("findings").replaceChildren(...rows.map((f) => el("li", { class: f.level }, (f.level === "error" ? "誤り。" : "注意。") + f.text)));
  if (!rows.length && overlay) $("overlay").onclick();
}

function ideas(x) {
  $("ideas").hidden = !x;
  if (!x) return;
  $("ideas").replaceChildren(el("h2", {}, `直しの案: ${x.asked}`), ...x.options.map((o) => el("button", { type: "button", "aria-pressed": String(o.no === x.chosen), onclick: () => send("pick", { no: o.no }) },
    el("span", { class: "no" }, String(o.no)), el("span", {}, `番の案にする: ${o.title}${o.no === x.chosen ? "（いま入っている）" : ""}`))));
}

/** 見ている隠したページの、中央の絵と操作。出されたら（ほかの所からでも）、そのページを開く。 */
function peeking() {
  const d = state.deck;
  if (peek && (!d || d.key !== peekKey || !d.order.some((x) => x.id === peek))) peek = null;
  const x = peek && d.order.find((y) => y.id === peek);
  if (x && !x.hidden) return go(x.id);
  $("still").hidden = !x || !x.image;
  if (x && x.image && $("still").getAttribute("src") !== x.image) $("still").src = x.image;
  if (x) $("still").alt = `隠したページの見た目: ${x.title}`;
  $("no-still").hidden = !x || !!x.image;
  $("frame").classList.toggle("away", !!x);                          // 枠は読み直さないように、残したまま見えなくする
  $("hide-this").textContent = x ? "このページを出す" : "このページを隠す";
  $("ask").querySelector("button[type=submit]").disabled = !!x;        // 「このページ」が別のページを指さないように
  $("ask-off").hidden = !x;
  return x;
}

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
    k.image ? el("img", { src: k.image, alt: "", loading: "lazy" }) : el("span", { class: "blank" }, "絵はまだ無い"),
    el("b", {}, k.title), el("span", {}, `${day(k.updated)}・${k.pages} ページ${k.archived ? "・アーカイブ" : ""}`)), ...cardMenu(k))));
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
  const s = state, d = s.deck, p = now(), empty = !d || !d.pages.length;
  line();
  $("title").textContent = d ? d.title : KEY || (ALL ? "すべての資料" : "");
  document.title = `${$("title").textContent || "Quick Slide"} — スライドの画面`;
  document.querySelector("header").hidden = !KEY && !ALL;                      // トップは、挿絵の欄が顔
  $("room").classList.toggle("empty", empty);
  $("view").hidden = empty;
  $("tools").hidden = empty;
  $("room").classList.toggle("home", !KEY);
  $("home").hidden = Boolean(KEY);
  $("hero").hidden = Boolean(KEY) || ALL;
  $("back").hidden = !KEY && !ALL;
  if (!KEY) list();
  part("told", s.told, (x) => $("told").replaceChildren(...[...x].reverse().map((t) => el("li", { class: t.ok ? "" : "ng" }, el("b", {}, t.asked), t.said))));
  $("hands").textContent = `文を考える手: ${s.writer || "無し"}。絵を描く手: ${s.painter}。書き込みは作業フォルダの中だけ。`;
  if (d && d.wrong) failed = failed || `資料が読めない: ${d.wrong}`;
  else if (failed.startsWith("資料が読めない")) failed = "";
  line();
  if (d) peekKey = peek ? peekKey || d.key : d.key;
  $("bar").hidden = !KEY;
  if (empty) { peek = null; wanted = null; got(); place(); return; }
  if (!drag?.on) {
    const sel = peek || d.page, moved = shown.at !== sel;   // 選んだページが、一覧の見えない所にあれば、そこだけ追いかける
    part("pages", { order: d.order, page: sel }, pagesList);
    shown.at = sel;
    if (moved) $("pages").querySelector("[aria-current]")?.closest("li").scrollIntoView({ block: "nearest" });
  }
  if (KEY && !peek && !asked && location.hash !== `#${p.no}`) history.replaceState(null, "", `#${p.no}`);
  part("ideas", d.ideas, ideas);
  const x = peeking();
  part("findings", x ? { findings: [], checked: false } : { no: p.no, findings: p.findings, checked: p.checked }, findings);
  part("where", [p.no, d.pages.length, d.stop, d.stops, x && x.id, x && !beside(x.id, -1), x && !beside(x.id, 1)], ([no, n, stop, stops, off, first, last]) => {
    // 数えるのは出るページだけ（PDF のページ番号と同じ）
    $("count").textContent = off ? "隠したページ" : `${no} / ${n}`;
    $("count-said").textContent = off ? "隠したページ（出力に入らない）" : `${n} ページ中 ${no} ページ目${stops > 1 ? `（${stops} 段中 ${stop + 1}）` : ""}`;
    $("prev").disabled = off ? first : no === 1;
    $("next").disabled = off ? last : no === n;
    $("step").hidden = !!off || stops < 2;
    $("step").textContent = `${stop < stops - 1 ? "次の段を出す" : "最初の段に戻す"}（${stop + 1} / ${stops}）`;
  });
  part("undo", d.undo, (x) => { $("undo").disabled = !x; $("undo").replaceChildren("元に戻す", el("small", {}, x ? `戻るもの: ${x}` : "戻せる直しは無い")); });
  part("fill", d.empty, (x) => { $("fill").hidden = !x.length; $("fill").textContent = `描いていない絵を描く（${x.join("・")} ページ目）`; });
  got();
  place();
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
      if (!state || got.v !== state.v) note = "";
      if (want && got.deck) {
        if (got.deck.page === want.id) want = null;
        else if (got.deck.pages.some((p) => p.id === want.id)) Object.assign(got.deck, { page: want.id, stop: 0, stops: 1 });
        else want = null;
      }
      state = got;
      draw();
      if (asked && got.deck?.pages.length) { const p = got.deck.pages[Math.min(asked, got.deck.pages.length) - 1]; asked = 0; go(p.id); }
      if (got.deck && got.deck.key !== was) scrollTo(0, 0);          // 新しい資料が開いたら、上から見せる
    } catch {
      failed = "画面のサーバにつながらない。止まっていれば、もう一度起こす";
      line();
      state = state && { ...state, v: 0 };
      await new Promise((ok) => setTimeout(ok, 1500));
    }
  }
}

const move = (by) => { const to = beside(peek || state.deck.page, by); if (to) go(to.id); };
let turned = 0;
$("still").addEventListener("wheel", (e) => {                           // 隠したページの絵の上でも、ホイールで前後へ
  if (e.ctrlKey || !e.deltaY) return;
  e.preventDefault();
  if (e.timeStamp - turned > 300) move(e.deltaY > 0 ? 1 : -1);
  turned = e.timeStamp;
}, { passive: false });
// このページの操作（⋮）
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
const menu = dropdown($("menu"), $("menu-list")), appMenu = dropdown($("app-menu"), $("app-list"));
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
/** メニューを閉じて、見ているページの画像（書き出しと同じ絵）を返す。まだ無ければ、そう言って null。 */
function picture() {
  const d = state.deck, p = peek ? selected() : now();
  menu(false);
  $("menu").focus();
  if (!p || !p.image || (!peek && !p.checked)) { tell(peek ? "このページの画像はまだ無い" : "描き直しの途中なので、終わってからもう一度選ぶ"); return null; }
  return { url: p.image, label: peek ? "隠したページ" : `${p.no} ページ目`, file: `${d.title}-${p.no || p.id}.png` };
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
$("hide-this").onclick = () => { const x = selected(); menu(false); $("menu").focus(); if (x) hide(x, !x.hidden); };
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
$("step").onclick = () => { const d = state.deck; send("page", { page: d.page, stop: d.stop < d.stops - 1 ? d.stop + 1 : 0, stops: d.stops }); };
$("overlay").onclick = () => { overlay = !overlay; $("overlay").setAttribute("aria-pressed", String(overlay)); $("overlay").textContent = overlay ? "検査を消す" : "検査を重ねて見る"; place(); };
$("stop").onclick = () => send("stop");

/** 書き出した 1 枚の HTML を、いまのページから全画面で開く。再生の仕組みは、資料の中の物をそのまま使う。 */
function startShow() {
  const d = state.deck, next = peek && (beside(peek, 1) || beside(peek, -1));      // 隠したページを見ているときは、次の出るページから
  const p = next ? d.pages.find((x) => x.id === next.id) : now();
  if (showing || !p || !d.url) return;
  const f = el("iframe", { title: "スライドショー", sandbox: "allow-scripts", allow: "fullscreen" });
  f.src = `${d.url}?v=${d.stamp}&show=1#${p.out}`;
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
  if (p) go(p.id);                                        // 終えたページを開いておく
  $("app-menu").focus();
}
$("show").onclick = startShow;                  // 押した直後に呼ぶ（全画面は、利用者の操作からだけ）
$("leave").onclick = endShow;
addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) endShow(); });
addEventListener("keydown", (e) => { if (e.key === "Escape") endShow(); });
$("undo").onclick = () => send("undo");
$("fill").onclick = () => send("fill");
$("exports").onclick = (e) => { const f = e.target.closest("[data-format]"); if (f) give(f.dataset.format); };
$("ask").onsubmit = async (e) => { e.preventDefault(); if (await send("say", { text: $("ask-text").value })) $("ask-text").value = ""; };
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
addEventListener("message", (e) => {                                   // 資料の中で送ったページ（押す・矢印）を、画面とサーバに知らせる
  const d = state && state.deck, m = e.data;
  if (!d || !m) return;
  if (showing && e.source === showing.frame.contentWindow) {
    if (m.qs === "move") showing.at = m.page;
    if (m.qs === "leave") endShow();
    return;
  }
  if (e.source !== frame.contentWindow) return;
  if (m.qs === "wheel") return move(m.by > 0 ? 1 : -1);
  if (m.qs !== "move") return;
  if (going && m.page !== going) return;                                // 開かせる前の場所の知らせ（読み込みの直後など）。利用者が送ったのではない
  going = 0;
  const p = d.pages.find((x) => x.out === m.page);
  if (p && (p.id !== d.page || m.stop !== d.stop || m.stops !== d.stops)) { shownUrl = shownUrl.split("#")[0] + `#${m.page}${m.stop ? "." + m.stop : ""}`; send("page", { page: p.id, stop: m.stop, stops: m.stops }); }
});
addEventListener("hashchange", () => {
  const n = Number(/^#(\d+)$/.exec(location.hash)?.[1] || 0), p = n && state?.deck?.pages[n - 1];
  if (p) go(p.id);
});
watch();

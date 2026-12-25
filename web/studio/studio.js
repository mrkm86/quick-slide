// 画面は状態（/api/state）を映すだけ。変わるのを待って（長い待ち）、変わった所だけを書き直す。押したことは /api/… に送り、結果は状態で返ってくる。
"use strict";
const $ = (id) => document.getElementById(id);
const frame = $("frame");
let state = null, shown = {}, overlay = false, shownUrl = "", failed = "", going = 0;      // going: 枠に開かせた、まだ着いていないページ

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
  $("say").textContent = failed || (s ? (s.busy && s.say ? s.say : s.say || (s.deck ? "資料を開いている" : "どんな資料を作るかを書く")) + (s.waiting ? `（順番待ち ${s.waiting} つ）` : "") : "つないでいる");
  $("stop").hidden = !(s && s.busy);
}

const now = () => state.deck && state.deck.pages.find((p) => p.id === state.deck.page);

function place() {
  const d = state.deck, p = now();
  if (!p || !d.url) { frame.hidden = true; shownUrl = ""; return; }
  frame.hidden = false;
  const base = new URL(`${d.url}?v=${d.stamp}${overlay ? "&check=marks" : ""}`, location.href).href, to = `${base}#${p.no}${d.stop ? "." + d.stop : ""}`;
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

function items(p) {
  const name = { text: "文字", figure: "図の文字" };
  $("items-title").textContent = `${p.no} ページ目の文字`;
  const rows = p.items.map((i) => {
    const label = `${name[i.layer]} ${i.no} 番${i.head ? "（見出し）" : ""}`, id = `item-${i.layer}-${i.no}`;
    const box = el("textarea", { id, rows: i.lines.split("\n").length });
    box.value = i.lines;
    return el("form", { "aria-label": label, onsubmit: (e) => { e.preventDefault(); if (box.value.trim() !== i.lines) send("op", { op: { do: "words", page: p.id, layer: i.layer, item: i.no, was: i.lines, to: box.value }, label: `${p.no} ページ目の${label}を書き換える` }); } },
      el("label", { for: id }, label), box, el("button", { type: "submit" }, `${name[i.layer]} ${i.no} 番を書き換える`));
  });
  if (p.mode === "image") {
    const box = el("input", { id: "item-words", type: "text", value: p.words.join(" / ") });
    rows.push(el("form", { "aria-label": "絵の中の文字", onsubmit: (e) => { e.preventDefault(); send("op", { op: { do: "page-set", page: p.id, key: "draw", value: { words: box.value.split("/").map((x) => x.trim()).filter(Boolean) } }, label: `${p.no} ページ目の絵の中の文字を替える` }); } },
      el("label", { for: "item-words" }, "絵の中の文字（/ で区切る）"), box, el("button", { type: "submit" }, "絵の中の文字を替えて描き直す")));
  }
  $("items").replaceChildren(...(rows.length ? rows : [el("p", {}, "書き換えられる文字は無い")]));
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
  if (empty) { place(); return; }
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
  if (!d || e.source !== frame.contentWindow || !m || m.qs !== "move") return;
  if (going && m.page !== going) return;                                // 開かせる前の場所の知らせ（読み込みの直後など）。利用者が送ったのではない
  going = 0;
  const p = d.pages[m.page - 1];
  if (p && (p.id !== d.page || m.stop !== d.stop || m.stops !== d.stops)) { shownUrl = shownUrl.split("#")[0] + `#${m.page}${m.stop ? "." + m.stop : ""}`; send("page", { page: p.id, stop: m.stop, stops: m.stops }); }
});
watch();

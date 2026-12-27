// 動きのページの操作の列（前の動きへ・再生／止める・次の動きへ）と、本物のページを映す枠。枠は画面に 1 つだけで、操作したページに置く。
// 画面が知るのは「止まる所がいくつあって、いま何番目で、流れているか」だけ。時間の進め方は、枠の中の資料の再生の部品（player・motion.js）が持つ。
// 枠への頼み: {qs: "live", do: "seek" | "play" | "pause", stop}。枠からの知らせ: {qs: "live", stop, stops, playing, play（再生できるか）}。
"use strict";
const Live = (() => {
  const SVG = "http://www.w3.org/2000/svg";
  const ICONS = { prev: "M5 5h3v14H5zM20 5v14L9 12z", next: "M16 5h3v14h-3zM4 5l11 7-11 7z", play: "M7 4l13 8-13 8z", pause: "M6 5h4v14H6zM14 5h4v14h-4z" };
  let now = null;                       // {id, frame, fresh（読み込み中の枠）, stamp, playing, want（枠の用意ができたら送る頼み）, seen}

  function icon(name) {
    const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", ICONS[name]);
    svg.append(path);
    return svg;
  }
  function name(button, said, mark) {
    if (button.getAttribute("aria-label") === said) return;      // 同じ物は書き直さない（押している途中の焦点と読み上げを乱さない）
    button.setAttribute("aria-label", said);
    button.title = said;
    button.replaceChildren(icon(mark));
  }

  /** そのページの、いま何番目か。動きが減ったら最後にする。 */
  const at = (id, stops) => Math.max(0, Math.min(stopAt.get(id) || 0, stops - 1));

  /** 止まる所の数。描き直しの途中は絵がそろわないので、枠のあるページは枠が知っている数を使う。 */
  const count = (id, p) => (now?.id === id && (state.deck.drawing || now.stamp !== state.deck.stamp) ? now.stops : p ? p.steps.length : 0);      // 古い枠を出している間も同じ

  function row(id) {
    const make = (what) => el("button", { type: "button", onclick: () => press(id, what) });
    const prev = make("prev"), play = make("play"), next = make("next"), place = el("small"), note = blankOf(true, "描き直し中");
    name(prev, "前の動きへ", "prev");
    name(next, "次の動きへ", "next");
    return { box: el("div", { class: "step", role: "group" }, prev, play, next, place, note), prev, play, next, place, note };
  }

  function fill(x, id, p, no) {
    const stops = count(id, p), r = x.row;
    const redrawing = Boolean(state.deck.drawing && p?.mode === "motion" && !p.steps.length);      // 動きの列が出ない理由を出す
    r.box.hidden = !stops && !redrawing;
    x.li.classList.toggle("moving", !r.box.hidden);
    r.note.hidden = !redrawing;
    for (const part of [r.prev, r.play, r.next, r.place]) part.hidden = !stops;
    if (r.box.hidden) return;
    r.box.setAttribute("aria-label", `${no} ページ目の動き`);
    if (!stops) return;
    const k = at(id, stops), mine = now?.id === id, playing = mine && now.playing;
    name(r.play, playing ? "動きを止める" : "動きを再生", playing ? "pause" : "play");
    r.play.hidden = p.mode !== "motion" || (mine && now.can === false);      // 発表の部品の無い資料では、前後だけ
    r.prev.setAttribute("aria-disabled", String(k === 0));                   // disabled にすると焦点が落ちて、キーが続かない
    r.next.setAttribute("aria-disabled", String(k === stops - 1));
    r.place.textContent = `${k + 1} / ${stops}`;
  }

  function frame(p, stop) {
    const d = state.deck, f = el("iframe", { class: "live", title: `${p.no} ページ目の動き`, sandbox: "allow-scripts", tabindex: "-1", "aria-hidden": "true" });
    f.src = `${d.url}?v=${d.stamp}&live=1&at=${p.out}.${stop}#${p.out}.${stop}`;
    sheets.get(p.id).marks.before(f);
    return f;
  }

  const watcher = new IntersectionObserver((rows) => {
    if (now && !rows[rows.length - 1].isIntersecting) { drop(); render(); }
  });

  function drop() {
    if (!now) return;
    watcher.disconnect();
    now.frame?.remove();
    now.fresh?.remove();
    now = null;
  }

  const post = (cmd) => now.frame.contentWindow.postMessage({ qs: "live", ...cmd }, "*");      // 砂場の枠は出どころが無いので、宛て先は指定できない

  function press(id, what) {
    const p = state.deck && visible(id), stops = p ? count(id, p) : 0;
    if (!p || stops < 2 || (!state.deck.url && now?.id !== id) || (what === "play" && p.mode !== "motion")) return;
    const k = at(id, stops), to = what === "prev" ? k - 1 : what === "next" ? k + 1 : k;
    if (to < 0 || to >= stops) return;
    choose(id, false);
    sheets.get(id).li.scrollIntoView({ block: "nearest" });      // 画面の外のままだと、置いた枠をすぐ外すことになる
    jumped = scrollY;
    hold();
    if (now?.id !== id) {
      drop();
      render();                                        // 前の枠のページを、画像に戻す
      now = { id, stops, stamp: state.deck.stamp, playing: false, fresh: frame(p, k), frame: null };
      watcher.observe(sheets.get(id).li.querySelector(".paper"));
    }
    const cmd = what === "play" ? { do: now.playing ? "pause" : "play" } : { do: "seek", stop: to };
    now.playing = cmd.do === "play";
    if (what !== "play") stopAt.set(id, to);
    if (now.fresh) now.want = cmd; else post(cmd);      // 用意ができる前に続けて押されたら、最後の 1 つ
    render();
    follow();
  }

  /** 画面を書き直すたびに呼ぶ。描き直されていたら、同じ位置のまま新しい中身に替える（再生中は待つ。用意ができるまで、前の枠を出しておく）。 */
  function sync() {
    const d = state.deck;
    if (!now) return;
    if (!d || !entry(now.id) || entry(now.id).hidden) return drop();
    if (state.busy || state.waiting || d.drawing) return;      // 描き直し（画面でも、ほかの書き出しでも）の間は、枠をそのまま
    const p = visible(now.id);
    if (!p || p.steps.length < 2) return drop();
    if (d.stamp === now.stamp || now.playing || !d.url) return;      // 再生中は、終わるか止めるまで取り替えない
    now.stamp = d.stamp;
    now.fresh?.remove();
    now.stops = p.steps.length;
    now.fresh = frame(p, at(now.id, now.stops));
    now.want = now.playing ? { do: "play" } : null;
  }

  addEventListener("message", (e) => {
    const m = e.data;
    if (!now || !m || m.qs !== "live") return;
    if (now.fresh && e.source === now.fresh.contentWindow) {      // 用意ができた
      now.frame?.remove();
      now.frame = now.fresh;
      now.fresh = null;
      now.can = m.play;
      if (!m.play) now.playing = false;
      now.frame.classList.add("on");
      if (now.want && (m.play || now.want.do === "seek")) post(now.want);
      now.want = null;
      return render();
    }
    if (!now.frame || e.source !== now.frame.contentWindow || now.fresh) return;
    stopAt.set(now.id, m.stop);
    now.stops = m.stops;
    now.playing = m.playing;
    render();
    follow();
    if (!m.playing) sync();              // 再生が終わった。待たせていた描き直しがあれば、ここで取り替える
  });

  // ページを選んでいるときの ← → は 1 つ戻す・進める、Space は再生／止める。入力欄・メニュー・引き出しと、ボタンの Space（押す）は奪わない
  addEventListener("keydown", (e) => {
    const what = { ArrowLeft: "prev", ArrowRight: "next", " ": "play" }[e.key];
    if (!what || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || showing || !state?.deck) return;
    if (e.target.closest?.("input, textarea, select, [contenteditable], dialog, [role=menu], #bar")) return;
    if (what === "play" && e.target.closest?.("button:not(.thumb), a, summary")) return;
    const p = cur && visible(cur);
    if (!p || count(cur, p) < 2 || (what === "play" && p.mode !== "motion")) return;
    e.preventDefault();
    if (what !== "play" || !e.repeat) press(cur, what);
  });

  const moving = (id) => { if (now?.id === id) drop(); };

  return { at, row, fill, sync, drop, moving, press, holds: (id) => now?.id === id && !now.frame };
})();

(function () {
  "use strict";
  var M = window.QSMotion, root = document.documentElement;
  var pages = Array.prototype.slice.call(document.querySelectorAll(".qs-page"));
  var at = 0, step = 0, q = new URLSearchParams(location.search);
  function many(i) { return M.stops(pages[i]).length; }
  function draw(play) {
    pages.forEach(function (p, i) { p.classList.toggle("qs-on", i === at); });
    M.apply(pages[at], step, { play: play });
    document.dispatchEvent(new CustomEvent("qs:move", { detail: { page: at, stop: step, forward: !!play } }));
    if (window.parent !== window) window.parent.postMessage({ qs: "move", page: at + 1, stop: step, stops: many(at) }, "*");      // 枠の中で開いた画面が、いまのページを知る
  }
  function go(i, k, play) {
    var was = at;
    at = Math.max(0, Math.min(pages.length - 1, i));
    step = k === "last" ? many(at) - 1 : Math.max(0, Math.min(many(at) - 1, k || 0));
    if (was !== at) M.stop(pages[was]);
    draw(play);
    try { history.replaceState(null, "", "#" + (at + 1) + (step ? "." + step : "")); } catch (e) { /* 埋め込み先によっては使えない */ }
  }
  function next() { if (step < many(at) - 1) go(at, step + 1, true); else if (at < pages.length - 1) go(at + 1, 0, true); else return false; return true; }
  function prev() { if (step > 0) go(at, step - 1); else if (at > 0) go(at - 1, "last"); }
  /** #3（3 枚目）・#3.2（3 枚目の 2 段目）・#<ページの id>。 */
  function fromHash() {
    var h = "";
    try { h = decodeURIComponent(location.hash.slice(1)); } catch (e) { return null; }
    var m = /^(\d+)(?:\.(\d+))?$/.exec(h), k = m ? m[1] - 1 : pages.findIndex(function (p) { return p.getAttribute("data-id") === h; });
    return k >= 0 && k < pages.length ? [k, m && m[2] ? +m[2] : 0] : null;
  }
  function fit() { root.style.setProperty("--qs-k", String(Math.min(innerWidth / 1920, innerHeight / 1080))); }
  function print(on) { root.classList.toggle("qs-print", on); if (on) pages.forEach(function (p) { M.apply(p); }); else { pages.forEach(function (p) { M.stop(p); }); draw(); } }
  if (!pages.length) return;
  if (q.has("print")) { print(true); document.fonts.ready.then(function () { if (!root.classList.contains("qs-checking")) print(true); }); return; }
  fit();
  var first = fromHash() || [0, 0];
  if (location.hash === "#check") draw(); else go(first[0], first[1]);      // #check は検査（check.js）の合図。書き換えない
  document.fonts.ready.then(function () { if (!root.classList.contains("qs-print") && !root.classList.contains("qs-checking")) draw(); });      // 字体が入ると、線や丸の行き先が変わる
  addEventListener("resize", fit);
  addEventListener("hashchange", function () { var k = fromHash(); if (k && (k[0] !== at || k[1] !== step)) go(k[0], k[1]); });
  addEventListener("beforeprint", function () { print(true); });
  addEventListener("afterprint", function () { print(false); });
  var TOUCH = "a[href],button,input,select,textarea,label,summary,[contenteditable]";      // その場で触れる部品。ページ送りに使わない
  // 押したボタンに焦点が残っても、矢印と PageUp・PageDown では送れる（ボタンやリンクは、このキーを使わない）
  var WRITE = "input,select,textarea,[contenteditable]", MOVE = ["ArrowRight", "ArrowDown", "PageDown", "ArrowLeft", "ArrowUp", "PageUp"];
  addEventListener("keydown", function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey || e.defaultPrevented || (e.target.closest && e.target.closest(MOVE.indexOf(e.key) >= 0 ? WRITE : TOUCH))) return;
    if (["ArrowRight", "ArrowDown", "PageDown", " ", "Enter"].indexOf(e.key) >= 0) { e.preventDefault(); next(); }
    else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].indexOf(e.key) >= 0) { e.preventDefault(); prev(); }
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(pages.length - 1);
  });
  addEventListener("click", function (e) { if (e.defaultPrevented || (e.target.closest && e.target.closest(TOUCH))) return; if (e.clientX < innerWidth / 4) prev(); else next(); });
  window.QSPlayer = { pages: pages, go: go, next: next, prev: prev, stops: many, get page() { return at; }, get stop() { return step; } };
})();

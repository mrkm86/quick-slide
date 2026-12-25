(function () {
  "use strict";
  var root = document.documentElement;
  var pages = Array.prototype.slice.call(document.querySelectorAll(".qs-page"));
  var at = 0, step = 0, q = new URLSearchParams(location.search);
  function steps(p) {
    var n = [];
    p.querySelectorAll("[data-step]").forEach(function (e) { var v = parseInt(e.getAttribute("data-step"), 10); if (v > 0 && n.indexOf(v) < 0) n.push(v); });
    return n.sort(function (a, b) { return a - b; });
  }
  function draw() {
    pages.forEach(function (p, i) { p.classList.toggle("qs-on", i === at); });
    var n = steps(pages[at]);
    pages[at].querySelectorAll("[data-step]").forEach(function (e) {
      var v = parseInt(e.getAttribute("data-step"), 10);
      e.classList.toggle("qs-wait", v > 0 && n.indexOf(v) >= step);
    });
  }
  function go(i, last) { at = Math.max(0, Math.min(pages.length - 1, i)); step = last ? steps(pages[at]).length : 0; draw(); try { history.replaceState(null, "", "#" + (at + 1)); } catch (e) { /* 埋め込み先によっては使えない */ } }
  function next() { if (step < steps(pages[at]).length) { step++; draw(); } else if (at < pages.length - 1) go(at + 1); }
  function prev() { if (step > 0) { step--; draw(); } else if (at > 0) go(at - 1, true); }
  function fromHash() {
    var h = decodeURIComponent(location.hash.slice(1)), n = parseInt(h, 10);
    var k = /^\d+$/.test(h) ? n - 1 : pages.findIndex(function (p) { return p.getAttribute("data-id") === h; });
    return k >= 0 && k < pages.length ? k : null;
  }
  function fit() { root.style.setProperty("--qs-k", String(Math.min(innerWidth / 1920, innerHeight / 1080))); }
  function print(on) { root.classList.toggle("qs-print", on); if (on) document.querySelectorAll(".qs-wait").forEach(function (e) { e.classList.remove("qs-wait"); }); else draw(); }
  if (!pages.length) return;
  if (q.has("print")) { print(true); return; }
  fit();
  if (location.hash === "#check") draw(); else go(fromHash() || 0);      // #check は検査（check.js）の合図。書き換えない
  addEventListener("resize", fit);
  addEventListener("hashchange", function () { var k = fromHash(); if (k !== null && k !== at) go(k); });
  addEventListener("beforeprint", function () { print(true); });
  addEventListener("afterprint", function () { print(false); });
  addEventListener("keydown", function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (["ArrowRight", "ArrowDown", "PageDown", " ", "Enter"].indexOf(e.key) >= 0) { e.preventDefault(); next(); }
    else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].indexOf(e.key) >= 0) { e.preventDefault(); prev(); }
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(pages.length - 1);
  });
  addEventListener("click", function (e) { if (e.target.closest && e.target.closest("a[href]")) return; if (e.clientX < innerWidth / 4) prev(); else next(); });
})();

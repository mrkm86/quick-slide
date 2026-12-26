// 画面の枠で開く資料にだけ差し込む（server.py）。配る deck.html は変えない。
// 直す画面の中（frame=1）では、押してもページを送らず、スクロール（ホイール）で前後のページへ移る。
// スライドショー（show=1）では発表の動きをそのまま使い、Esc で直す画面に戻ることだけを足す。
(function () {
  "use strict";
  if (window.parent === window) return;
  var root = document.documentElement, last = 0, sum = 0, sent = 0, size = 0;
  if (new URLSearchParams(location.search).has("show")) {
    addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !e.defaultPrevented && !root.classList.contains("qs-listing")) window.parent.postMessage({ qs: "leave" }, "*");
    });
    return;
  }
  function onPage(t) {                                    // 発表の部品（一覧など）の上では、そのまま動かす
    var p = t.closest && t.closest(".qs-page");
    return p && !p.closest("button") && !root.classList.contains("qs-listing");
  }
  addEventListener("click", function (e) { if (onPage(e.target)) e.preventDefault(); }, true);      // player.js はこれを見て送らない
  addEventListener("wheel", function (e) {
    if (e.ctrlKey || !onPage(e.target)) return;
    e.preventDefault();
    var now = performance.now(), by = e.deltaMode ? e.deltaY * 40 : e.deltaY, was = size;
    size = Math.abs(by);
    // 動きが途切れたか向きが変わったら、次の 1 回。回し続けているときも、間を空けて次を受ける（惰性は小さくなっていくので、数えない）
    if (now - last > 200 || by * sum < 0 || (sent && now - sent > 300 && size >= was && size >= 20)) { sum = 0; sent = 0; }
    last = now;
    sum += by;
    if (!sent && Math.abs(sum) >= 40) { sent = now; window.parent.postMessage({ qs: "wheel", by: sum > 0 ? 1 : -1 }, "*"); }
  }, { capture: true, passive: false });
  var css = document.createElement("style");
  css.textContent = ".qs-dock{display:none!important}";   // 発表の部品は、下の端に重なるので出さない（キーは効く）
  document.head.append(css);
})();

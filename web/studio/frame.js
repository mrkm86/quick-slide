// スライドショーの枠で開く資料にだけ差し込む（server.py）。配る deck.html は変えない。
// スライドショー（show=1）では発表の動きをそのまま使い、Esc で直す画面に戻ることだけを足す。
(function () {
  "use strict";
  if (window.parent === window) return;
  var root = document.documentElement;
  if (!new URLSearchParams(location.search).has("show")) return;
  addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !e.defaultPrevented && !root.classList.contains("qs-listing")) window.parent.postMessage({ qs: "leave" }, "*");
  });
})();

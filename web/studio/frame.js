// 画面の枠で開く資料にだけ差し込む（server.py）。配る deck.html は変えない。
// スライドショー（show=1）では発表の動きをそのまま使い、Esc で直す画面に戻ることだけを足す。
// ページの動きを見る枠（live=1）では、画面の操作の列からの頼みを、資料の再生の部品に渡す（web/studio/live.js）。
(function () {
  "use strict";
  if (window.parent === window) return;
  var root = document.documentElement, q = new URLSearchParams(location.search);
  if (q.has("show")) addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !e.defaultPrevented && !root.classList.contains("qs-listing")) window.parent.postMessage({ qs: "leave" }, "*");
  });
  var P = window.QSPlayer, S = window.QSStage;
  if (!q.has("live") || !P) return;
  var page = P.page, can = !!S, ready = false;
  // 画面の中では、音を出さず、勝手に始めず、発表の部品を出さない。枠と 16:9 の端数の分は、黒い地でなく下の画像を見せる
  if (S) { S.play(false); S.sound(false); }
  // 自動再生の資料は、最後の段で開くと頭へ戻って始める。枠は、頼まれたページと段に戻してから使う
  var want = /^(\d+)\.(\d+)$/.exec(q.get("at") || "");
  if (want) { P.go(want[1] - 1, +want[2]); page = P.page; }
  HTMLMediaElement.prototype.play = function () { return Promise.resolve(); };      // 曲
  var style = document.createElement("style");
  style.textContent = "html,body{background:transparent}.qs-guide,.qs-dock,.qs-notes,.qs-over{display:none!important}";
  document.head.append(style);
  var last = function () { return P.stops(page) - 1; };
  function tell() { if (ready) window.parent.postMessage({ qs: "live", stop: P.stop, stops: P.stops(page), playing: !!(S && S.playing), play: can }, "*"); }
  function play(on) {
    if (on && P.stop === last()) P.go(page, 0, true);         // もう一度は、そのページの最初から
    S.play(on, true);                                        // true: 資料の頭へは戻さない
    tell();
  }
  // 発表の自動再生は次のページへ進むので、そのページの最後で止める
  document.addEventListener("qs:move", function () { if (S && S.playing && P.stop === last()) S.play(false); tell(); });
  addEventListener("message", function (e) {
    var d = e.data;
    if (e.source !== window.parent || !d || d.qs !== "live") return;
    if (d.do === "play" || d.do === "pause") { if (S) play(d.do === "play"); return; }
    if (d.do !== "seek" || !Number.isInteger(d.stop)) return;
    if (S) S.play(false);
    var k = Math.max(0, Math.min(last(), d.stop));
    P.go(page, k, k === P.stop + 1);                // 1 つ進むときだけ、動いて見せる
  });
  document.fonts.ready.then(function () { ready = true; tell(); });      // 字体が入ると資料が描き直すので、そのあとで頼みを受ける
})();

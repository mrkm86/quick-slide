// 画面の枠で開く資料にだけ差し込む（server.py）。押された場所と、いまのページの文字の並びを画面に知らせる。
// 書き換えはしない。どの番号の文字かは画面が決め、入力の欄も画面の側に出す（資料の中からは、書き込めない）。
(function () {
  "use strict";
  var root = document.documentElement;
  if (window.parent === window) return;
  var SKIP = "style,script,title,desc,defs,template";

  function texts(section) {
    var walk = document.createTreeWalker(section, NodeFilter.SHOW_TEXT), out = [], n;
    while ((n = walk.nextNode())) if (n.data.trim() && !n.parentElement.closest(SKIP)) out.push(n);
    return out;
  }
  function boxes(node) {
    var r = document.createRange();
    r.selectNodeContents(node);
    return Array.prototype.map.call(r.getClientRects(), function (b) { return [b.left, b.top, b.width, b.height]; });
  }
  function seen(el) { return !el.checkVisibility || el.checkVisibility({ opacityProperty: true, visibilityProperty: true }); }
  function size(el) {
    var px = parseFloat(getComputedStyle(el).fontSize);
    if (el.ownerSVGElement) { var m = el.getScreenCTM(); return px * (m ? Math.hypot(m.a, m.b) : 1); }
    return px * (el.offsetWidth ? el.getBoundingClientRect().width / el.offsetWidth : parseFloat(root.style.getPropertyValue("--qs-k")) || 1);
  }
  function tell(page, find, target) {
    var nodes = texts(page.querySelector(":scope > section")), hit = -1;
    var list = nodes.map(function (n, i) {
      var el = n.parentElement, s = getComputedStyle(el), r = boxes(n);
      if (seen(el) && find(n, r)) hit = i;
      return { t: n.data, rects: r, px: size(el), family: s.fontFamily, weight: s.fontWeight };
    });
    var art = target.closest("img,svg,canvas,video");
    window.parent.postMessage({ qs: "press", id: page.getAttribute("data-id"), nodes: list, hit: hit, art: !!art }, "*");
  }
  /** 資料の中のページを押したときだけ受ける。発表の部品（ボタン・一覧）は、そのまま動かす。 */
  function pageOf(t) {
    var p = t.closest && t.closest(".qs-page");
    return p && !p.closest("button") && !root.classList.contains("qs-listing") && p.querySelector(":scope > section") ? p : null;
  }

  addEventListener("click", function (e) {
    var page = pageOf(e.target);
    if (!page) return;
    e.preventDefault();                                   // 押してもページは送らない（player.js はこれを見る）
    tell(page, function (n, r) { return r.some(function (b) { return e.clientX >= b[0] && e.clientX <= b[0] + b[2] && e.clientY >= b[1] && e.clientY <= b[1] + b[3]; }); }, e.target);
  }, true);
  addEventListener("keydown", function (e) {             // 文字に焦点を合わせて Enter でも、同じことができる
    if (e.key !== "Enter" || e.isComposing || !e.target.hasAttribute || !e.target.hasAttribute("data-qs-press")) return;
    var page = pageOf(e.target);
    if (!page) return;
    e.preventDefault();
    tell(page, function (n) { return e.target.contains(n) && this.found !== e && (this.found = e); }.bind({}), e.target);
  }, true);

  document.querySelectorAll(".qs-page > section").forEach(function (s) {
    texts(s).forEach(function (n) { n.parentElement.setAttribute("tabindex", "0"); n.parentElement.setAttribute("data-qs-press", ""); });
  });
  var css = document.createElement("style");
  // 動きの資料の発表の部品は、下の端の文字に重なるので、この枠では出さない（キーは今までどおり効く）
  css.textContent = ".qs-dock{display:none!important}[data-qs-press]{cursor:text}[data-qs-press]:hover,[data-qs-press]:focus-visible{outline:3px dashed #f0a400;outline-offset:4px}";
  document.head.append(css);
})();

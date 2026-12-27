// 時間の属性（data-step・data-hl …）を読み、ある段でページがどう見えるかを決める（docs/adr/0040 §3）。
//
// 見た目は、段の番号だけから決まる（前にどの段にいたかに依らない）。画面の表示・段ごとの検査・PDF と画像の最後の段が、みな apply を呼ぶ。
//   stops(page)              止まる所の番号。[0, 1, 2 …]（0 は最初の画面。書いてある番号だけ）
//   apply(page, k, opt)      k 番目の止まる所の形にする（k を省けば最後）。opt.play なら、1 つ前からの動きを付ける
//   at(page)                 いま何番目か
//   problems(page)           書き方の誤り [{level, el, detail, fix}]
(function () {
  "use strict";
  var EASE = "cubic-bezier(.2,.7,.2,1)", SVG = "http://www.w3.org/2000/svg", END = 1e9;
  var ENTER = {
    fade: [{ opacity: 0 }, {}],
    up: [{ opacity: 0, translate: "0 28px" }, {}],
    left: [{ opacity: 0, translate: "-40px 0" }, {}],
    right: [{ opacity: 0, translate: "40px 0" }, {}],
    scale: [{ opacity: 0, scale: ".86" }, {}]
  };
  var STARTS = ["data-step", "data-hl", "data-dim", "data-strike", "data-count", "data-fly", "data-wire", "data-ring"];
  var SPANS = ["data-hl", "data-dim", "data-ring"];
  var ALL = STARTS.concat("data-until").map(function (k) { return "[" + k + "]"; }).join(",");
  var where = new WeakMap(), moving = new WeakMap();
  var list = function (page, sel) { return Array.prototype.slice.call(page.querySelectorAll(sel)); };

  /** "2" → [2, 2]、"2-4" → [2, 4]、"2-" → [2, 終わりまで]。読めなければ null。 */
  function span(text) {
    var m = /^\s*(\d{1,3})\s*(?:(-)\s*(\d{1,3})?)?\s*$/.exec(text || "");
    if (!m || +m[1] < 1) return null;
    var to = m[2] ? (m[3] ? +m[3] : END) : +m[1];
    return to < +m[1] ? null : [+m[1], to];
  }
  function one(el, name) { var t = (el.getAttribute(name) || "").trim(); return /^\d{1,3}$/.test(t) ? +t : null; }
  function start(el, name) { return SPANS.indexOf(name) >= 0 ? (span(el.getAttribute(name)) || [null])[0] : one(el, name); }

  function stops(page) {
    var n = [0];
    list(page, ALL).forEach(function (el) {
      STARTS.forEach(function (k) { if (!el.hasAttribute(k)) return; var v = start(el, k); if (v > 0 && n.indexOf(v) < 0) n.push(v); });
    });
    return n.sort(function (a, b) { return a - b; });
  }

  function find(page, ref) {
    if (!/^#./.test(ref || "")) return null;
    var el = document.getElementById(ref.slice(1));
    return el && page.contains(el) ? el : null;
  }
  /** その段で見えるか（要素自身の指定だけ。親が見えなければ、中も見えない）。数・線・飛んでくる要素は、始まる段までは出ない。 */
  function shown(el, v) {
    var from = Math.max(one(el, "data-step") || 0, one(el, "data-count") || 0, one(el, "data-wire") || 0, one(el, "data-fly") || 0), to = one(el, "data-until");
    return v >= from && (to === null || v <= to);
  }
  var isSvg = function (el) { return el instanceof SVGElement && !!el.ownerSVGElement; };

  // --- 位置（舞台の px。画面の拡大縮小を戻す） ---
  function ruler(page) {
    var p = page.getBoundingClientRect(), k = p.width / 1920;
    return !k ? null : function (el) { var r = el.getBoundingClientRect(); return { x: (r.left - p.left) / k, y: (r.top - p.top) / k, w: r.width / k, h: r.height / k }; };
  }
  /** 舞台の px のずれを、その要素の translate の値にする。 */
  function shift(el, dx, dy, page) {
    if (isSvg(el)) {                                                    // SVG の中は、その SVG の目盛りで動かす
      var m = el.parentNode.getScreenCTM(), k = page.getBoundingClientRect().width / 1920;
      if (m && m.a) { dx = dx * k / m.a; dy = dy * k / m.d; }
    }
    return dx.toFixed(2) + "px " + dy.toFixed(2) + "px";
  }
  function make(tag, at) { var e = document.createElementNS(SVG, tag); Object.keys(at).forEach(function (k) { e.setAttribute(k, at[k]); }); return e; }
  var n1 = function (v) { return +v.toFixed(1); };
  /** a から b への線。離れている向きを見て、出る辺と入る辺を決める。 */
  function route(a, b) {
    var gx = Math.max(b.x - (a.x + a.w), a.x - (b.x + b.w)), gy = Math.max(b.y - (a.y + a.h), a.y - (b.y + b.h)), pad = 12;
    var side = gx >= gy, s = side ? (b.x + b.w / 2 >= a.x + a.w / 2 ? 1 : -1) : (b.y + b.h / 2 >= a.y + a.h / 2 ? 1 : -1);
    var p = side ? [s > 0 ? a.x + a.w + pad : a.x - pad, a.y + a.h / 2] : [a.x + a.w / 2, s > 0 ? a.y + a.h + pad : a.y - pad];
    var q = side ? [s > 0 ? b.x - pad : b.x + b.w + pad, b.y + b.h / 2] : [b.x + b.w / 2, s > 0 ? b.y - pad : b.y + b.h + pad];
    var d = Math.max(24, (side ? Math.abs(q[0] - p[0]) : Math.abs(q[1] - p[1])) / 2) * s;
    var c = side ? [p[0] + d, p[1], q[0] - d, q[1]] : [p[0], p[1] + d, q[0], q[1] - d], h = 15 * s, w = 9;
    return {
      line: "M" + [p[0], p[1]].map(n1) + " C" + c.map(n1) + " " + [q[0], q[1]].map(n1),
      head: side ? "M" + n1(q[0] - h) + " " + n1(q[1] - w) + " L" + n1(q[0]) + " " + n1(q[1]) + " L" + n1(q[0] - h) + " " + n1(q[1] + w)
                 : "M" + n1(q[0] - w) + " " + n1(q[1] - h) + " L" + n1(q[0]) + " " + n1(q[1]) + " L" + n1(q[0] + w) + " " + n1(q[1] - h)
    };
  }
  /** 手で囲んだような丸。 */
  function loop(r) {
    var cx = r.x + r.w / 2, cy = r.y + r.h / 2, rx = r.w / 2 * 1.12 + 22, ry = r.h / 2 * 1.2 + 16, d = "";
    for (var i = 0; i <= 96; i++) {
      var t = -0.6 + i / 96 * Math.PI * 2.1, wob = 1 + Math.sin(t * 2.3) * 0.02 + i / 96 * 0.04;
      d += (i ? " L" : "M") + n1(cx + Math.cos(t) * rx * wob) + " " + n1(cy + Math.sin(t) * ry * wob);
    }
    return d;
  }

  // --- 動き ---
  /** テイストの調子（舞台の data-tempo="動きの長さの倍率,段の間の倍率"）。掛けるのは既定の長さだけで、data-dur・data-delay・data-times に書いた値はそのまま。 */
  function tempo(k) { var s = document.getElementById("qs-stage"), v = parseFloat(((s && s.getAttribute("data-tempo")) || "").split(",")[k]); return v > 0 ? v : 1; }
  function stop(page) {
    (moving.get(page) || []).forEach(function (m) { m(); });
    moving.set(page, []);
  }
  function play(page, el, frames, ms, opt) {
    var wait = Math.max(0, parseFloat((opt && opt.from || el).getAttribute("data-delay")) || 0) + (opt && opt.after || 0) * tempo(0);
    var dur = Math.max(1, parseFloat((opt && opt.from || el).getAttribute("data-dur")) || ms * tempo(0));
    var a = el.animate(frames, { duration: dur, delay: wait, easing: opt && opt.easing || EASE, fill: "backwards", pseudoElement: opt && opt.pseudo || undefined });
    moving.get(page).push(function () { a.cancel(); });
    return a;
  }
  function pen(page, path, from, ms, after) {
    var len = path.getTotalLength ? path.getTotalLength() : 0;
    if (len) play(page, path, [{ strokeDasharray: len + " " + len, strokeDashoffset: len }, { strokeDasharray: len + " " + len, strokeDashoffset: 0 }], ms, { from: from, after: after || 0, easing: "ease-in-out" });
  }
  function enter(page, el, how) {
    if (how === "none") return;
    if (how === "draw") {
      var shapes = el.matches("path,line,polyline,polygon,rect,circle,ellipse") ? [el] : list(el, "path,line,polyline,polygon,rect,circle,ellipse");
      shapes.forEach(function (s) { if (!s.closest("defs,marker,clipPath,mask,pattern,symbol")) pen(page, s, el, 900); });
      play(page, el, ENTER.fade, 200);
      return;
    }
    if (how === "type") {
      var n = Math.max(1, (el.textContent || "").trim().length);
      play(page, el, [{ clipPath: "inset(-20% 100% -20% 0)" }, { clipPath: "inset(-20% 0 -20% 0)" }], Math.min(2400, n * 60), { easing: "steps(" + n + ")" });
      return;
    }
    var fr = ENTER[how] || ENTER.fade;
    if (isSvg(el)) fr = ENTER.fade;                                     // SVG の中は目盛りが違うので、位置は動かさない
    play(page, el, fr, how === "fade" ? 400 : 560);
  }
  var NUM = /[-−]?\d[\d,]*(?:\.\d+)?/;
  function digits(el) {
    for (var w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), n = w.nextNode(); n; n = w.nextNode()) if (NUM.test(n.data)) return n;
    return null;
  }
  /** 書いてある数字まで数え上げる。桁区切りと小数の桁は、書いてあるとおりにする。止めると、書いてある数字に戻る。 */
  function count(page, el) {
    var node = digits(el);
    if (!node) return;
    var full = node.data, m = NUM.exec(full), to = parseFloat(m[0].replace(/,/g, "").replace("−", "-")), dot = (m[0].split(".")[1] || "").length, sep = /,/.test(m[0]);
    var ms = Math.max(1, parseFloat(el.getAttribute("data-dur")) || 1200 * tempo(0)), wait = Math.max(0, parseFloat(el.getAttribute("data-delay")) || 0), t0 = performance.now(), id = 0;
    var write = function (v) {
      var t = Math.abs(v).toFixed(dot);
      if (sep) t = t.replace(/\B(?=(\d{3})+(?!\d))/g, function (_, __, at) { var p = t.indexOf("."); return p >= 0 && at > p ? "" : ","; });
      node.data = full.slice(0, m.index) + (v < 0 ? m[0][0] : "") + t + full.slice(m.index + m[0].length);
    };
    var tick = function () {
      var p = Math.min(1, Math.max(0, performance.now() - t0 - wait) / ms);
      if (p >= 1) { node.data = full; return; }
      write(to * (1 - Math.pow(1 - p, 3)));
      id = requestAnimationFrame(tick);
    };
    moving.get(page).push(function () { cancelAnimationFrame(id); node.data = full; });
    tick();
  }

  function apply(page, k, opt) {
    var all = stops(page), last = all.length - 1;
    k = k === undefined || k === null ? last : Math.max(0, Math.min(last, k));
    var v = all[k], before = k > 0 ? all[k - 1] : -1, els = list(page, ALL), section = page.querySelector(":scope > section");
    var go = !!(opt && opt.play) && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    stop(page);
    where.set(page, k);
    [page, section].forEach(function (el) { if (el) el.setAttribute("data-qs-stop", String(v)); });      // ページの CSS から段を見られる（:scope[data-qs-stop="2"] .key）
    els.forEach(function (el) {                                          // 行の中の要素は、そのままでは飛ばせない。どの段でも同じ組みになるよう、いつも行内の箱にする
      if (el.hasAttribute("data-fly") && !isSvg(el) && getComputedStyle(el).display === "inline") el.style.display = "inline-block";
    });
    els.forEach(function (el) {
      el.classList.toggle("qs-wait", !shown(el, v));
      ["hl", "dim"].forEach(function (name) { var s = span(el.getAttribute("data-" + name)); el.classList.toggle("qs-" + name, !!s && v >= s[0] && v <= s[1]); });
      var x = one(el, "data-strike");
      el.classList.toggle("qs-strike", x > 0 && v >= x);
    });
    list(page, ":scope > section > .qs-wires").forEach(function (s) { s.remove(); });

    // 位置の要るもの: 線と丸
    var rect = ruler(page), drawn = [];
    if (rect && section) {
      var hidden = function (el) { return !!el.closest(".qs-wait"); };
      els.forEach(function (el) {
        var wire = one(el, "data-wire"), ring = span(el.getAttribute("data-ring")), a = find(page, el.getAttribute("data-from")), b = find(page, el.getAttribute("data-to"));
        if (wire > 0 && !hidden(el) && a && b && !hidden(a) && !hidden(b)) { var r = route(rect(a), rect(b)); drawn.push([el, wire, "qs-wire", r.line, r.head]); }
        if (ring && v >= ring[0] && v <= ring[1] && !hidden(el)) drawn.push([el, ring[0], "qs-ring", loop(rect(el)), null]);
      });
      if (drawn.length) {
        var svg = make("svg", { "class": "qs-wires", viewBox: "0 0 1920 1080", width: 1920, height: 1080, "aria-hidden": "true" });
        section.append(svg);
        var o = rect(svg);
        svg.style.translate = -o.x + "px " + -o.y + "px";                // <section> の余白や位置に依らず、舞台の左上に合わせる
        drawn = drawn.map(function (d) {
          var g = make("g", { "class": d[2] }), color = d[2] === "qs-wire" ? getComputedStyle(d[0]).color : "";
          if (color) g.style.color = color;
          var line = make("path", { d: d[3] });
          g.append(line);
          if (d[4]) g.append(make("path", { d: d[4], "class": "qs-head" }));
          svg.append(g);
          return [d[0], d[1], line, g.querySelector(".qs-head")];
        });
      }
      if (go) {
        els.forEach(function (el) {                                      // 飛んでくる: 着いた形は書いた場所のまま。来る元からの動きだけを付ける
          var src = one(el, "data-fly") === v && find(page, el.getAttribute("data-from"));
          if (!src || hidden(el)) return;
          var a = rect(src), b = rect(el);
          play(page, el, [{ translate: shift(el, a.x + a.w / 2 - b.x - b.w / 2, a.y + a.h / 2 - b.y - b.h / 2, page) }, { translate: "0px 0px" }], 900, { easing: "cubic-bezier(.5,.1,.25,1)" });
        });
        drawn.forEach(function (d) { if (d[1] !== v) return; pen(page, d[2], d[0], 800); if (d[3]) play(page, d[3], ENTER.fade, 160, { from: d[0], after: 700 }); });
      }
    }
    if (!go) return v;
    var motion = page.getAttribute("data-mode") === "motion";
    els.forEach(function (el) {
      if (el.classList.contains("qs-wait")) return;
      var fresh = !shown(el, before) && (one(el, "data-step") !== null || el.hasAttribute("data-until") || el.hasAttribute("data-count")) && one(el, "data-fly") !== v;
      var how = el.getAttribute("data-enter") || (motion ? "up" : "none");
      if (fresh && before >= 0 && !el.hasAttribute("data-wire")) enter(page, el, how);
      if (one(el, "data-count") === v) count(page, el);
      [["hl", [{ outlineColor: "transparent" }, {}]], ["dim", [{ opacity: 1 }, {}]]].forEach(function (d) { var s = span(el.getAttribute("data-" + d[0])); if (s && s[0] === v) play(page, el, d[1], 400); });
      if (one(el, "data-strike") === v) play(page, el, [{ textDecorationColor: "transparent" }, {}], 400);
    });
    if (before < 0) list(page, "[data-enter]").forEach(function (el) { if (!one(el, "data-step") && !el.classList.contains("qs-wait")) enter(page, el, el.getAttribute("data-enter")); });      // 段の無い要素は、ページが出たときに動く
    return v;
  }

  function problems(page) {
    var out = [], all = stops(page), end = all[all.length - 1], section = page.querySelector(":scope > section");
    var bad = function (el, detail, fix, level) { out.push({ level: level || "error", el: el, detail: detail, fix: fix }); };
    var raw = function (el, k) { return k + '="' + (el.getAttribute(k) || "").slice(0, 24) + '"'; };
    list(page, ALL).forEach(function (el) {
      STARTS.concat("data-until").forEach(function (k) {
        if (!el.hasAttribute(k)) return;
        var ranged = SPANS.indexOf(k) >= 0, ok = ranged ? span(el.getAttribute(k)) : (one(el, k) !== null && (one(el, k) > 0 || k === "data-until" || k === "data-step"));
        if (!ok) bad(el, raw(el, k) + " が読めない", ranged ? "段の番号（1 から）で書く。2・2-4（2 から 4 まで）・2-（2 から最後まで）" : "段の番号（1 からの整数）で書く");
      });
      var until = one(el, "data-until"), from = Math.max(one(el, "data-step") || 0, one(el, "data-count") || 0, one(el, "data-wire") || 0, one(el, "data-fly") || 0);
      if (until !== null && until < from) bad(el, "出る順番（" + from + "）より前（" + until + "）で消えるので、一度も見えない", "data-until を " + from + " 以上にする");
      else if (until !== null && until >= end) bad(el, raw(el, "data-until") + " の後に段が無いので、消えない（最後の段は " + end + "）", "消すなら後の段を作る。残すなら data-until を外す", "warn");
      [["data-wire", ["data-from", "data-to"]], ["data-fly", ["data-from"]]].forEach(function (q) {
        if (el.hasAttribute(q[0])) q[1].forEach(function (k) { if (!find(page, el.getAttribute(k))) bad(el, q[0] + " の相手が無い: " + raw(el, k), "同じページにある要素の id を #名前 で書く"); });
      });
      if (el.hasAttribute("data-count") && !digits(el)) bad(el, "data-count の要素に数字が無い", "最後の値を、そのまま要素に書く（数え上げは自動）");
    });
    list(page, "[data-enter]").forEach(function (el) { var h = el.getAttribute("data-enter"); if (!ENTER[h] && ["draw", "type", "none"].indexOf(h) < 0) bad(el, raw(el, "data-enter") + " という現れ方は無い", Object.keys(ENTER).concat("draw", "type", "none").join("・") + " から選ぶ"); });
    var times = section && section.getAttribute("data-times");
    if (times) {
      var t = times.split(",").map(function (x) { return x.trim(); });
      if (!t.every(function (x) { return /^\d+$/.test(x) && +x > 0; })) bad(section, raw(section, "data-times") + " が読めない", "段ごとの長さをミリ秒で、コンマで区切って書く");
      else if (t.length !== all.length) bad(section, "data-times が " + t.length + " 個あるのに、段は " + all.length + " つ（最初の画面を含む）", "数をそろえる");
    }
    return out;
  }

  window.QSMotion = { stops: stops, apply: apply, at: function (page) { return where.has(page) ? where.get(page) : null; }, stop: stop, problems: problems, tempo: tempo };
})();

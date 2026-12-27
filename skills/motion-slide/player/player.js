// 発表の部品（docs/adr/0040 §3）: 道しるべ・一覧・自動再生・話す台本・音・全画面・埋め込みの口。
// 時間の書き方（data-step …）は芯の motion.js、ページ送りは芯の player.js が持つ。ここは qs:move を聞いて、周りの部品だけを動かす。
// 設定は #qs-stage の data-player（deck.json の player と、話す台本）。印刷と検査のときは何も置かない。
(function () {
  "use strict";
  var P = window.QSPlayer, M = window.QSMotion, stage = document.getElementById("qs-stage");
  if (!P || !stage || document.documentElement.classList.contains("qs-print")) return;
  var CFG = {};
  try { CFG = JSON.parse(stage.getAttribute("data-player") || "{}"); } catch (e) { /* 書き方が違えば既定のまま */ }
  var DUR = CFG.dur || 4200 * M.tempo(1), MOVE = M.tempo(0), NOTES = CFG.notes || [], TALK = CFG.talk || [];      // TALK は語りの字数だけ（中身は、書いたときだけ NOTES に入る）
  var make = function (tag, cls, said) { var e = document.createElement(tag); if (cls) e.className = cls; if (said !== undefined) e.textContent = said; return e; };
  var chapter = "", info = P.pages.map(function (p, i) {
    var s = p.querySelector(":scope > section"), get = function (k) { return ((s && s.getAttribute(k)) || "").trim(); };
    var first = !!get("data-chapter"), n = P.stops(i), times = get("data-times").split(",").map(Number).filter(function (t) { return t > 0; });
    chapter = get("data-chapter") || chapter;
    var said = TALK[i] || [], letters = function (k) { return said.length === 1 ? said[0] / n : said[k] || 0; };      // 1 つの文で書いた語りは、段に割る
    return { title: p.getAttribute("aria-label") || "", chapter: chapter, first: first, term: get("data-term"), bare: get("data-chrome") === "none", section: s, stops: n,
      // 長さの指定が無ければ、語りの字数から（1 秒 6 字）。語りも無ければ既定の長さ
      times: Array.from({ length: n }, function (_, k) { return times.length === n ? times[k] : Math.max(DUR, Math.round(letters(k) / 6 * 1000)); }) };
  });
  var total = info.reduce(function (a, x) { return a + x.stops; }, 0);
  var index = function (p, k) { return info.slice(0, p).reduce(function (a, x) { return a + x.stops; }, 0) + k; };
  var now = function () { return index(P.page, P.stop); };

  // --- 効果音（その場で作る。ファイルは持たない） ---
  var S = { on: !!CFG.sound, ctx: null, out: null, last: {}, log: [], timers: [] };
  function audio() {
    if (!S.ctx) {
      var C = window.AudioContext || window.webkitAudioContext;
      if (!C) return null;
      S.ctx = new C(); S.out = S.ctx.createGain(); S.out.gain.value = 0.5; S.out.connect(S.ctx.destination);
    }
    if (S.ctx.state === "suspended") S.ctx.resume();
    return S.ctx;
  }
  var env = function (g, t, peak, up, down) { g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + up); g.gain.exponentialRampToValueAtTime(0.0001, t + up + down); };
  function tone(ac, out, t, hz, to, peak, up, down, type) {
    var o = ac.createOscillator(), g = ac.createGain();
    o.type = type || "sine"; o.frequency.setValueAtTime(hz, t); if (to) o.frequency.exponentialRampToValueAtTime(to, t + up + down / 2);
    env(g, t, peak, up, down); o.connect(g).connect(out); o.start(t); o.stop(t + up + down + 0.05);
  }
  function breeze(ac, out, t, from, to, peak, up, down, q) {
    var len = up + down, b = ac.createBuffer(1, Math.ceil(ac.sampleRate * len), ac.sampleRate), d = b.getChannelData(0), s = ac.createBufferSource(), f = ac.createBiquadFilter(), g = ac.createGain();
    for (var i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    s.buffer = b; f.type = "bandpass"; f.Q.value = q; f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + len * 0.9);
    env(g, t, peak, up, down); s.connect(f).connect(g).connect(out); s.start(t); s.stop(t + len);
  }
  var SOUNDS = {
    page: function (ac, out, t) { breeze(ac, out, t, 500, 2600, 0.16, 0.25, 0.3, 1.2); },
    step: function (ac, out, t) { tone(ac, out, t, 1150, 0, 0.045, 0.003, 0.05); },
    pop: function (ac, out, t) { tone(ac, out, t, 420, 900, 0.4, 0.008, 0.12); },
    ping: function (ac, out, t) { tone(ac, out, t, 1320, 0, 0.2, 0.005, 0.4); tone(ac, out, t, 1980, 0, 0.09, 0.005, 0.4); },
    wire: function (ac, out, t) { breeze(ac, out, t, 1500, 4200, 0.07, 0.08, 0.27, 2); },
    pen: function (ac, out, t) { breeze(ac, out, t, 3000, 3400, 0.09, 0.05, 0.85, 0.9); },
    fly: function (ac, out, t) { breeze(ac, out, t, 600, 2200, 0.12, 0.35, 0.45, 1.4); },
    strike: function (ac, out, t) { tone(ac, out, t, 110, 0, 0.16, 0.01, 0.26, "sawtooth"); },
    tick: function (ac, out, t) { tone(ac, out, t, 2200, 0, 0.04, 0.002, 0.025, "square"); }
  };
  function sfx(name, wait) {
    if (!S.on) return;
    var run = function () {
      var t = performance.now();
      if (t - (S.last[name] === undefined ? -1e9 : S.last[name]) < 60) return;
      S.last[name] = t; S.log.push({ name: name, t: t });
      var ac = audio();
      if (ac) try { SOUNDS[name](ac, S.out, ac.currentTime + 0.01); } catch (e) { /* 音を出せない場では黙る */ }
    };
    if (wait) S.timers.push(setTimeout(run, wait)); else run();
  }
  /** この段で起きることに合わせて鳴らす。戻るときは鳴らさない。 */
  function ring(d) {
    S.timers.forEach(clearTimeout); S.timers = [];
    if (!d.forward) return;
    sfx(d.stop === 0 ? "page" : "step");
    if (d.stop === 0) return;
    var page = P.pages[d.page], v = String(M.stops(page)[d.stop]);
    var hit = function (k) { return Array.prototype.filter.call(page.querySelectorAll("[data-" + k + "]"), function (e) { return e.getAttribute("data-" + k).split("-")[0].trim() === v; }); };
    var late = function (e) { return parseFloat(e.getAttribute("data-delay")) || 0; };
    if (hit("step").length) sfx("pop", 120);
    hit("wire").forEach(function (e) { sfx("wire", 60 + late(e)); });
    hit("ring").forEach(function (e) { sfx("pen", 60 + late(e)); });
    hit("fly").forEach(function (e) { sfx("fly", 20 + late(e)); sfx("pop", (parseFloat(e.getAttribute("data-dur")) || 900 * MOVE) + late(e)); });
    if (hit("strike").length) sfx("strike", 200);
    if (hit("hl").length) sfx("ping", 90);
    if (hit("count").length) for (var i = 0; i < 12; i++) sfx("tick", 60 + i * 90 * MOVE);
  }

  // --- 画面の部品 ---
  var guide = make("div", "qs-guide"), crumb = make("div", "qs-crumb"), dots = make("div", "qs-dots"), bar = make("div", "qs-bar");
  guide.setAttribute("aria-hidden", "true");
  guide.append(crumb, dots, bar);
  if (CFG.guide !== false) stage.append(guide);
  var dock = make("div", "qs-dock"), notes = make("div", "qs-notes"), over = make("div", "qs-over"), said = make("span", "qs-pos");
  dock.setAttribute("role", "toolbar"); dock.setAttribute("aria-label", "発表の操作");
  notes.setAttribute("role", "note"); notes.setAttribute("aria-label", "話す台本"); notes.hidden = true;
  over.setAttribute("role", "dialog"); over.setAttribute("aria-label", "ページの一覧"); over.hidden = true;
  function button(text, key, fn) {
    var b = make("button", "", text);
    b.type = "button"; b.title = text + "（" + key + " キー）";
    b.addEventListener("click", function (e) { e.stopPropagation(); fn(); });
    dock.append(b);
    return b;
  }
  button("前へ", "←", function () { play(false); P.prev(); });
  button("次へ", "→", function () { P.next(); });
  button("一覧", "O", function () { overview(over.hidden); });
  var bPlay = button("自動再生", "P", function () { play(!playing); });
  var bNotes = NOTES.length ? button("話す台本", "N", function () { showNotes(notes.hidden); }) : null;
  var bSound = button("音", "M", function () { sound(!S.on); });
  var bMusic = CFG.bgm ? button("曲", "B", function () { music(bgm.muted); }) : null;
  if (bMusic) bMusic.setAttribute("aria-pressed", "true");
  button("全画面", "F", full);
  dock.append(said);
  document.body.append(dock, notes, over);
  function full() { var d = document, r = d.fullscreenElement ? d.exitFullscreen() : d.documentElement.requestFullscreen && d.documentElement.requestFullscreen(); if (r && r.catch) r.catch(function () { /* 許されない枠の中 */ }); }
  function showNotes(on) { if (!bNotes) return; notes.hidden = !on; bNotes.setAttribute("aria-pressed", String(on)); }
  function sound(on) { S.on = on; bSound.setAttribute("aria-pressed", String(on)); if (on) { audio(); sfx("ping"); } }

  function chrome() {
    var x = info[P.page], n = now(), terms = [];
    info.slice(0, P.page + 1).forEach(function (y) { if (y.term && terms.indexOf(y.term) < 0) terms.push(y.term); });
    guide.hidden = x.bare;
    if (x.section) guide.style.color = getComputedStyle(x.section).color;
    crumb.replaceChildren();
    if (x.chapter) crumb.append(make("b", "", x.chapter));
    terms.slice(-4).forEach(function (t, i, a) { crumb.append(make("span", x.term && i === a.length - 1 ? "new" : "", t)); });
    dots.replaceChildren();
    if (x.stops > 1) for (var i = 0; i < x.stops; i++) dots.append(make("i", i === P.stop ? "now" : i < P.stop ? "done" : ""));
    bar.style.width = (n + 1) / total * 100 + "%";
    said.textContent = (P.page + 1) + " / " + info.length + (x.stops > 1 ? "（動き " + (P.stop + 1) + " / " + x.stops + "）" : "");
    var t = NOTES[P.page] || [];
    notes.textContent = (t.length > 1 ? t[P.stop] : t[0]) || "（この動きの台本は無い）";
  }

  /** 一覧。ページの最後の形を縮めて並べる（絵は持たない。開いたときに写す）。 */
  function overview(on) {
    if (on) {
      play(false);
      over.replaceChildren(make("h2", "", document.title));
      var grid = make("div", "qs-grid");
      info.forEach(function (x, i) {
        if (x.first) grid.append(make("h3", "", x.chapter));
        var card = make("div", "qs-card" + (i === P.page ? " now" : "")), open = make("button", "qs-mini"), frame = make("span", "qs-frame"), page = P.pages[i];
        open.type = "button"; open.setAttribute("aria-label", (i + 1) + "枚目を開く: " + x.title);
        page.classList.add("qs-on"); M.apply(page);
        var copy = page.cloneNode(true);
        page.classList.remove("qs-on");
        copy.setAttribute("aria-hidden", "true"); copy.inert = true;
        frame.append(copy); open.append(frame, make("b", "", (i + 1) + "　" + x.title));
        open.addEventListener("click", function () { jump(i, 0); });
        card.append(open);
        if (x.stops > 1) {
          var row = make("div", "qs-steps");
          for (var k = 0; k < x.stops; k++) (function (k) {
            var b = make("button", "", String(k + 1));
            b.type = "button"; b.setAttribute("aria-label", (i + 1) + "枚目の " + (k + 1) + " 番目の動きを開く");
            b.addEventListener("click", function () { jump(i, k); });
            row.append(b);
          })(k);
          card.append(row);
        }
        grid.append(card);
      });
      over.append(grid);
      P.go(P.page, P.stop);
    }
    over.hidden = !on;
    document.documentElement.classList.toggle("qs-listing", on);      // 縮めた写しのグラデーションや切り抜きは、もとのページの定義を引く。しまうと消えるので、後ろに置いておく
    stage.inert = on;
    if (on) { var b = over.querySelector(".now button"); if (b) b.focus(); } else over.replaceChildren();
  }
  function jump(p, k) { overview(false); P.go(p, k); }

  // --- 自動再生と曲 ---
  var playing = false, timer = 0, bgm = null, fade = 0, volume = CFG.bgm_volume === undefined ? 0.55 : CFG.bgm_volume;
  if (CFG.bgm) bgm = new Audio(CFG.bgm);
  function music(on) { if (!bgm) return; bgm.muted = !on; bMusic.setAttribute("aria-pressed", String(on)); }
  var clock = function () { var t = 0; info.forEach(function (x, i) { x.times.forEach(function (d, k) { if (index(i, k) < now()) t += d; }); }); return t / 1000; };
  function fadeTo(v, then) {
    clearInterval(fade);
    var from = bgm.volume, i = 0;
    fade = setInterval(function () { i++; bgm.volume = Math.max(0, Math.min(1, from + (v - from) * i / 20)); if (i >= 20) { clearInterval(fade); if (then) then(); } }, 30);
  }
  function arm() {
    clearTimeout(timer);
    if (!playing || document.documentElement.classList.contains("qs-checking")) return;
    if (bgm && !bgm.paused && Math.abs(bgm.currentTime - clock()) > 1.2) bgm.currentTime = clock();
    timer = setTimeout(function () { if (!P.next()) play(false, true); }, info[P.page].times[P.stop]);
  }
  /** ended: 最後まで来て止まった。here: 最後の段からでも、頭に戻さずに始める（動画）。 */
  function play(on, ended, here) {
    if (on === playing) return;
    if (on && !here && now() === total - 1) P.go(0, 0);
    playing = on;
    bPlay.textContent = on ? "一時停止" : "自動再生"; bPlay.setAttribute("aria-pressed", String(on));
    if (bgm) {
      if (on) { bgm.currentTime = clock(); bgm.volume = 0; var r = bgm.play(); if (r && r.catch) r.catch(function () { /* 操作の前は鳴らせない */ }); fadeTo(volume); }
      else if (!ended) fadeTo(0, function () { bgm.pause(); });              // 最後まで来たときは、曲の終わりを聞かせる
    }
    arm();
  }

  // --- 埋め込みの口（iframe の中だけ。親へ位置を知らせ、親から next・prev・goto を受ける） ---
  var parent = window.parent !== window ? window.parent : null, sent = -1;
  var post = function (m) { try { parent.postMessage(Object.assign({ namespace: "motion-slide", version: 1 }, m), "*"); } catch (e) { /* 知らせられなくても画面は止めない */ } };
  var change = function () { sent = now(); post({ type: "change", scene: P.page, beat: P.stop, index: sent, total: total }); };
  var ready = function () { post({ type: "ready", scenes: info.length, beats: total }); };
  if (parent) addEventListener("message", function (e) {
    var d = e.data;
    if (e.source !== parent || !d || typeof d !== "object" || d.namespace !== "motion-slide" || d.version !== 1) return;
    if (d.type === "request-state") { ready(); change(); }
    else if (d.type === "command") {
      if (d.name === "next") P.next();
      else if (d.name === "prev") P.prev();
      else if (d.name === "goto" && Number.isInteger(d.index) && d.index >= 0 && d.index < total) { var p = 0, k = d.index; while (k >= info[p].stops) k -= info[p++].stops; P.go(p, k); }
    }
  });

  document.addEventListener("qs:move", function (e) {
    if (document.documentElement.classList.contains("qs-checking")) return;
    chrome(); ring(e.detail); arm();
    if (parent && now() !== sent) { change(); if (sent === total - 1) post({ type: "end", total: total }); }
  });
  var held = false;                                       // 検査のあいだは、曲も止める（終わったら、時刻表の位置から鳴らす）
  document.addEventListener("qs:checking", function (e) {
    if (e.detail) { held = playing && !!bgm && !bgm.paused; if (held) bgm.pause(); }
    else if (held && playing) { held = false; bgm.currentTime = clock(); var r = bgm.play(); if (r && r.catch) r.catch(function () { /* 鳴らせなくても進める */ }); }
    arm();
  });
  addEventListener("keydown", function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || /^(input|textarea|select)$/.test(e.target.localName || "")) return;
    var k = e.key.toLowerCase(), done = true;
    if (!over.hidden) { if (k === "escape" || k === "o") overview(false); else if (["arrowright", "arrowleft", "arrowup", "arrowdown", " ", "enter", "pagedown", "pageup", "home", "end"].indexOf(k) < 0) return; e.stopImmediatePropagation(); if (k === "escape" || k === "o") e.preventDefault(); return; }
    if (k === "o" || k === "escape") overview(true);
    else if (k === "p" || k === "a") play(!playing);
    else if (k === "n") showNotes(notes.hidden);
    else if (k === "m") sound(!S.on);
    else if (k === "b" && bgm) music(bgm.muted);
    else if (k === "f") full();
    else done = false;
    if (done) e.preventDefault();
  }, true);
  over.addEventListener("click", function (e) { e.stopPropagation(); if (e.target === over) overview(false); });
  [dock, notes].forEach(function (x) { x.addEventListener("click", function (e) { e.stopPropagation(); }); });
  // 操作の並びは、手を動かしているあいだだけ出す
  var idle = 0, wake = function () { dock.classList.add("on"); clearTimeout(idle); idle = setTimeout(function () { if (!dock.contains(document.activeElement)) dock.classList.remove("on"); }, 2600); };
  addEventListener("pointermove", wake); addEventListener("focusin", wake);
  addEventListener("beforeprint", function () { play(false); overview(false); });

  bSound.setAttribute("aria-pressed", String(S.on)); bPlay.setAttribute("aria-pressed", "false"); if (bNotes) bNotes.setAttribute("aria-pressed", "false");
  chrome();
  if (parent) { ready(); change(); }
  if (CFG.autoplay) play(true);

  /** 効果音の記録を、頭からの時刻に並べた 1 本の音にする（動画に重ねる。16 ビット・44.1kHz・モノラル）。 */
  function mix(log, sec) {
    var oc = new OfflineAudioContext(1, Math.ceil(44100 * sec), 44100), out = oc.createGain();
    out.gain.value = 0.5; out.connect(oc.destination);
    log.forEach(function (x) { if (x.t >= 0 && x.t / 1000 < sec) SOUNDS[x.name](oc, out, x.t / 1000 + 0.001); });
    return oc.startRendering().then(function (b) {
      var d = b.getChannelData(0), n = new Int16Array(d.length), s = "";
      for (var i = 0; i < d.length; i++) n[i] = Math.max(-1, Math.min(1, d[i])) * 32767;
      var u = new Uint8Array(n.buffer);
      for (i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768));
      return btoa(s);
    });
  }
  window.QSStage = { play: function (on, here) { play(on, false, here); }, overview: overview, sound: sound, mix: mix, get playing() { return playing; }, get log() { return S.log; }, times: info.map(function (x) { return x.times; }) };
})();

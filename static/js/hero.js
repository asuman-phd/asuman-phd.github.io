/* The opening map: GISA-new year of first detection, drawn year by year.

   Each city tile is an 8-bit greyscale PNG whose pixel value is the GISA year code
   (tools/make_hero.py): 0 none, 19 mapped by 2001, 20..39 first detected 2002..2021
   (code n >= 3 is the year n + 1982). The page reads the codes once and repaints the
   canvas for each year with a colour look-up table. No numbers are computed here. */
(function () {
  "use strict";
  var fig = document.querySelector(".hero-map");
  if (!fig || !window.HTMLCanvasElement) return;

  var cities = JSON.parse(fig.getAttribute("data-cities"));
  var canvas = fig.querySelector(".hero-map__canvas");
  var still = fig.querySelector(".hero-map__still");
  var yearEl = fig.querySelector(".hero-map__year");
  var cityEl = fig.querySelector(".hero-map__city");
  var slider = fig.querySelector(".hero-map__slider");
  var playBtn = fig.querySelector(".hero-map__play");
  var loading = fig.querySelector(".hero-map__loading");
  var insetDot = fig.querySelector(".hero-map__inset-dot");
  var tabs = fig.querySelectorAll(".hero-map__tabs button");
  var ctx = canvas.getContext("2d");
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var BASE = 19, FIRST = 2002, LAST = 2021;
  var codeOf = function (year) { return year <= 2001 ? BASE : year - 1982; };

  /* colour ramp for 2002..2021 (inferno-like; same stops as the legend bar) */
  var STOPS = [[0, [66, 10, 104]], [0.25, [147, 38, 103]], [0.5, [221, 81, 58]], [0.75, [252, 165, 10]], [1, [252, 255, 164]]];
  function ramp(t) {
    for (var i = 1; i < STOPS.length; i++) {
      if (t <= STOPS[i][0]) {
        var a = STOPS[i - 1], b = STOPS[i], f = (t - a[0]) / (b[0] - a[0]);
        return [0, 1, 2].map(function (k) { return Math.round(a[1][k] + (b[1][k] - a[1][k]) * f); });
      }
    }
    return STOPS[STOPS.length - 1][1];
  }
  var little = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;
  function pack(r, g, b) { return little ? (255 << 24 | b << 16 | g << 8 | r) >>> 0 : (r << 24 | g << 16 | b << 8 | 255) >>> 0; }
  var BG = pack(14, 17, 22), GREY = pack(91, 97, 106), FLASH = pack(255, 250, 230);
  var COLORS = new Uint32Array(40);
  for (var c = 20; c <= 39; c++) { var rgb = ramp((c - 20) / 19); COLORS[c] = pack(rgb[0], rgb[1], rgb[2]); }

  var state = { key: null, codes: null, size: 0, image: null, pixels: null, year: LAST, timer: null };
  var cache = {};

  function load(city) {
    if (cache[city.key]) return Promise.resolve(cache[city.key]);
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.decoding = "async";
      img.onload = function () {
        /* sample to the displayed resolution: nearest neighbour, so codes stay codes */
        var full = img.naturalWidth;
        var want = Math.max(500, Math.round(canvas.clientWidth * (window.devicePixelRatio || 1)));
        var step = Math.max(1, Math.floor(full / want));
        while (full % step) step--;
        var size = full / step;
        var off = document.createElement("canvas");
        off.width = full; off.height = full;
        var octx = off.getContext("2d", { willReadFrequently: true });
        octx.imageSmoothingEnabled = false;
        octx.drawImage(img, 0, 0);
        var src = octx.getImageData(0, 0, full, full).data;
        var codes = new Uint8Array(size * size);
        for (var y = 0, i = 0; y < size; y++) {
          var row = (y * step) * full;
          for (var x = 0; x < size; x++, i++) codes[i] = src[(row + x * step) * 4];
        }
        cache[city.key] = { codes: codes, size: size };
        resolve(cache[city.key]);
      };
      img.onerror = reject;
      img.src = city.src;
    });
  }

  function paint(year) {
    if (!state.codes) return;
    var limit = codeOf(year), flash = year >= FIRST ? limit : -1;
    var codes = state.codes, px = state.pixels;
    for (var i = 0, n = codes.length; i < n; i++) {
      var v = codes[i];
      px[i] = v === 0 || v > limit ? BG : v === BASE ? GREY : v === flash ? FLASH : COLORS[v];
    }
    ctx.putImageData(state.image, 0, 0);
    yearEl.textContent = year <= 2001 ? "2001" : String(year);
    slider.value = String(year);
    state.year = year;
  }

  function stop() {
    if (state.timer) { clearTimeout(state.timer); state.timer = null; }
    fig.classList.remove("is-playing");
    playBtn.setAttribute("aria-label", "Play the years");
  }
  function play(from) {
    stop();
    fig.classList.add("is-playing");
    playBtn.setAttribute("aria-label", "Pause");
    var y = from;
    (function step() {
      paint(y);
      if (y >= LAST) { state.timer = setTimeout(function () { paint(LAST + 0); stop(); paintFinal(); }, 700); return; }
      y += 1;
      state.timer = setTimeout(step, y === FIRST ? 900 : 360);
    })();
  }
  function paintFinal() {
    /* final frame without the flash, so 2021 shows in its ramp colour */
    var codes = state.codes, px = state.pixels;
    for (var i = 0, n = codes.length; i < n; i++) {
      var v = codes[i];
      px[i] = v === 0 ? BG : v === BASE ? GREY : COLORS[v];
    }
    ctx.putImageData(state.image, 0, 0);
  }

  function show(city, autoplay) {
    stop();
    loading.hidden = false;
    tabs.forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.city === city.key ? "true" : "false"); });
    cityEl.textContent = city.label;
    insetDot.setAttribute("cx", city.x); insetDot.setAttribute("cy", city.y);
    still.src = city.still;
    still.alt = still.alt.replace(/around [^:]+:/, "around " + city.label + ":");
    load(city).then(function (d) {
      loading.hidden = true;
      state.key = city.key; state.codes = d.codes; state.size = d.size;
      canvas.width = d.size; canvas.height = d.size;
      state.image = ctx.createImageData(d.size, d.size);
      state.pixels = new Uint32Array(state.image.data.buffer);
      fig.classList.add("is-live");
      if (autoplay && !reduce) play(2001); else { paint(LAST); paintFinal(); }
    }).catch(function () { loading.textContent = "Map unavailable"; });
  }

  tabs.forEach(function (b) {
    b.addEventListener("click", function () {
      var city = cities.filter(function (c) { return c.key === b.dataset.city; })[0];
      show(city, true);
    });
  });
  slider.addEventListener("input", function () {
    stop();
    var y = parseInt(slider.value, 10);
    if (y >= LAST) { paint(LAST); paintFinal(); } else paint(y);
  });
  playBtn.addEventListener("click", function () {
    if (fig.classList.contains("is-playing")) { stop(); return; }
    play(state.year >= LAST ? 2001 : state.year);
  });

  /* start when the map is on screen */
  var first = cities[0];
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      if (entries.some(function (e) { return e.isIntersecting; })) { io.disconnect(); show(first, true); }
    }, { threshold: 0.35 });
    io.observe(fig);
  } else {
    show(first, false);
  }
})();

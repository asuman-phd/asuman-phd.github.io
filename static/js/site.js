/* Site-wide behaviour: theme switch, the scale-bar reading progress,
   the coordinate readout and the skills legend. Everything degrades to plain HTML. */
(function () {
  "use strict";
  var root = document.documentElement;

  /* ---- theme ---- */
  var toggle = document.querySelector(".theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var current = root.getAttribute("data-theme") ||
        (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      var next = current === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("theme", next); } catch (e) { /* private mode */ }
    });
  }

  /* ---- scale bar = reading progress ---- */
  var bar = document.querySelector(".scalebar__fill");
  if (bar) {
    var ticking = false;
    var update = function () {
      var max = document.documentElement.scrollHeight - window.innerHeight;
      var p = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
      bar.style.setProperty("--progress", p.toFixed(4));
      ticking = false;
    };
    window.addEventListener("scroll", function () {
      if (!ticking) { ticking = true; window.requestAnimationFrame(update); }
    }, { passive: true });
    update();
  }

  /* ---- coordinate readout follows the section in view ---- */
  var readout = document.querySelector(".readout");
  var placed = document.querySelectorAll("[data-coords]");
  if (readout && placed.length && "IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) readout.textContent = e.target.getAttribute("data-coords");
      });
    }, { rootMargin: "-40% 0px -55% 0px" });
    placed.forEach(function (el) { io.observe(el); });
  }

  /* ---- legend: light up the work that used a skill ---- */
  document.querySelectorAll(".legend").forEach(function (legend) {
    var scope = legend.closest(".sheets") || document;
    var cards = scope.querySelectorAll(".card[data-skills]");
    var buttons = legend.querySelectorAll(".legend__item");
    var status = legend.querySelector(".legend__status");
    var clear = legend.querySelector(".legend__clear");
    var labels = {};
    buttons.forEach(function (b) { labels[b.dataset.skill] = b.querySelector(".legend__label").textContent; });

    function apply() {
      var on = [];
      buttons.forEach(function (b) { if (b.getAttribute("aria-pressed") === "true") on.push(b.dataset.skill); });
      var shown = 0;
      cards.forEach(function (c) {
        var skills = c.dataset.skills.split(" ");
        var match = on.length === 0 || on.some(function (s) { return skills.indexOf(s) !== -1; });
        c.classList.toggle("is-dimmed", !match);
        c.classList.toggle("is-match", on.length > 0 && match);
        if (match) shown++;
      });
      if (clear) clear.hidden = on.length === 0;
      if (status) {
        status.textContent = on.length === 0 ? "" :
          shown + " of " + cards.length + " shown: " + on.map(function (s) { return labels[s]; }).join(" or ");
      }
    }
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") === "true" ? "false" : "true");
        apply();
      });
    });
    if (clear) clear.addEventListener("click", function () {
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
      apply();
    });
  });
})();

/* The route map: as each step scrolls into view, light its states and pins.
   Without JavaScript the map shows every state visited, all at once. */
(function () {
  "use strict";
  var section = document.querySelector(".journey");
  if (!section || !("IntersectionObserver" in window)) return;
  var paths = section.querySelectorAll(".journey__states path");
  var pins = section.querySelectorAll(".pin");
  var steps = section.querySelectorAll(".step");
  section.classList.add("is-driven");

  function activate(step) {
    steps.forEach(function (s) { s.classList.toggle("is-active", s === step); });
    var states = step.dataset.states.split("|");
    var all = states.indexOf("*") !== -1;
    paths.forEach(function (p) {
      p.classList.toggle("is-lit", all || states.indexOf(p.dataset.name) !== -1);
    });
    var showPins = step.dataset.pins.split(" ");
    pins.forEach(function (g) { g.classList.toggle("is-shown", showPins.indexOf(g.dataset.pin) !== -1); });
  }

  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) { if (e.isIntersecting) activate(e.target); });
  }, { rootMargin: "-45% 0px -45% 0px" });
  steps.forEach(function (s) { io.observe(s); });
  activate(steps[0]);
})();

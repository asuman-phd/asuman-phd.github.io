/* The contact form. With a Web3Forms key it posts the message and confirms on the page;
   without one it opens the visitor's email app with the message filled in.
   Without JavaScript the form still submits (to Web3Forms, or as a mailto form). */
(function () {
  "use strict";
  var form = document.querySelector(".contact-form");
  if (!form) return;
  var status = form.querySelector(".form-status");
  var button = form.querySelector('button[type="submit"]');
  var to = form.getAttribute("data-to");
  var key = form.getAttribute("data-key");

  /* ?topic=research preselects a topic (links from the home page) */
  var m = location.search.match(/[?&]topic=([a-z]+)/);
  if (m) {
    var pre = form.querySelector('input[name="topic"][value="' + m[1] + '"]');
    if (pre) pre.checked = true;
  }

  function say(text, kind) {
    status.textContent = text;
    status.className = "form-status" + (kind ? " is-" + kind : "");
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!form.reportValidity()) return;
    var d = new FormData(form);
    if (d.get("website")) return; /* a bot filled the hidden field */
    var picked = form.querySelector('input[name="topic"]:checked');
    var topic = picked ? picked.getAttribute("data-label") : "Message";
    var name = String(d.get("name")).trim();
    var org = String(d.get("organisation") || "").trim();
    var subject = topic + ": " + name + (org ? ", " + org : "");

    if (!key) {
      var body = String(d.get("message")) + "\n\n" + name + (org ? ", " + org : "") + "\n" + d.get("email");
      window.location.href = "mailto:" + to + "?subject=" + encodeURIComponent(subject) +
        "&body=" + encodeURIComponent(body);
      say("Your email app should open with the message ready to send. If it does not, write to " + to + ".");
      return;
    }

    button.disabled = true;
    say("Sending…");
    fetch("https://api.web3forms.com/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify({
        access_key: key, subject: "[ashishsuman.org] " + subject, from_name: "ashishsuman.org",
        name: name, email: d.get("email"), organisation: org, topic: topic, message: d.get("message")
      })
    }).then(function (r) {
      return r.json().then(function (j) { return { ok: r.ok && j.success !== false }; });
    }).then(function (res) {
      if (!res.ok) throw new Error("not sent");
      form.reset();
      say("Thank you, your message has been sent.", "ok");
    }).catch(function () {
      say("Sorry, the message could not be sent. Please write to " + to + " instead.", "error");
    }).then(function () { button.disabled = false; });
  });
})();

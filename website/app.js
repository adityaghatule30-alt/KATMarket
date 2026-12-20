(function () {
  "use strict";
  function onReady(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fn);
    else fn();
  }
  onReady(function () {
    var cfg = window.KAT_CONFIG || {};

    // Links from config.js (single place to edit); HTML hrefs are the fallback.
    if (cfg.DISCORD_INVITE_URL) document.querySelectorAll(".js-invite").forEach(function (a) { a.href = cfg.DISCORD_INVITE_URL; });
    if (cfg.DISCORD_SERVER_URL) document.querySelectorAll(".js-server").forEach(function (a) { a.href = cfg.DISCORD_SERVER_URL; });

    var year = document.getElementById("year");
    if (year) year.textContent = String(new Date().getFullYear());

    // Mobile nav
    var toggle = document.getElementById("nav-toggle");
    var nav = document.getElementById("primary-nav");
    if (toggle && nav) {
      toggle.addEventListener("click", function () {
        var open = nav.classList.toggle("open");
        toggle.setAttribute("aria-expanded", String(open));
      });
      nav.addEventListener("click", function (e) {
        if (e.target.closest("a")) { nav.classList.remove("open"); toggle.setAttribute("aria-expanded", "false"); }
      });
    }

    // Ticker: duplicate track for seamless loop
    var track = document.getElementById("ticker-track");
    if (track) track.innerHTML += track.innerHTML;

    // Hero listing mock tabs
    var listings = {
      car:      { id: "KAT-VEH-000145", title: "BMW M4 Competition", k1: "Mileage", v1: "12,400 km", k2: "Previous owners", v2: "1", seller: "@RacerKing", price: "$4,850,000" },
      skin:     { id: "KAT-SKN-000089", title: "Golden Dragon Jacket", k1: "Skin ID", v1: "#4471", k2: "Rarity", v2: "Legendary", seller: "@StyleQueen", price: "$920,000" },
      house:    { id: "KAT-HSE-000037", title: "Vinewood Villa No. 12", k1: "Property no.", v1: "12", k2: "Type", v2: "House", seller: "@EstatePro", price: "$18,500,000" },
      business: { id: "KAT-BIZ-000021", title: "24/7 Store — Central", k1: "Type", v1: "Retail store", k2: "Profit proof", v2: "Staff checked", seller: "@BizTycoon", price: "$32,000,000" }
    };
    var tabs = document.querySelectorAll(".mock-tab");
    function setMock(cat) {
      var d = listings[cat]; if (!d) return;
      var map = { "mock-id": d.id, "mock-title": d.title, "mock-k1": d.k1, "mock-v1": d.v1, "mock-k2": d.k2, "mock-v2": d.v2, "mock-seller": d.seller, "mock-price": d.price, "mock-foot-id": d.id };
      Object.keys(map).forEach(function (id) { var el = document.getElementById(id); if (el) el.textContent = map[id]; });
      tabs.forEach(function (t) { t.setAttribute("aria-selected", String(t.dataset.cat === cat)); });
    }
    tabs.forEach(function (t) { t.addEventListener("click", function () { setMock(t.dataset.cat); }); });

    // Command search
    var search = document.getElementById("cmd-search");
    var grid = document.getElementById("cmd-grid");
    var empty = document.getElementById("cmd-empty");
    if (search && grid) {
      search.addEventListener("input", function () {
        var q = search.value.trim().toLowerCase(), shown = 0;
        grid.querySelectorAll(".cmd").forEach(function (c) {
          var hit = !q || c.textContent.toLowerCase().indexOf(q) !== -1;
          c.style.display = hit ? "" : "none";
          if (hit) shown++;
        });
        if (empty) empty.style.display = shown ? "none" : "block";
      });
    }

    // Reveal on scroll
    var revealEls = document.querySelectorAll(".reveal");
    if ("IntersectionObserver" in window) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
      }, { threshold: 0.12 });
      revealEls.forEach(function (el) { io.observe(el); });
    } else {
      revealEls.forEach(function (el) { el.classList.add("in"); });
    }

    // Contact form: real POST on Netlify; honest message in local preview
    var form = document.getElementById("contact-form");
    var status = document.getElementById("form-status");
    if (form) {
      form.addEventListener("submit", function (e) {
        var host = window.location.hostname;
        if (host === "" || host === "localhost" || host === "127.0.0.1" || window.location.protocol === "file:") {
          e.preventDefault();
          if (status) status.textContent = "Preview mode — the form works once hosted on Netlify. Fastest: join our Discord.";
          return;
        }
        e.preventDefault();
        if (status) status.textContent = "Sending…";
        fetch("/", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams(new FormData(form)).toString() })
          .then(function (r) {
            if (!r.ok) throw new Error("bad response");
            form.reset();
            if (status) status.textContent = "✅ Message sent. We'll reply soon — or ping us in Discord for a faster answer.";
          })
          .catch(function () {
            if (status) status.textContent = "Couldn't send here — please join our Discord server instead.";
          });
      });
    }
  });
})();

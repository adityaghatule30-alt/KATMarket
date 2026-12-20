(function () {
  "use strict";

  function onReady(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else {
      fn();
    }
  }

  onReady(function () {
    var config = window.KAT_CONFIG || {};
    var inviteUrl = typeof config.DISCORD_INVITE_URL === "string"
      ? config.DISCORD_INVITE_URL.trim()
      : "";

    // Wire invite buttons. A real URL opens Discord in a new tab;
    // "#" (not configured yet) falls back to the setup section.
    document.querySelectorAll(".js-invite").forEach(function (el) {
      if (inviteUrl && inviteUrl !== "#") {
        el.setAttribute("href", inviteUrl);
        el.setAttribute("target", "_blank");
        el.setAttribute("rel", "noopener noreferrer");
      } else {
        el.setAttribute("href", "#how");
        el.removeAttribute("target");
        el.removeAttribute("rel");
      }
    });

    // Mobile navigation toggle.
    var toggle = document.querySelector(".nav-toggle");
    var nav = document.getElementById("primary-nav");
    if (toggle && nav) {
      toggle.addEventListener("click", function () {
        var expanded = toggle.getAttribute("aria-expanded") === "true";
        toggle.setAttribute("aria-expanded", String(!expanded));
        nav.classList.toggle("nav-open", !expanded);
      });

      // Close the menu after choosing a destination.
      nav.querySelectorAll("a").forEach(function (link) {
        link.addEventListener("click", function () {
          toggle.setAttribute("aria-expanded", "false");
          nav.classList.remove("nav-open");
        });
      });

      // Close on Escape and return focus to the toggle.
      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && nav.classList.contains("nav-open")) {
          toggle.setAttribute("aria-expanded", "false");
          nav.classList.remove("nav-open");
          toggle.focus();
        }
      });
    }

    // Smooth scrolling, unless the user prefers reduced motion.
    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    document.querySelectorAll('a[href^="#"]').forEach(function (link) {
      link.addEventListener("click", function (event) {
        var id = link.getAttribute("href");
        if (!id || id === "#") return;
        var target = document.querySelector(id);
        if (!target) return;
        event.preventDefault();
        target.scrollIntoView({
          behavior: reduceMotion.matches ? "auto" : "smooth",
          block: "start"
        });
        // Move focus for keyboard / screen-reader users without a jump.
        if (!target.hasAttribute("tabindex")) {
          target.setAttribute("tabindex", "-1");
        }
        target.focus({ preventScroll: true });
        if (window.history && window.history.pushState) {
          window.history.pushState(null, "", id);
        }
      });
    });

    // Footer year.
    var year = document.getElementById("year");
    if (year) {
      year.textContent = String(new Date().getFullYear());
    }
  });
})();

/* v3 contact form: native Netlify Forms POST when hosted on Netlify.
   Locally (file:// or localhost) there is no form backend, so say so
   instead of pretending the message was sent. */
(function () {
  "use strict";
  function onReady(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else { fn(); }
  }
  onReady(function () {
    var form = document.querySelector('form[name="contact"]');
    var status = document.getElementById("form-status");
    if (!form || !status) return;
    form.addEventListener("submit", function (event) {
      var host = window.location.hostname;
      var isLocal = window.location.protocol === "file:" ||
        host === "" || host === "localhost" || host === "127.0.0.1";
      if (isLocal) {
        event.preventDefault();
        status.textContent = "This preview has no form backend. " +
          "The form delivers via Netlify Forms once the site is hosted on Netlify.";
      }
      /* On Netlify: no interception — native POST, Netlify records it. */
    });
  });
})();

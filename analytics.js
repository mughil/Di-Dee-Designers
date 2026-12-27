(function () {
  var GA_ID = "G-8MNK3JDWDN";
  var loaded = false;

  window.dataLayer = window.dataLayer || [];
  window.gtag = window.gtag || function () {
    window.dataLayer.push(arguments);
  };

  function labelFor(link) {
    var text = (link.textContent || "").replace(/\s+/g, " ").trim();
    return text || link.getAttribute("aria-label") || "WhatsApp enquiry";
  }

  function injectGtag() {
    if (loaded) return;
    loaded = true;
    window.gtag("js", new Date());
    window.gtag("config", GA_ID);
    var script = document.createElement("script");
    script.src = "https://www.googletagmanager.com/gtag/js?id=G-8MNK3JDWDN";
    script.async = true;
    document.head.appendChild(script);
  }

  function scheduleGtag() {
    var start = function () {
      if ("requestIdleCallback" in window) {
        window.requestIdleCallback(injectGtag, { timeout: 2500 });
      } else {
        window.setTimeout(injectGtag, 1);
      }
    };
    if (document.readyState === "complete") start();
    else window.addEventListener("load", start, { once: true });
  }

  ["pointerdown", "keydown", "touchstart"].forEach(function (eventName) {
    window.addEventListener(eventName, injectGtag, { once: true, passive: true });
  });

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[href]");
    if (!link) return;
    var href = link.getAttribute("href") || "";
    if (href.indexOf("whatsapp.com") === -1 && href.indexOf("wa.me") === -1) return;
    injectGtag();
    window.gtag("event", "whatsapp_click", {
      page_path: location.pathname,
      link_label: labelFor(link)
    });
  });

  scheduleGtag();
})();

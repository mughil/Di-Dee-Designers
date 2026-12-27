(function () {
  function labelFor(link) {
    var text = (link.textContent || "").replace(/\s+/g, " ").trim();
    return text || link.getAttribute("aria-label") || "WhatsApp enquiry";
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a[href]");
    if (!link) return;
    var href = link.getAttribute("href") || "";
    if (href.indexOf("whatsapp.com") === -1 && href.indexOf("wa.me") === -1) return;
    if (typeof window.gtag !== "function") return;
    window.gtag("event", "whatsapp_click", {
      page_path: location.pathname,
      link_label: labelFor(link)
    });
  });
})();

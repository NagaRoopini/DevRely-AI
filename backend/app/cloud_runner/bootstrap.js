/* Route generated local API requests to the isolated preview backend only. */
(() => {
  const base = new URL("./", location.href).pathname;
  function target(input) {
    const u = new URL(typeof input === "string" ? input : input.url || input.href, location.href);
    const localBackend = ["localhost", "127.0.0.1"].includes(u.hostname) && u.port === "8000";
    if (!localBackend && u.origin !== location.origin) return u.href; // CSP blocks external origins
    if (u.pathname.startsWith(base + "__api/")) return u.href;
    let p = u.pathname.startsWith(base) ? u.pathname.slice(base.length) : u.pathname.replace(/^\//, "");
    return base + "__api/" + p + u.search;
  }
  const originalFetch = window.fetch.bind(window);
  window.fetch = (input, options) => originalFetch(input instanceof Request
    ? new Request(target(input), input)
    : target(input), options);
  const originalOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function(method,url,...rest) {
    return originalOpen.call(this,method,target(url),...rest);
  };
})();

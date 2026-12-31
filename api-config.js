(function () {
  var KEY = "nyayamithra_api_url";
  var params = new URLSearchParams(window.location.search);
  var fromQuery = params.get("api");

  function clean(url) {
    return String(url || "").trim().replace(/\/+$/, "");
  }

  if (fromQuery) {
    localStorage.setItem(KEY, clean(fromQuery));
  }

  var configured = clean(localStorage.getItem(KEY));
  var isLocal = ["localhost", "127.0.0.1"].indexOf(window.location.hostname) !== -1 || window.location.protocol === "file:";
  var fallback = isLocal ? "http://127.0.0.1:8000" : "https://nyayamithra-api.onrender.com";

  // Expose fallback so page-level clients can auto-recover from stale saved API URLs.
  window.NYAYAMITHRA_DEFAULT_API = fallback;

  window.NYAYAMITHRA_API = configured || fallback;
  window.setNyayaMithraApi = function (url) {
    var normalized = clean(url);
    if (!normalized) {
      localStorage.removeItem(KEY);
      window.NYAYAMITHRA_API = fallback;
      return;
    }
    localStorage.setItem(KEY, normalized);
    window.NYAYAMITHRA_API = normalized;
  };

  window.nyayaFetch = async function (path, init) {
    var options = Object.assign({}, init || {});
    var headers = new Headers(options.headers || {});
    var token = sessionStorage.getItem("nyayamithra_access_token");
    if (token) headers.set("Authorization", `Bearer ${token}`);
    options.headers = headers;

    var primary = clean(window.NYAYAMITHRA_API);
    try {
      return await fetch(`${primary}${path}`, options);
    } catch (error) {
      var secondary = clean(window.NYAYAMITHRA_DEFAULT_API);
      if (!secondary || secondary === primary) throw error;
      window.setNyayaMithraApi(secondary);
      return await fetch(`${secondary}${path}`, options);
    }
  };
})();


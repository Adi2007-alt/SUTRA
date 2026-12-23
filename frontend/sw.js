// SUTRA service worker: caches the app shell (HTML/CSS/JS) only.
//
// IMPORTANT: this does NOT enable offline biological analysis.
// The /api/v1/* endpoints are intentionally never cached here --
// analysis always requires a live request to the SUTRA backend.
// If the backend is unreachable, the app must show a clear message
// (see app.js) rather than silently failing or pretending to work.

const CACHE_NAME = "sutra-app-shell-v40";
const APP_SHELL_FILES = [
  "/index.html",
  "/styles.css",
  "/ui_gfx.js",
  "/app.js",
  "/manifest.json",
  "/icon.svg",
  "/icon-maskable.svg",
  "/codon_data.json",
];
const APP_SHELL_PATHS = new Set(["/", ...APP_SHELL_FILES]);

function isAppShellRequest(request, url) {
  if (request.method !== "GET") return false;
  if (url.origin !== self.location.origin) return false;
  if (url.pathname.startsWith("/api/")) return false;
  if (url.pathname === "/sw.js") return false;
  return APP_SHELL_PATHS.has(url.pathname);
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      cache.addAll(
        APP_SHELL_FILES.map((path) => new Request(path, { cache: "no-cache" }))
      )
    )
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter(
              (key) => key.startsWith("sutra-app-shell-") && key !== CACHE_NAME
            )
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") {
    return;
  }

  const url = new URL(event.request.url);

  // Never intercept API requests or the service worker script itself --
  // analysis must always hit the real backend live.
  if (
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/") ||
    url.pathname === "/sw.js"
  ) {
    return;
  }

  // App-shell files (HTML/CSS/JS/manifest/data, including ?v=... query params):
  // network-first with cache fallback so HTML, CSS, and JS stay in lockstep.
  if (isAppShellRequest(event.request, url)) {
    const cacheKey = url.pathname === "/" ? "/index.html" : url.pathname;
    const networkReq =
      event.request.mode === "navigate"
        ? event.request
        : new Request(event.request, { cache: "no-cache" });

    event.respondWith(
      fetch(networkReq)
        .then((response) => {
          if (response && response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(cacheKey, copy));
          }
          return response;
        })
        .catch(() =>
          caches
            .match(event.request, { ignoreSearch: true })
            .then((cached) => cached || caches.match(cacheKey, { ignoreSearch: true }))
        )
    );
    return;
  }

  // Other same-origin static assets: network-first with cache fallback.
  event.respondWith(
    fetch(event.request).catch(() =>
      caches.match(event.request, { ignoreSearch: true })
    )
  );
});

// SUTRA service worker: caches the app shell (HTML/CSS/JS) only.
//
// IMPORTANT: this does NOT enable offline biological analysis.
// The /api/v1/* endpoints are intentionally never cached here --
// analysis always requires a live request to the SUTRA backend.
// If the backend is unreachable, the app must show a clear message
// (see app.js) rather than silently failing or pretending to work.

const CACHE_NAME = "sutra-app-shell-v38";
const APP_SHELL_FILES = [
  "./index.html",
  "/styles.css",
  "/ui_gfx.js",
  "./app.js",
  "./manifest.json",
  "./icon.svg",
  "./icon-maskable.svg",
  "./codon_data.json",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL_FILES))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Never intercept API requests -- analysis must always hit the
  // real backend live. Caching or faking these would misrepresent
  // results and violate the "never fake results" rule.
  if (url.pathname.startsWith("/api/")) {
    return;
  }

  // App shell files: cache-first, so the UI loads instantly and
  // works even with no network connection.
  event.respondWith(
    caches.match(event.request).then((cached) => {
      return cached || fetch(event.request);
    })
  );
});

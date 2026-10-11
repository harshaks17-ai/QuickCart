/* QuickCart service worker: app shell offline, everything network-first.
   A stale shell is worse than a brief wait: a cached stylesheet keeps the old
   layout on screen after a deploy, which reads as "the fix did not work". */
const VERSION = "s2g-v2";
const SHELL = [
  "/", "/index.html", "/login.html", "/login-password.html", "/signup.html", "/staff.html", "/admin.html", "/barcodes.html",
  "/css/theme.css", "/css/app.css", "/css/dash.css",
  "/js/core.js", "/js/app.js", "/js/staff.js", "/js/admin.js",
  "/vendor/html5-qrcode.min.js",
  "/manifest.webmanifest", "/icons/favicon.svg", "/icons/icon-192.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(VERSION)
      .then((cache) => Promise.allSettled(SHELL.map((url) => cache.add(url))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;

  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(VERSION).then((c) => c.put(req, copy));
          return res;
        })
        .catch(() => caches.match(req).then((hit) => hit || caches.match("/index.html")))
    );
    return;
  }

event.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(VERSION).then((c) => c.put(req, copy));
        }
        return res;
      })
      .catch(() => caches.match(req).then((hit) => hit || caches.match("/index.html")))
  );
});

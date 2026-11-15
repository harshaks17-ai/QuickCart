/* QuickCart service worker: app shell offline, everything network-first.
   A stale shell is worse than a brief wait: a cached stylesheet keeps the old
   layout on screen after a deploy, which reads as "the fix did not work". */
const VERSION = "s2g-v10";
const SHELL = [
  "/", "/index.html", "/login.html", "/login-password.html", "/signup.html", "/staff.html", "/admin.html", "/barcodes.html",
  "/exit.html", "/cash.html",
  "/css/theme.css", "/css/app.css", "/css/dash.css",
  "/js/core.js", "/js/app.js", "/js/staff.js", "/js/admin.js", "/js/exit.js", "/js/cash.js",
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

/* The page asks a waiting worker to take over straight away, so a deploy is
   live on the next paint instead of the next cold start. */
self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "activate") self.skipWaiting();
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

  /* Static assets fall back to whatever was last cached for that exact URL.
     Falling back to the HTML shell would hand the browser a page of markup
     where it expects JavaScript or CSS, which is a blank screen with a
     console full of syntax errors. */
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(VERSION).then((c) => c.put(req, copy));
        }
        return res;
      })
      .catch(() => caches.match(req).then((hit) => hit || Response.error()))
  );
});

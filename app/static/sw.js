// Cachea la app para que abra rápido; los datos siempre se piden en vivo.
const CACHE = "crm-mm-v3";
const SHELL = ["/", "/static/styles.css", "/static/app.js", "/manifest.webmanifest", "/static/icons/logo-blanco.svg", "/static/fonts/plex-400.woff2", "/static/fonts/plex-600.woff2", "/static/fonts/plex-700.woff2"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/") || url.pathname === "/acceso") return;
  // red primero, caché si no hay conexión
  e.respondWith(
    fetch(e.request)
      .then((r) => {
        const copia = r.clone();
        if (r.ok) caches.open(CACHE).then((c) => c.put(e.request, copia));
        return r;
      })
      .catch(() => caches.match(e.request).then((r) => r || caches.match("/")))
  );
});

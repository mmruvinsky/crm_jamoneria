// Cachea solo el "cascarón" de la app (HTML sin datos, JS, CSS, fuentes e íconos) para que abra rápido.
// Nunca cachea /api/ (datos de clientes) ni /acceso. __VERSION__ lo reemplaza el servidor con un hash
// de los archivos estáticos: cada despliegue que cambia la PWA renueva la caché.
const CACHE = "crm-mm-__VERSION__";
const SHELL = [
  "/static/styles.css?v=__VERSION__",
  "/static/app.js?v=__VERSION__",
  "/manifest.webmanifest",
  "/static/icons/logo-blanco.svg",
  "/static/icons/icon-192.png",
  "/static/fonts/plex-400.woff2",
  "/static/fonts/plex-600.woff2",
  "/static/fonts/plex-700.woff2",
];
const NUNCA = ["/api/", "/acceso", "/healthz", "/sw.js"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (NUNCA.some((p) => url.pathname.startsWith(p))) return; // siempre a la red, sin caché

  if (req.mode === "navigate") {
    // la página es solo el cascarón (los datos llegan por /api/): red primero, la copia si no hay conexión
    e.respondWith(
      fetch(req)
        .then((r) => {
          if (r.ok && !r.redirected) {
            const copia = r.clone();
            caches.open(CACHE).then((c) => c.put("/", copia));
          }
          return r;
        })
        .catch(() => caches.match("/"))
    );
    return;
  }

  if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.webmanifest") {
    e.respondWith(
      caches.match(req).then((cacheado) =>
        cacheado ||
        fetch(req).then((r) => {
          if (r.ok) {
            const copia = r.clone();
            caches.open(CACHE).then((c) => c.put(req, copia));
          }
          return r;
        })
      )
    );
  }
});

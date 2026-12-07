/* Night City Meta service worker
   - Pages: network first (fresh data when online), falls back to the last saved copy
     when offline or when the network takes longer than 3 seconds.
   - Scripts/styles: network first so layout/CSS updates win when online; cache offline.
   - Images and other assets: serve from cache instantly, refresh in the background.
   publish.py stamps VERSION on every publish so devices drop the old cache. */
const VERSION = 'ncm-20261207-005931';
const SHELL = VERSION + '-shell';
const RUNTIME = VERSION + '-runtime';
const ROOT = new URL('./', self.registration.scope).href;
const PRECACHE = [ROOT, 'manifest.webmanifest', 'icons/icon-192.png', 'icons/icon-512.png'];
const SLOW_MS = 3000;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL)
      .then((cache) => Promise.allSettled(PRECACHE.map((u) => cache.add(u))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !k.startsWith(VERSION)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
      // Old pages may still run a prior pwa-install.js with no update pill.
      // Force open clients onto the new shell so layout/CSS updates land.
      .then(() => self.clients.matchAll({ type: 'window', includeUncontrolled: true }))
      .then((clients) => {
        clients.forEach((client) => {
          if (client.url && typeof client.navigate === 'function') {
            client.navigate(client.url);
          }
        });
      })
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (req.mode === 'navigate') {
    event.respondWith(handlePage(event));
    return;
  }
  if (url.origin !== location.origin) return;

  if (
    req.destination === 'style' ||
    req.destination === 'script' ||
    url.pathname.endsWith('.css') ||
    url.pathname.endsWith('.js')
  ) {
    event.respondWith(networkFirstAsset(event));
    return;
  }
  event.respondWith(staleWhileRevalidate(event));
});

function handlePage(event) {
  const network = fetch(event.request).then(async (res) => {
    if (res.ok) {
      const cache = await caches.open(SHELL);
      await cache.put(ROOT, res.clone());
    }
    return res;
  });
  event.waitUntil(network.catch(() => {}));

  return caches.open(SHELL).then((cache) => cache.match(ROOT)).then((cached) => {
    if (!cached) return network.catch(offlinePage);
    return Promise.race([
      network.catch(() => cached),
      new Promise((resolve) => setTimeout(() => resolve(cached), SLOW_MS)),
    ]);
  });
}

function networkFirstAsset(event) {
  return caches.open(RUNTIME).then((cache) =>
    fetch(event.request)
      .then((res) => {
        if (res && (res.ok || res.type === 'opaque')) cache.put(event.request, res.clone());
        return res;
      })
      .catch(() =>
        cache.match(event.request).then((cached) => {
          if (cached) return cached;
          return new Response('', { status: 503, statusText: 'Offline' });
        })
      )
  );
}

function staleWhileRevalidate(event) {
  return caches.open(RUNTIME).then((cache) =>
    cache.match(event.request).then((cached) => {
      const network = fetch(event.request).then((res) => {
        if (res && (res.ok || res.type === 'opaque')) cache.put(event.request, res.clone());
        return res;
      });
      event.waitUntil(network.catch(() => {}));
      return cached || network;
    })
  );
}

function offlinePage() {
  const html = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Offline</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#101216;color:#F2F4F7;' +
    'font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;padding:24px;text-align:center}h1{font-size:20px;margin:0 0 8px}' +
    'p{margin:0;color:#8B95A5;max-width:32ch}</style><div><h1>No signal</h1><p>Open Night City Meta once with a connection and the latest meta will be saved for offline use.</p></div>';
  return new Response(html, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

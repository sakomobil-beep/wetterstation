/* Service Worker der App „Odenwald-Wetter mit Max“ (29.11.2026).
   Immer frisch aus dem Netz; Zwischenspeicher nur ohne Verbindung (zuletzt gesehene Werte bleiben sichtbar). Videos nie speichern.
   Push folgt im nächsten Schritt. */
var CACHE = 'odenwetter-v6';
var SHELL = ['./', 'manifest.webmanifest', 'icon-192.png', '../max-kopf.png'];
self.addEventListener('install', function (e) { e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); })); });
self.addEventListener('activate', function (e) {
  e.waitUntil(caches.keys().then(function (k) { return Promise.all(k.filter(function (x) { return x.indexOf('odenwetter-') === 0 && x !== CACHE; }).map(function (x) { return caches.delete(x); })); }).then(function () { return self.clients.claim(); }));
});
self.addEventListener('fetch', function (e) {
  var r = e.request, u = new URL(r.url);
  if (r.method !== 'GET' || u.origin !== self.location.origin || /\.mp4$/.test(u.pathname)) return;
  e.respondWith(fetch(r).then(function (res) {
    if (res.ok) { var c = res.clone(); caches.open(CACHE).then(function (x) { x.put(r, c); }); }
    return res;
  }).catch(function () { return caches.match(r, { ignoreSearch: true }).then(function (h) { return h || (r.mode === 'navigate' ? caches.match('./') : Response.error()); }); }));
});

/* ===== Push (29.11.2026): leeres Signal vom Worker → neueste passende Meldung aus push.json anzeigen ===== */
function einst() { return caches.open('odenwetter-einst').then(function (c) { return c.match('/einst'); }).then(function (r) { return r ? r.json() : { themen: [], gezeigt: [] }; }).catch(function () { return { themen: [], gezeigt: [] }; }); }
function einstSpeichern(e) { return caches.open('odenwetter-einst').then(function (c) { return c.put('/einst', new Response(JSON.stringify(e))); }); }
self.addEventListener('message', function (e) { if (e.data && e.data.themen) e.waitUntil(einst().then(function (x) { x.themen = e.data.themen; return einstSpeichern(x); })); });
self.addEventListener('push', function (e) {
  e.waitUntil(Promise.all([fetch('push.json?v=' + Date.now(), { cache: 'no-store' }).then(function (r) { return r.json(); }), einst()]).then(function (a) {
    var L = (a[0].nachrichten || []).slice().sort(function (x, y) { return x.zeit < y.zeit ? 1 : -1; }), E = a[1];
    var n = L.find(function (m) { return E.gezeigt.indexOf(m.id) < 0 && (m.themen || []).some(function (t) { return E.themen.indexOf(t) >= 0; }); }) || L[0];
    if (!n) return self.registration.showNotification('Odenwald-Wetter mit Max', { body: 'Neues vom Wetter im Odenwald', icon: 'icon-192.png' });
    E.gezeigt.push(n.id); E.gezeigt = E.gezeigt.slice(-50);
    return einstSpeichern(E).then(function () {
      return self.registration.showNotification(n.titel, { body: n.text, icon: 'icon-192.png', badge: 'icon-192.png', tag: n.id, data: { url: n.url || './' }, requireInteraction: (n.themen || []).indexOf('unwetter') >= 0 });
    });
  }).catch(function () { return self.registration.showNotification('Odenwald-Wetter mit Max', { body: 'Neues vom Wetter im Odenwald', icon: 'icon-192.png' }); }));
});
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  var ziel = new URL((e.notification.data && e.notification.data.url) || './', self.registration.scope).href;
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (w) {
    for (var i = 0; i < w.length; i++) { if (w[i].url.indexOf(self.registration.scope) === 0) { w[i].navigate(ziel); return w[i].focus(); } }
    return clients.openWindow(ziel);
  }));
});

const cacheName = "nifty-shell-v1";
const shell = ["/", "/styles.css", "/app.js", "/chart.js", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png"];
self.addEventListener("install", event => event.waitUntil(caches.open(cacheName).then(cache => cache.addAll(shell))));
self.addEventListener("activate", event => event.waitUntil((async () => {
  for (const key of await caches.keys()) if (key.startsWith("nifty-shell-") && key !== cacheName) await caches.delete(key);
  await self.clients.claim();
})()));
self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !shell.includes(url.pathname)) return;
  event.respondWith(fetch(event.request).catch(async () => (await caches.match(url.pathname)) || Response.error()));
});
self.addEventListener("push", event => {
  const payload = event.data?.json();
  if (!payload) return;
  event.waitUntil(self.registration.showNotification(payload.title, {
    body: payload.body, icon: "/icon-192.png", tag: payload.id, data: {url: payload.url},
  }));
});
self.addEventListener("notificationclick", event => {
  event.notification.close();
  const target = new URL(event.notification.data.url || "/", self.location.origin);
  if (target.origin !== self.location.origin) return;
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    const current = windows.find(client => new URL(client.url).origin === target.origin);
    if (current) {
      await current.navigate(target.href);
      return current.focus();
    }
    return self.clients.openWindow(target.href);
  })());
});

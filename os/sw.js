// Proxa service worker: caches the app shell for offline opens, shows the status notification, and handles its Start button.
// The notification keeps the same tag, so every push replaces it quietly and it stays until you swipe it away.
const SHELL_CACHE = "jh-shell-v5"; // bumped with the Proxa logo (cut A) so installed copies fetch it
const SHELL_URLS = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png", "/icon-512.png"];
const OPTIONS = { tag: "jh-status", renotify: false, requireInteraction: true, silent: true, icon: "/icon-192.png", badge: "/icon-192.png" };

self.addEventListener("install", e => {
  e.waitUntil(caches.open(SHELL_CACHE).then(c => c.addAll(SHELL_URLS)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", e => {
  if (e.request.method !== "GET") return;
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin || !SHELL_URLS.includes(url.pathname)) return;
  e.respondWith((async () => {
    try {
      const res = await fetch(e.request);
      if (res.ok) {
        const cache = await caches.open(SHELL_CACHE);
        cache.put(e.request, res.clone()).catch(() => {});
      }
      return res;
    } catch (err) {
      const cached = await caches.match(e.request);
      if (cached) return cached;
      throw err;
    }
  })());
});

self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) {}
  e.waitUntil(self.registration.showNotification(d.title || "Proxa", { ...OPTIONS, body: d.body || "", actions: d.actions || [] }));
});

self.addEventListener("notificationclick", e => {
  const n = e.notification;
  const keep = (title, body, actions) => self.registration.showNotification(title, { ...OPTIONS, body, actions });
  if (e.action === "start") {
    e.waitUntil((async () => {
      let msg;
      try {
        const res = await fetch("/api/agent-start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        const data = await res.json().catch(() => ({}));
        msg = res.ok ? "Started in Aside. Waiting for the first step." : (data.error || "Could not start");
      } catch (err) { msg = "Could not reach Proxa"; }
      await keep("Proxa: starting", msg, []);
    })());
    return;
  }
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (wins.length) await wins[0].focus(); else await self.clients.openWindow("/");
    await keep(n.title, n.body, (n.actions || []).map(a => ({ action: a.action, title: a.title })));
  })());
});

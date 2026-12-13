// Proxa service worker: caches the app shell for offline opens, shows the notifications, and handles their buttons.
// Two kinds of push come from the server (os/server.py push_tick):
// - status: the agent's state. One quiet notification (tag jh-status) that every push replaces; it stays until you swipe it away.
// - alert: one notification per Needs you category (tag px-<category>), like a chat app. It sounds and vibrates, shows the
//   whole count ("5 assessments to do") and what is new. The server sends it only when a new item arrives, so a swiped
//   alert stays gone until then. The app icon badge shows how many things wait for you.
const SHELL_CACHE = "jh-shell-v5"; // bumped with the Proxa logo (cut A) so installed copies fetch it
const SHELL_URLS = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png", "/icon-512.png"];
const OPTIONS = { tag: "jh-status", renotify: false, requireInteraction: true, silent: true, icon: "/icon-192.png", badge: "/badge-96.png" };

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

const setBadge = n => {
  try {
    if (!self.navigator.setAppBadge) return Promise.resolve();
    return (n > 0 ? self.navigator.setAppBadge(n) : self.navigator.clearAppBadge()).catch(() => {});
  } catch (err) { return Promise.resolve(); }
};

self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) {}
  const badge = typeof d.total === "number" ? setBadge(d.total) : Promise.resolve();
  if (d.kind === "alert") {
    e.waitUntil(Promise.all([badge, self.registration.showNotification(d.title || "Proxa", {
      tag: d.tag, renotify: true, silent: false, requireInteraction: false, vibrate: [90, 50, 90],
      icon: "/icon-192.png", badge: "/badge-96.png", body: d.body || "", timestamp: Date.now(),
      data: { url: d.url || "/", cat: d.cat || "" }, actions: [{ action: "go", title: d.cta || "Open" }],
    })]));
    return;
  }
  e.waitUntil(Promise.all([badge, self.registration.showNotification(d.title || "Proxa", { ...OPTIONS, body: d.body || "", actions: d.actions || [] })]));
});

// Opens Proxa on the page the alert is about: an open window is told to go there, else a new one opens at its address.
async function openAt(url, cat) {
  const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  if (wins.length) {
    const w = wins[0];
    w.postMessage({ go: "needs", tab: cat });
    return w.focus().catch(() => {});
  }
  return self.clients.openWindow(url);
}

self.addEventListener("notificationclick", e => {
  const n = e.notification;
  if ((n.tag || "").startsWith("px-")) {
    n.close();
    e.waitUntil(openAt((n.data && n.data.url) || "/", (n.data && n.data.cat) || ""));
    return;
  }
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

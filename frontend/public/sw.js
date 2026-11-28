/* RoktoLoop service worker: Web Push only (no offline caching of private data). */
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { title: "RoktoLoop", body: event.data && event.data.text() }; }
  const title = data.title || "RoktoLoop";
  event.waitUntil(self.registration.showNotification(title, {
    body: data.body || "", icon: "/icon-512.png", badge: "/favicon.svg", data: { url: data.url || "/dashboard" },
    tag: data.url || "roktoloop", renotify: true,
  }));
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = event.notification.data && event.notification.data.url || "/dashboard";
  event.waitUntil(self.clients.matchAll({ type: "window" }).then((list) => {
    for (const c of list) { if ("focus" in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});

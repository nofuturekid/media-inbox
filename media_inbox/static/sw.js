"use strict";
const CACHE_NAME = "media-inbox-shell-v2";
const SHELL = [
  "/app.css",
  "/app.js",
  "/favicon.png",
  "/manifest.webmanifest",
  "/icon-192.png",
  "/icon-512.png",
];

function clearCaches() {
  return caches.keys()
    .then((keys) => Promise.all(keys.map((key) => caches.delete(key))));
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)),
      ))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== location.origin) return;
  if (request.method === "POST" && url.pathname === "/auth/logout") {
    event.waitUntil(clearCaches());
    return;
  }
  if (request.method !== "GET") return;
  if (url.pathname === "/auth/login") {
    event.waitUntil(clearCaches());
    return;
  }
  if (url.pathname === "/" || url.pathname.startsWith("/auth/") ||
      url.pathname.startsWith("/api/") || url.pathname === "/share") return;
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response.ok && !response.redirected &&
            new URL(response.url).origin === location.origin &&
            SHELL.includes(url.pathname)) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      })
      .catch(() => caches.match(request)),
  );
});

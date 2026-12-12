"use strict";

const OFFLINE_CACHE = "lex-harness-offline-v1";
const OFFLINE_PAGE = "/offline.html";
const OFFLINE_STYLE = "/styles.css";

self.addEventListener("install", event => {
  event.waitUntil(caches.open(OFFLINE_CACHE).then(cache => cache.addAll([OFFLINE_PAGE, OFFLINE_STYLE])));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key =>
    key.startsWith("lex-harness-offline-") && key !== OFFLINE_CACHE).map(key => caches.delete(key)))));
});

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET" || new URL(request.url).origin !== location.origin) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE_PAGE)));
  } else if (new URL(request.url).pathname === OFFLINE_STYLE) {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE_STYLE)));
  }
});

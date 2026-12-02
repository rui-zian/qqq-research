'use strict';
const shellName = 'qqq-research-shell-v1';
const shell = [
  './', './index.html', './research.html', './simulator.html', './leverage.html',
  './report-2026-11-29.html', './qqq-report-2026-11-29.pdf', './reports.js',
  './research-data.js', './market-tools.js', './research.js', './research.css',
  './manifest.webmanifest', './app-icon.png', './app-icon-512.png'
].map(path => new URL(path, self.registration.scope).href);

self.addEventListener('install', event => {
  event.waitUntil(caches.open(shellName).then(cache => cache.addAll(shell)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith('qqq-research-shell-') && key !== shellName).map(key => caches.delete(key))
  )).then(() => self.clients.claim()));
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  url.search = '';
  if (event.request.method !== 'GET' || !shell.includes(url.href) || event.request.headers.has('Range')) return;
  event.respondWith((async () => {
    const cache = await caches.open(shellName);
    try {
      const response = await fetch(event.request);
      if (response.ok) {
        await cache.put(url.href,response.clone());
        return response;
      }
      return await cache.match(url.href) || response;
    } catch {
      return await cache.match(url.href) || new Response('当前页面还没有离线缓存。', {
        status: 503, headers: {'Content-Type': 'text/plain; charset=utf-8'}
      });
    }
  })());
});

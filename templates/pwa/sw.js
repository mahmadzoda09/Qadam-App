/* Service worker for Qadam (rendered by habitgame.pwa).
 *
 * - static files and CDN assets: served from cache, refreshed in the background
 * - pages: network first; the last copy of each page is kept for offline use
 * - when there is no network and no copy: the offline page
 * POST requests (ticks) are never touched: today.js queues them itself.
 */
'use strict';

const VERSION = '{{ version|escapejs }}';
const STATIC_CACHE = 'static-v' + VERSION;
const PAGE_CACHE = 'pages';
const OFFLINE_URL = '{{ offline_url|escapejs }}';
const PRECACHE = [{% for url in precache %}'{{ url|escapejs }}', {% endfor %}OFFLINE_URL];
const CDN_HOSTS = ['fonts.googleapis.com', 'fonts.gstatic.com', 'cdnjs.cloudflare.com'];
const NO_CACHE_PREFIXES = ['/admin/', '/accounts/', '/sw.js'];

// cache.put instead of cache.addAll: addAll rejects ("Entry already exists")
// when two installs overlap, e.g. after a quick reload.
self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(STATIC_CACHE)
      .then(function (cache) {
        return Promise.all(PRECACHE.map(function (url) {
          return fetch(new Request(url, { cache: 'reload', credentials: 'same-origin' })).then(function (response) {
            if (!response.ok) throw new Error('Precache failed: ' + url);
            return cache.put(url, response);
          });
        }));
      })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (keys) {
        return Promise.all(keys.map(function (key) {
          if (key !== STATIC_CACHE && key !== PAGE_CACHE) return caches.delete(key);
          return null;
        }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

// Logout / login pages ask us to forget cached pages of the previous user.
self.addEventListener('message', function (event) {
  if (event.data === 'clear-pages') event.waitUntil(caches.delete(PAGE_CACHE));
});

function staleWhileRevalidate(request) {
  return caches.open(STATIC_CACHE).then(function (cache) {
    return cache.match(request).then(function (cached) {
      const network = fetch(request).then(function (response) {
        if (response.ok || response.type === 'opaque') cache.put(request, response.clone());
        return response;
      }).catch(function () { return cached; });
      return cached || network;
    });
  });
}

function networkFirstPage(request) {
  return fetch(request).then(function (response) {
    const type = response.headers.get('Content-Type') || '';
    if (response.ok && !response.redirected && type.indexOf('text/html') === 0) {
      const copy = response.clone();
      caches.open(PAGE_CACHE).then(function (cache) { cache.put(request, copy); });
    }
    return response;
  }).catch(function () {
    return caches.match(request, { cacheName: PAGE_CACHE }).then(function (cached) {
      return cached || caches.match(OFFLINE_URL);
    });
  });
}

self.addEventListener('fetch', function (event) {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);

  if (url.origin !== self.location.origin) {
    if (CDN_HOSTS.indexOf(url.hostname) !== -1) event.respondWith(staleWhileRevalidate(request));
    return;
  }
  if (NO_CACHE_PREFIXES.some(function (prefix) { return url.pathname.indexOf(prefix) === 0; })) {
    if (request.mode === 'navigate') {
      event.respondWith(fetch(request).catch(function () { return caches.match(OFFLINE_URL); }));
    }
    return;
  }
  if (url.pathname.indexOf('{{ static_prefix|escapejs }}') === 0) {
    event.respondWith(staleWhileRevalidate(request));
    return;
  }
  if (request.mode === 'navigate') {
    event.respondWith(networkFirstPage(request));
  }
});

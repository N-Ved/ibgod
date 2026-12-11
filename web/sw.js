// IB God service worker: makes the app installable and shows a friendly page when offline.
// It caches nothing: every page, file and answer still comes from the server, so one student's
// data is never left behind on a shared device, and the login in front of the app keeps working.
const OFFLINE = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>IB God - offline</title></head>
<body><h1>You're offline</h1><p>IB God needs an internet connection. Reconnect, then reload.</p></body></html>`;

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate') return;   // everything else goes straight to the network
  e.respondWith(fetch(e.request).catch(() => new Response(OFFLINE, {
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': "default-src 'none'" },
  })));
});

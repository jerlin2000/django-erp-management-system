// Use the live demo for every request. Do not cache pages, exports, or uploads.
self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.mode !== "navigate" || request.method !== "GET" ||
      new URL(request.url).origin !== self.location.origin) return;
  event.respondWith(fetch(request).catch(() => new Response(
    '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Connection needed | BIZORVIA Demo</title><style>' +
    'body{font:1rem system-ui;color:#102a22;background:#f4f8f5;margin:12vh auto;max-width:30rem;padding:1.25rem}' +
    'a{display:inline-block;padding:.7rem 1rem;background:#102a22;color:white;border-radius:.5rem}</style></head>' +
    '<body><main><p>BIZORVIA ERP DEMO</p><h1>You’re offline</h1>' +
    '<p>Reconnect to the internet to open the demo.</p><a href="/">Open demo again</a></main></body></html>',
    {status: 503, headers: {"content-type": "text/html; charset=utf-8", "cache-control": "no-store"}}
  )));
});

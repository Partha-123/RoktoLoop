// Cloudflare Pages Function: serves /api/* from the website's own domain by
// forwarding to the RoktoLoop API (Render). Same origin means the session
// cookie (httpOnly, SameSite=Lax, Secure) works without cross-site cookies.
//
// Pages project settings -> Environment variables (production, encrypted):
//   API_ORIGIN    e.g. https://roktoloop-api.onrender.com   (no trailing slash)
//   PROXY_SECRET  the same value as the API's PROXY_SECRET
//
// Prepared for deployment; NOT deployed.

const HOP_BY_HOP = ["connection", "keep-alive", "transfer-encoding", "upgrade", "host"];

export async function onRequest({ request, env }) {
  if (!env.API_ORIGIN || !env.PROXY_SECRET) {
    return new Response(JSON.stringify({ detail: { code: "API_NOT_CONFIGURED" } }),
      { status: 503, headers: { "content-type": "application/json" } });
  }
  const url = new URL(request.url);
  const target = env.API_ORIGIN + url.pathname + url.search;

  const headers = new Headers(request.headers);
  for (const h of HOP_BY_HOP) headers.delete(h);
  // Never pass through a client-supplied value for our trusted headers.
  headers.delete("x-rl-client-ip");
  headers.delete("x-rl-proxy-secret");
  headers.set("x-rl-client-ip", request.headers.get("cf-connecting-ip") || "");
  headers.set("x-rl-proxy-secret", env.PROXY_SECRET);

  const init = { method: request.method, headers, redirect: "manual" };
  if (!["GET", "HEAD"].includes(request.method)) init.body = request.body;

  try {
    const resp = await fetch(target, init);
    return new Response(resp.body, { status: resp.status, headers: resp.headers });
  } catch {
    // Free API host may be waking up from sleep.
    return new Response(JSON.stringify({ detail: { code: "API_UNAVAILABLE" } }),
      { status: 502, headers: { "content-type": "application/json", "retry-after": "30" } });
  }
}

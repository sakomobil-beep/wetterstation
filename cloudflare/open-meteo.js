// Cloudflare-Worker „open-meteo“ (24.12.2026, Kingman) – Wetterstation Bad König
// Reicht die Vorhersage-Abfragen der GitHub-Abläufe an Open-Meteo durch. Grund: GitHub-Rechner teilen sich ihre
// Internetadressen mit vielen anderen, deren Abrufe zählen mit (Fehler 429, vor allem abends). Open-Meteo empfiehlt
// dafür Cloudflare Workers, weil dort je Cloudflare-Nutzer gezählt wird (open-meteo.com/en/terms).
// Nur GET auf /v1/forecast und nur mit dem Kennwort (geheimer Wert OM_KEY, gleich wie das GitHub-Secret OM_KEY).
// Speichert nichts. Antwortet er nicht, fragen die Abläufe Open-Meteo direkt, danach springt der DWD ein (om_weg.py).
export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    const text = (t, s) => new Response(t, { status: s, headers: { 'content-type': 'text/plain; charset=utf-8' } });
    if (u.pathname === '/') return text('Open-Meteo-Weg Bad König – läuft. Kennwort ' + (env.OM_KEY ? 'hinterlegt.' : 'fehlt noch.'), 200);
    if (req.method !== 'GET' || u.pathname !== '/v1/forecast') return text('nicht erlaubt', 404);
    if (!env.OM_KEY || req.headers.get('x-om-key') !== env.OM_KEY) return text('kein Zugang', 403);
    const r = await fetch('https://api.open-meteo.com/v1/forecast' + u.search, { headers: { 'User-Agent': 'wetter-badkoenig.de' } });
    return new Response(r.body, { status: r.status, headers: { 'content-type': r.headers.get('content-type') || 'application/json' } });
  }
};

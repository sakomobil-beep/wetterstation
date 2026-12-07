// 29.11.2026: + App-Push (Routen /push/…, Code siehe unten bzw. cloudflare/push.js)
// Live-Werte IBADKN33 (Cloudflare-Worker „wetter-badkoenig“) – 18.11.2026: Empfänger + Zwischenspeicher
// Die Station sendet über „Anderer Server“ (WUnderground API) direkt hierher; Website/Max lesen hier. WU nur noch als Reserve.
// Secrets: WU_KEY (WU-Schnittstelle), STATION_KEY (Station-Key aus der WSLink-App). Bindung: KV = station-live.
const URL_WU = "https://api.weather.com/v2/pws/observations/current?stationId=IBADKN33&format=json&units=m&numericPrecision=decimal&apiKey=";
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, OPTIONS", "Content-Type": "application/json; charset=utf-8" };
const SPEICHER_S = 120, FEHLER_S = 300, FRISCH_S = 900, KV_ALLE_MS = 290000;
const r1 = v => (v === null || v === undefined || isNaN(v)) ? null : Math.round(v * 10) / 10;
const zahl = (q, k) => { const v = q.get(k); if (v === null || v === "" || v === "-9999") return null; const n = parseFloat(v); return isNaN(n) ? null : n; };
const grad = f => f === null ? null : r1((f - 32) * 5 / 9);
const kmh = m => m === null ? null : r1(m * 1.609344);
const mm = i => i === null ? null : r1(i * 25.4);
const hpa = i => i === null ? null : r1(i * 33.8639);
function umrechnen(q) { const d = q.get("dateutc"); let ep = Math.floor(Date.now() / 1000); if (d && d !== "now") { const t = Date.parse(d.replace(" ", "T") + "Z"); if (!isNaN(t)) ep = Math.floor(t / 1000); } const t = grad(zahl(q, "tempf")); const lok = new Date(ep * 1000).toLocaleString("sv-SE", { timeZone: "Europe/Berlin" }); return { observations: [{ stationID: "IBADKN33", quelle: "station", obsTimeUtc: new Date(ep * 1000).toISOString().slice(0, 19) + "Z", obsTimeLocal: lok, epoch: ep, humidity: zahl(q, "humidity"), winddir: zahl(q, "winddir"), uv: zahl(q, "UV") ?? zahl(q, "uv"), solarRadiation: zahl(q, "solarradiation"), qcStatus: 1, metric: { temp: t, dewpt: grad(zahl(q, "dewptf")), windChill: grad(zahl(q, "windchillf")) ?? t, heatIndex: grad(zahl(q, "heatindexf")) ?? t, windSpeed: kmh(zahl(q, "windspeedmph")), windGust: kmh(zahl(q, "windgustmph")), pressure: hpa(zahl(q, "baromin")), precipRate: mm(zahl(q, "rainin")), precipTotal: mm(zahl(q, "dailyrainin")) } }] }; }
export default { async fetch(request, env, ctx) { if (request.method === "OPTIONS") return new Response(null, { headers: CORS }); const u = new URL(request.url), q = u.searchParams, cache = caches.default; if (u.pathname.startsWith("/push/")) return pushRoute(request, env, u); const kSt = new Request("https://cache.local/station"), kRoh = new Request("https://cache.local/roh"); if (q.has("ID") && (q.has("PASSWORD") || q.has("tempf"))) { if (!env.STATION_KEY || q.get("PASSWORD") !== env.STATION_KEY) return new Response("unauthorized\n", { status: 401 }); const body = JSON.stringify(umrechnen(q)); ctx.waitUntil(cache.put(kSt, new Response(body, { headers: { "Cache-Control": "public, max-age=" + FRISCH_S } }))); const roh = new URLSearchParams(q); roh.delete("PASSWORD"); roh.delete("indoortempf"); roh.delete("indoorhumidity"); if (env.KV && q.has("indoortempf")) ctx.waitUntil((async () => { const it = Math.round((parseFloat(q.get("indoortempf")) - 32) / 1.8 * 10) / 10, ih = parseInt(q.get("indoorhumidity"), 10), jt = Date.now(); const a = JSON.parse((await env.KV.get("innen")) || "[]"); if (!a.length || jt - a[a.length - 1][0] >= 595000) { a.push([jt, it, ih]); while (a.length && jt - a[0][0] > 86400000) a.shift(); await env.KV.put("innen", JSON.stringify(a)); } })()); ctx.waitUntil(cache.put(kRoh, new Response(JSON.stringify({ zeit: new Date().toISOString(), pfad: u.pathname, werte: Object.fromEntries(roh) }), { headers: { "Cache-Control": "public, max-age=86400" } }))); if (env.KV) ctx.waitUntil((async () => { const m = await env.KV.getWithMetadata("live", { cacheTtl: 60 }); if (!m.metadata || Date.now() - m.metadata.t > KV_ALLE_MS) await env.KV.put("live", body, { metadata: { t: Date.now() } }); })()); return new Response("success\n", { headers: { "Content-Type": "text/plain" } }); } if (u.pathname === "/innen") { if (!env.INNEN_KEY || q.get("key") !== env.INNEN_KEY) return new Response("[]", { status: 401, headers: CORS }); return new Response((env.KV && (await env.KV.get("innen"))) || "[]", { headers: { ...CORS, "Cache-Control": "no-store" } }); } if (u.pathname === "/netatmo") { const kN = new Request("https://cache.local/netatmo"); const nd = JSON.parse((await env.KV.get("netatmo_daten")) || "null"); if (nd && Date.now() - nd.t < 900000) return new Response(nd.txt, { headers: CORS }); let T = JSON.parse((await env.KV.get("netatmo")) || "null"); if (!T || Date.now() > T.exp) { const rt = (T && T.r) || (await env.KV.get("netatmo_refresh")) || ""; const tr = await (await fetch("https://api.netatmo.com/oauth2/token", { method: "POST", body: new URLSearchParams({ grant_type: "refresh_token", refresh_token: rt, client_id: env.NETATMO_ID || "", client_secret: env.NETATMO_SECRET || "" }) })).json(); if (!tr.access_token) return new Response(JSON.stringify({ fehler: tr.error || "token" }), { status: 502, headers: CORS }); T = { a: tr.access_token, r: tr.refresh_token || rt, exp: Date.now() + ((tr.expires_in || 10800) - 300) * 1000 }; await env.KV.put("netatmo", JSON.stringify(T)); } const TB = [[49.67, 8.98, 49.47, 8.79], [49.67, 9.17, 49.47, 8.98], [49.87, 8.98, 49.67, 8.79], [49.87, 9.17, 49.67, 8.98]]; const seen = {}, all = []; let pst = 200; for (const b of TB) { const rr = await fetch("https://api.netatmo.com/api/getpublicdata?lat_ne=" + b[0] + "&lon_ne=" + b[1] + "&lat_sw=" + b[2] + "&lon_sw=" + b[3] + "&filter=false", { headers: { Authorization: "Bearer " + T.a } }); if (!rr.ok) { pst = rr.status; continue; } const jj = await rr.json(); (jj.body || []).forEach(s => { if (!seen[s._id]) { seen[s._id] = 1; all.push(s); } }); } const pr = { ok: all.length > 0 && pst === 200, status: all.length ? 200 : pst }; const ntx = JSON.stringify({ status: "ok", kacheln: 4, body: all }); if (pr.ok) ctx.waitUntil(env.KV.put("netatmo_daten", JSON.stringify({ t: Date.now(), txt: ntx }))); else if (nd) return new Response(nd.txt, { headers: CORS }); return new Response(ntx, { status: pr.status, headers: CORS }); } if (u.pathname === "/roh") { const r = await cache.match(kRoh); return new Response(r ? await r.text() : "{}", { headers: CORS }); } let txt = null; const st = await cache.match(kSt); if (st) txt = await st.text(); else if (env.KV) txt = await env.KV.get("live"); if (txt) { try { const o = JSON.parse(txt).observations[0]; if (Date.now() / 1000 - o.epoch < FRISCH_S) return new Response(txt, { headers: { ...CORS, "X-Quelle": "station", "Cache-Control": "public, max-age=30" } }); } catch (e) {} } const kWu = new Request("https://cache.local/live"); const hit = await cache.match(kWu); if (hit) return new Response(hit.body, { status: hit.status, headers: { ...CORS, "X-Quelle": "wu-speicher", "Cache-Control": "public, max-age=60" } }); const r = await fetch(URL_WU + env.WU_KEY, { cf: { cacheTtl: 0 } }); if (!r.ok) { const fehler = new Response(JSON.stringify({ error: "wu", status: r.status }), { status: 502, headers: { ...CORS, "Cache-Control": "public, max-age=" + FEHLER_S } }); ctx.waitUntil(cache.put(kWu, fehler.clone())); return fehler; } const body = await r.text(); const resp = new Response(body, { headers: { ...CORS, "X-Quelle": "wu", "Cache-Control": "public, max-age=" + SPEICHER_S } }); ctx.waitUntil(cache.put(kWu, resp.clone())); return resp; } };
// ===== App-Push „Odenwald-Wetter mit Max“ (29.11.2026) – Teil des Workers „wetter-badkoenig“ =====
// Routen: GET /push/schluessel · POST /push/abo · POST /push/abmelden · GET /push/anzahl · GET /push/pruefen
// Leere Push-Signale (Web Push mit VAPID, ohne Inhalt) – die App holt sich den Text selbst aus app/push.json.
// Der VAPID-Schlüssel wird beim ersten Aufruf hier erzeugt und im KV „vapid“ gespeichert (niemand muss Schlüssel abtippen).
// Abos im KV unter „abo:<Prüfsumme>“, Themen als Metadaten. Erledigte Meldungen in „push_erledigt“, laufender Versand in „push_lauf“.
const PH = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type", "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" };
const pj = (o, s) => new Response(JSON.stringify(o), { status: s || 200, headers: PH });
const b64u = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const b64uText = t => b64u(new TextEncoder().encode(t));
async function pushSchluessel(env) {
  let k = JSON.parse((await env.KV.get("vapid")) || "null");
  if (!k) {
    const p = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
    k = { pub: b64u(await crypto.subtle.exportKey("raw", p.publicKey)), jwk: await crypto.subtle.exportKey("jwk", p.privateKey) };
    await env.KV.put("vapid", JSON.stringify(k));
  }
  return k;
}
async function pushSignal(env, k, endpoint, dringend) {
  const key = await crypto.subtle.importKey("jwk", k.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const kopf = b64uText(JSON.stringify({ typ: "JWT", alg: "ES256" }));
  const inhalt = b64uText(JSON.stringify({ aud: new URL(endpoint).origin, exp: Math.floor(Date.now() / 1000) + 12 * 3600, sub: "https://wetter-badkoenig.de" }));
  const sig = b64u(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, new TextEncoder().encode(kopf + "." + inhalt)));
  return fetch(endpoint, { method: "POST", headers: { TTL: "21600", Urgency: dringend ? "high" : "normal", Authorization: "vapid t=" + kopf + "." + inhalt + "." + sig + ", k=" + k.pub }, body: "" });
}
async function pushId(text) { return b64u(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))).slice(0, 32); }
async function pushRoute(request, env, u) {
  if (request.method === "OPTIONS") return new Response(null, { headers: PH });
  if (!env.KV) return pj({ fehler: "kein KV" }, 500);
  const p = u.pathname;
  if (p === "/push/schluessel") return pj({ key: (await pushSchluessel(env)).pub });
  if (p === "/push/abo" && request.method === "POST") {
    const d = JSON.parse(await request.text());
    if (!d.sub || !d.sub.endpoint || !/^https:\/\//.test(d.sub.endpoint)) return pj({ fehler: "abo" }, 400);
    const themen = (d.themen || []).filter(t => ["unwetter", "warn", "video", "morgen"].includes(t));
    const id = "abo:" + await pushId(d.sub.endpoint);
    if (!themen.length) { await env.KV.delete(id); return pj({ ok: true, abgemeldet: true }); }
    await env.KV.put(id, JSON.stringify({ e: d.sub.endpoint, t: Date.now() }), { metadata: { th: themen, e: d.sub.endpoint } });
    return pj({ ok: true });
  }
  if (p === "/push/abmelden" && request.method === "POST") { const d = JSON.parse(await request.text()); if (d.endpoint) await env.KV.delete("abo:" + await pushId(d.endpoint)); return pj({ ok: true }); }
  if (p === "/push/anzahl") {
    const z = { gesamt: 0, unwetter: 0, warn: 0, video: 0, morgen: 0 }; let c;
    do { const l = await env.KV.list({ prefix: "abo:", cursor: c }); l.keys.forEach(x => { z.gesamt++; ((x.metadata || {}).th || []).forEach(t => { if (t in z) z[t]++; }); }); c = l.list_complete ? null : l.cursor; } while (c);
    return pj(z);
  }
  if (p === "/push/pruefen") {
    // Neue Meldungen aus app/push.json an alle passenden Abos – höchstens 40 Signale pro Aufruf (Grenze bei Cloudflare), der Rest beim nächsten Aufruf.
    const r = await fetch("https://wetter-badkoenig.de/app/push.json?v=" + Date.now(), { cf: { cacheTtl: 0 } });
    if (!r.ok) return pj({ fehler: "push.json " + r.status }, 502);
    const liste = (await r.json()).nachrichten || [];
    const erledigt = JSON.parse((await env.KV.get("push_erledigt")) || "[]");
    const frisch = liste.filter(n => !erledigt.includes(n.id) && Date.now() - Date.parse(n.zeit) < 6 * 3600 * 1000);
    if (!frisch.length) return pj({ fertig: true, gesendet: 0 });
    const n = frisch[0];
    let lauf = JSON.parse((await env.KV.get("push_lauf")) || "null");
    if (!lauf || lauf.id !== n.id) lauf = { id: n.id, cursor: null, gesendet: 0 };
    const k = await pushSchluessel(env);
    const l = await env.KV.list({ prefix: "abo:", cursor: lauf.cursor || undefined, limit: 40 });
    let ges = 0, weg = 0;
    await Promise.all(l.keys.filter(x => ((x.metadata || {}).th || []).some(t => (n.themen || []).includes(t))).map(async x => {
      try { const a = await pushSignal(env, k, x.metadata.e, (n.themen || []).includes("unwetter")); if (a.status === 404 || a.status === 410) { await env.KV.delete(x.name); weg++; } else if (a.ok) ges++; } catch (e) {}
    }));
    lauf.gesendet += ges;
    if (l.list_complete) { erledigt.push(n.id); while (erledigt.length > 200) erledigt.shift(); await env.KV.put("push_erledigt", JSON.stringify(erledigt)); await env.KV.delete("push_lauf"); }
    else { lauf.cursor = l.cursor; await env.KV.put("push_lauf", JSON.stringify(lauf)); }
    return pj({ fertig: l.list_complete && frisch.length === 1, meldung: n.id, gesendet: ges, entfernt: weg, gesamt_diese_meldung: lauf.gesendet });
  }
  return pj({ fehler: "unbekannt" }, 404);
}

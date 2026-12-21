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

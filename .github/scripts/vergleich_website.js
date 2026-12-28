/* Schritt 2 (08.12.2026, Kingman: „Ja mach das“): Genauigkeits-Vergleich Website-Rechnung vs. Server-Rechnung (Max).
   Öffnet wetter-badkoenig.de in Chrome (ohne Fenster), wartet, bis die Präzisions-Vorhersage (Bad König) und die
   Kreis-Vorhersage (Orte) im Browser berechnet sind, und merkt sich die Werte für MORGEN -> data/vergleich-website.json.
   Gleicher Zeitpunkt wie Max' Abendvideo (ca. 19:40 Uhr), damit beide mit gleich alten Modelldaten rechnen. */
const fs = require('fs'), path = require('path');
const puppeteer = require('puppeteer-core');
const DATEI = path.join(__dirname, '..', '..', 'data', 'vergleich-website.json');
(async () => {
  const b = await puppeteer.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
  const p = await b.newPage();
  await p.goto('https://wetter-badkoenig.de/?vergleich=' + Date.now(), { waitUntil: 'networkidle2', timeout: 90000 });
  await p.waitForFunction(() => typeof FC !== 'undefined' && FC.loaded && FC.days && FC.days.length > 2, { timeout: 90000 });
  await p.evaluate(() => { try { loadRegion(); } catch (e) {} });
  await p.waitForFunction(() => { try { return RG_TOWNS.filter(t => rgDay(t, addDays(todayStr(), 1))).length >= 6; } catch (e) { return false; } }, { timeout: 90000 });
  const w = await p.evaluate(() => {
    const ds = addDays(todayStr(), 1), d = FC.days.find(x => x.date === ds);
    const r = v => v === null || v === undefined || isNaN(v) ? null : Math.round(v * 10) / 10;
    const T = RG_TOWNS.map(t => ({ el: t.el, d: rgDay(t, ds) })).filter(x => x.d);
    const tal = T.filter(x => x.el < 300), hoch = T.filter(x => x.el >= 300);
    const mit = (L, k) => { const v = L.map(x => x.d[k]).filter(v => v !== null && v !== undefined && !isNaN(v)); return v.length ? r(v.reduce((a, b) => a + b, 0) / v.length) : null; };
    const mx = (L, k) => { const v = L.map(x => x.d[k]).filter(v => v !== null && v !== undefined && !isNaN(v)); return v.length ? r(Math.max.apply(null, v)) : null; };
    return { datum: ds, am: new Date().toISOString(),
      bk: d ? { tmax: r(d.tmax), tmin: r(d.tmin), regen: r(d.rain), rp: r(d.prob), boe: r(d.gust) } : null,
      kreis: { tal_max: mit(tal, 'tmax'), tal_min: mit(tal, 'tmin'), hoch_max: mit(hoch, 'tmax'), hoch_min: mit(hoch, 'tmin'), regen: mit(T, 'rain'), rp: mx(T, 'prob'), boe: mx(T, 'gust') } };
  });
  await b.close();
  let A = {}; try { A = JSON.parse(fs.readFileSync(DATEI, 'utf8')); } catch (e) {}
  A[w.datum] = w;
  fs.writeFileSync(DATEI, JSON.stringify(A, null, 1));
  console.log('Website-Vorhersage für', w.datum, JSON.stringify(w));
})().catch(e => { console.error('Vergleich nicht möglich:', e.message); process.exit(1); });

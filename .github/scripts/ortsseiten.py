#!/usr/bin/env python3
"""Ortsseiten „Wetter <Ort> – live gemessen“ (22.11.2026, Entwurf B mit Himmel-Kopf von Kingman freigegeben).
Schreibt je Ort eine statische HTML-Seite mit den aktuellen Messwerten direkt im HTML (für Google),
dazu ein kleines Skript, das die Werte im Browser alle paar Minuten aus data/odenwald-live.json auffrischt.
Aufruf: python ortsseiten.py <Zielordner> [Ort …]   (ohne Ort: alle)"""
import json, os, sys, html, datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Berlin')
BASIS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
SITE = 'https://wetter-badkoenig.de/'
SLUG = {'Michelstadt': 'michelstadt', 'Höchst i. Odw.': 'hoechst', 'Breuberg': 'breuberg', 'Mossautal': 'mossautal', 'Oberzent': 'oberzent',
        'Reichelsheim': 'reichelsheim', 'Brombachtal': 'brombachtal', 'Lützelbach': 'luetzelbach'}
KURZ = {'Höchst i. Odw.': 'Höchst'}
VORH = {'Höchst i. Odw.': 'Höchst'}   # Name in fb/daten.json „orte“
WORT = {0: 'klar', 1: 'heiter', 2: 'wolkig', 3: 'bedeckt', 45: 'neblig', 48: 'neblig mit Reif', 51: 'Nieselregen', 53: 'Nieselregen', 55: 'Nieselregen',
        61: 'Regen', 63: 'Regen', 65: 'kräftiger Regen', 71: 'Schnee', 73: 'Schnee', 75: 'kräftiger Schnee', 80: 'Schauer', 81: 'Schauer', 82: 'kräftige Schauer',
        85: 'Schneeschauer', 86: 'Schneeschauer', 95: 'Gewitter', 96: 'Gewitter', 99: 'Gewitter'}


def k(v, n=1):
    if v is None: return '–'
    s = ('%.*f' % (n, v)).replace('.', ',')
    return s.replace('-', '−')


KOPF = ''
def himmel_klasse():
    n = dt.datetime.now(TZ); h = n.hour + n.minute / 60; m = n.month - 1
    auf = [8, 7.5, 6.7, 6.6, 5.8, 5.3, 5.5, 6.1, 6.9, 7.6, 7.5, 8.2][m]; unt = [16.9, 17.7, 18.5, 20.3, 21, 21.5, 21.4, 20.7, 19.6, 18.5, 16.7, 16.4][m]
    return 'nacht' if h < auf - 0.6 or h > unt + 0.6 else 'daemmer' if h < auf + 0.6 or h > unt - 0.6 else 'tag'


def seo_jetzt(alle):
    """Startseite: ein Satz mit den echten Werten von Bad König direkt im HTML (für Google), höchstens einmal pro Stunde neu."""
    import re
    o = next((x for x in alle if x['name'] == 'Bad König'), None)
    if not o or o.get('t') is None: return
    p = os.path.join(BASIS, 'index.html'); t = open(p, encoding='utf-8').read()
    m = re.search(r'(<!-- SEO-JETZT ANFANG -->)(.*?)(<!-- SEO-JETZT ENDE -->)', t, re.S)
    if not m: return
    std = dt.datetime.now(TZ).strftime('%d.%m.%Y %H')
    if 'data-std="%s"' % std in m.group(2): return
    wind = 'windstill' if not o.get('w') and not o.get('g') else 'Wind %s km/h, Böen %s km/h' % (k(o.get('w'), 0), k(o.get('g'), 0))
    satz = '<p class="foot" id="seoJetzt" data-std="%s">Aktuell in Bad König (eigene Station, %s Uhr): %s °C, %s %% Luftfeuchte, %s, Luftdruck %s hPa, Regen heute %s l/m².</p>' % (
        std, (o.get('zeit') or '')[11:16], k(o.get('t')), k(o.get('rh'), 0), wind, k(o.get('p'), 0), k(o.get('r')))
    t = t[:m.start()] + m.group(1) + satz + m.group(3) + t[m.end():]
    open(p, 'w', encoding='utf-8').write(t); print('Startseite: Jetzt-Satz aktualisiert')


def _kopf():
    try:
        import re
        t = open(os.path.join(BASIS, 'index.html'), encoding='utf-8').read()
        svg = re.search(r'<svg class="brandlogo".*?</svg>', t, re.S).group(0)
    except Exception: svg = '<b>Private Wetterstation Bad König</b>'
    nav = ''.join('<a href="%s%s"%s>%s</a>' % (SITE, h, ' class="on"' if n == 'Aktuell Odenwald' else '', n) for h, n in
                  (('', 'Aktuell Bad König'), ('#odenwald', 'Aktuell Odenwald'), ('#vorhersage', 'Vorhersage'), ('#historie', 'Historie'), ('#statistik', 'Statistik'), ('#video', 'Videos')))
    return '<div class="logo"><a href="%s" aria-label="Startseite">%s</a></div><nav class="nav">%s</nav>' % (SITE, svg, nav)


def max_satz(name, vh, nied):
    """Kurzer Satz aus Ortsvorhersage + gemeinsamer Einstufung (gleiche Grundlage wie Max)."""
    if not vh: return ''
    h, m = vh[0], vh[1] if len(vh) > 1 else None
    t = []
    jetzt = dt.datetime.now(TZ)
    if m and jetzt.hour >= 17:
        if m['tmin_kalt'] <= 0: t.append('In %s wird es heute Nacht frostig, bis %s Grad.' % (name, k(m['tmin_kalt'], 0)))
        else: t.append('Heute Nacht sinken die Werte in %s auf etwa %s Grad.' % (name, k(m['tmin'], 0)))
        t.append('Morgen %s bei %s Grad.' % (WORT.get(m['code'], 'wechselhaft'), k(m['tmax'], 0)))
    else:
        t.append('Heute in %s %s, bis %s Grad.' % (name, WORT.get(h['code'], 'wechselhaft'), k(h['tmax'], 0)))
        if nied and nied.get('stufe') in ('schauer', 'regen', 'gewitter'): t.append('Regenschirm einpacken.')
    return ' '.join(t)


def schnee_kasten(o):
    """04.12.2026 (Kingman): Schneehöhe der nächsten DWD-Station (7 Uhr) – nur wenn Schnee liegt und der Wert höchstens 2 Tage alt ist."""
    # 05.12.2026 (Kingman): Lützelbach live vom Laser-Schneesensor (AWEKAS, Robin Volkmann) – Vorrang vor dem DWD-Wert, solange höchstens 3 Stunden alt
    sh = o.get('schnee'); sz = o.get('schnee_zeit')
    if sh and sz and (dt.datetime.now(TZ) - dt.datetime.fromisoformat(sz)).total_seconds() < 3 * 3600:
        sm = o.get('schnee_morgen'); d = (sh - sm) if sm is not None else None
        seit = ('Seit heute früh %s%s cm · ' % ('+' if d > 0 else '−', ('%g' % abs(d)).replace('.', ','))) if d else ''
        q = (' von Robin Volkmann (<a href="%s" target="_blank" rel="noopener">wetterstation-woerth.de</a>)' % html.escape(o['quelle_url'])) if o.get('quelle_url') else ''
        return ('<section class="card" style="background:#eef6ff"><div style="display:flex;justify-content:space-between;align-items:baseline;gap:6px;flex-wrap:wrap">'
                '<b style="font-size:19px">❄️ Schneehöhe jetzt: <span id="snw">%s</span> cm</b><span style="font-size:12px;font-weight:700;color:#0b7a3e;background:#dff3e7;border-radius:10px;padding:1px 8px">● live</span></div>'
                '<small style="color:var(--muted)">%sgemessen um <span id="snz">%s</span> Uhr mit dem Laser-Schneesensor der Station Lützel-Wiebelsbach%s</small></section>\n') % (
                ('%g' % sh).replace('.', ','), seit, sz[11:16], q)
    try: S = json.load(open(os.environ.get('SCHNEE_DATEI') or os.path.join(BASIS, 'data', 'schnee.json'), encoding='utf-8'))
    except Exception: return ''
    k_ = (S.get('orte') or {}).get(o['name']); w = (S.get('stationen') or {}).get(k_) if k_ else None
    if not w or not w.get('sh'): return ''
    tag = dt.date.fromisoformat(w['datum']); heute = dt.datetime.now(TZ).date()
    if (heute - tag).days > 2 and not os.environ.get('SCHNEE_TEST'): return ''
    wann = 'heute früh' if tag == heute else 'gestern früh' if (heute - tag).days == 1 else 'am %d.%d. früh' % (tag.day, tag.month)
    ns = ('Neuschnee %d cm · ' % w['nsh']) if w.get('nsh') else ''
    return ('<section class="card" style="background:#eef6ff"><b style="font-size:19px">❄️ Schneehöhe %s: %d cm</b><br>'
            '<small style="color:var(--muted)">%sDWD-Station %s (%d m), gemessen um 7 Uhr</small></section>\n') % (wann, w['sh'], ns, html.escape(w['name']), w['el'])


def seite(o, alle, vh, nied, stand, stil='himmel', nacht=None):
    X = extras(o, alle, vh, nacht)   # 04.12.2026: ausführliche Ortsseite (von Kingman freigegeben)
    n = o['name']; kn = KURZ.get(n, n); slug = SLUG[n]
    zeit = (o.get('zeit') or '')[11:16]
    wind = 'windstill' if not o.get('w') and not o.get('g') else '%s km/h, Böen %s' % (k(o.get('w'), 0), k(o.get('g'), 0))
    desc = 'Aktuell in %s: %s °C, %s %% Luftfeuchte, %s (%s Uhr). Echte Messwerte aus %s im Odenwald, Vorhersage für heute und morgen, Regen der letzten Tage.' % (
        kn, k(o.get('t')), k(o.get('rh'), 0), wind, zeit, kn)
    vt = ''
    if vh:
        def tag(i, was):
            d = vh[i]; return '<div class="box"><small>%s</small><b>%s, %s °C</b><span>Nacht bis %s °C</span></div>' % (was, WORT.get(d['code'], 'wechselhaft'), k(d['tmax'], 0), k(d['tmin_kalt'], 0))
        vt = '<div class="zwei">' + tag(0, 'Heute') + (tag(1, 'Morgen') if len(vh) > 1 else '') + '</div>'
    ms = max_satz(kn, vh, nied)
    andere = ' · '.join('<a href="%s.html">%s</a>' % (SLUG[x['name']], KURZ.get(x['name'], x['name'])) for x in alle if x['name'] in SLUG and x['name'] != n)
    ld = {'@context': 'https://schema.org', '@type': 'WebPage', 'name': 'Wetter %s live' % kn, 'description': desc, 'url': SITE + slug + '.html',
          'about': {'@type': 'Place', 'name': kn, 'geo': {'@type': 'GeoCoordinates', 'latitude': o['lat'], 'longitude': o['lon'], 'elevation': o['el']}},
          'isPartOf': {'@type': 'WebSite', 'name': 'Private Wetterstation Bad König', 'url': SITE}}
    e = html.escape
    return f'''<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wetter {e(kn)} live – gemessen, nicht geschätzt | Private Wetterstation Bad König</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}{slug}.html">
<meta property="og:title" content="Wetter {e(kn)} live – gemessen im Odenwald">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{SITE}{slug}.html">
<meta property="og:image" content="{SITE}vorschau.jpg">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<style>
:root{{--bg:#EAF0F3;--surface:#fff;--ink:#12252E;--muted:#56707C;--line:#D6E0E5;--accent:#1A6BA6}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}}
.kopf{{background:linear-gradient(180deg,#2f6fb0 0%,#7fb3e0 70%,#cfe3f3 100%);color:#fff;padding:18px 16px 70px}}
.kopf .in{{max-width:900px;margin:0 auto}}.kopf a{{color:#fff;text-decoration:none;opacity:.9}}.brot{{font-size:13px}}
h1{{margin:10px 0 2px;font-size:clamp(1.7rem,4.5vw,2.4rem);line-height:1.15}}.unter{{opacity:.9;font-size:14px}}
.wrap{{max-width:900px;margin:-50px auto 0;padding:0 16px 40px;display:grid;gap:14px}}
.card{{background:var(--surface);border-radius:16px;padding:18px 20px}}
.werte{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}}
.werte div{{background:#f3f7fa;border-radius:12px;padding:10px 12px}}.werte small,.box small{{display:block;color:var(--muted);font-size:12px}}
.werte b{{font-size:22px;font-weight:600}}.werte .gross b{{font-size:32px}}.werte span{{display:block;font-size:12px;color:var(--muted)}}
.max{{border-left:4px solid var(--accent);padding:6px 12px;display:flex;gap:12px;align-items:center}}.max img{{width:48px;height:48px;border-radius:50%}}
.zwei{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}.box{{border:1px solid var(--line);border-radius:12px;padding:10px 12px}}.box b{{display:block}}.box span{{font-size:13px;color:var(--muted)}}
.regen{{display:flex;gap:18px;flex-wrap:wrap;font-size:14px;color:var(--muted)}}
a{{color:var(--accent)}}.links{{font-size:14px;color:var(--muted)}}.fuss{{font-size:13px;color:var(--muted);text-align:center}}
html .himmel{{padding-top:14px}}.himmel.nacht{{background:linear-gradient(180deg,#0b1a33 0%,#1d3f6e 55%,#3d6fa3 100%)}}.himmel.tag{{background:linear-gradient(180deg,#2f6fb0 0%,#5f9fd6 60%,#a9cdec 100%)}}.himmel.daemmer{{background:linear-gradient(180deg,#27315f 0%,#8a5c86 55%,#f0a46c 100%)}}
.logo{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}}.logo svg{{height:84px;width:auto}}.bl-sub{{fill:#f59e0b}}.bl-main{{fill:#fff}}
.nav{{display:flex;flex-wrap:wrap;gap:4px;margin:10px 0 8px;padding:6px;border-radius:12px;background:rgba(255,255,255,.12)}}.nav a{{font-size:14px;padding:4px 10px;border-radius:8px;opacity:1}}.nav a.on{{background:#f59e0b;color:#1b1b1b}}
@media(max-width:640px){{.werte{{grid-template-columns:1fr 1fr}}.zwei{{grid-template-columns:1fr}}}}{(chr(10) + EXTRA_CSS + chr(10) + '@media(max-width:640px){.vgl div{grid-template-columns:96px 1fr 62px}}') if X else ''}
</style>
</head>
<body>
<header id="kopf" class="kopf{(' himmel ' + himmel_klasse()) if stil == 'himmel' else ''}"><div class="in">
{KOPF if stil == 'himmel' else ''}
<div class="brot"><a href="{SITE}">Private Wetterstation Bad König</a> › <a href="{SITE}#odenwald">Odenwald</a> › {e(kn)}</div>
<h1>Wetter {e(kn)} – live gemessen</h1>
<div class="unter">{('Messwerte der ' + e(o['quelle'])) if o.get('quelle_url') else 'Messwerte einer privaten Wetterstation'} in {e(kn)} ({o['el']} m), alle {10 if o.get('api') == 'awekas' else 20} Minuten neu · Stand <span id="zeit">{zeit}</span> Uhr</div>
</div></header>
<main class="wrap">
<section class="card"><div class="werte">
<div class="gross"><small>Jetzt</small><b id="t">{k(o.get('t'))} °C</b><span>{('gestern ' + k(o.get('t_gestern')) + ' °C um diese Zeit') if o.get('t_gestern') is not None else ''}</span></div>
<div><small>Luftfeuchte</small><b id="rh">{k(o.get('rh'), 0)} %</b></div>
<div><small>Wind</small><b id="w">{wind}</b></div>
<div><small>Luftdruck</small><b id="p">{k(o.get('p'), 0)} hPa</b></div>
</div></section>
{schnee_kasten(o)}{('<section class="card" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:15px;background:#eaf2fb"><span>📡 Messwerte von der <b>' + e(o['quelle']) + '</b></span><span style="display:flex;gap:8px;flex-wrap:wrap"><a href="' + e(o['quelle_url']) + '" target="_blank" rel="noopener" style="background:#2f6fb0;color:#fff;border-radius:999px;padding:5px 12px;text-decoration:none;font-weight:600">🌐 Website</a>' + ('<a href="' + e(o['quelle_wa']) + '" target="_blank" rel="noopener" style="background:#25d366;color:#fff;border-radius:999px;padding:5px 12px;text-decoration:none;font-weight:600">💬 WhatsApp-Kanal</a>' if o.get('quelle_wa') else '') + '</span></section>' + chr(10)) if o.get('quelle_url') else ''}{''.join(X.get(a, '') + chr(10) for a in ('mehr', 'stunden') if X.get(a))}{('<section class="card max"><img src="' + SITE + 'max-kopf.png" alt=""><div><b>Max sagt:</b> ' + e(ms) + '</div></section>') if ms else ''}
{('<section class="card">' + vt + '</section>') if vt else ''}{''.join(chr(10) + X.get(a, '') for a in ('nacht', 'woche', 'kurve') if X.get(a))}
<section class="card regen"><span>Regen heute: <b>{k(o.get('r'))} l/m²</b></span><span>7 Tage: <b>{k(o.get('r7'), 0)} l/m²</b></span><span>Dieser Monat: <b>{k(o.get('rmon'), 0)} l/m²</b></span></section>
{(X.get('vergleich', '') + chr(10)) if X.get('vergleich') else ''}<section class="card links">Weitere Orte: {andere} · <a href="{SITE}">Wetter Bad König</a><br>Mehr: <a href="{SITE}#odenwald">Karte Odenwaldkreis</a> · <a href="{SITE}#video">Max-Videos</a> · <a href="https://www.dwd.de/DE/wetter/warnungen_gemeinden/warnWetter_node.html" rel="noopener">DWD-Warnungen</a></section>
<p class="fuss">Messwerte: {e(o.get('quelle') or 'private Station')} in {e(kn)}{(' – <a href="%s" target="_blank" rel="noopener">Website</a> · <a href="%s" target="_blank" rel="noopener">WhatsApp-Kanal</a>' % (e(o['quelle_url']), e(o.get('quelle_wa', '')))) if o.get('quelle_url') else ''} · Vorhersage: an den Odenwald angepasste Modellmischung · <a href="{SITE}impressum.html">Impressum &amp; Datenschutz</a></p>
</main>
<script>
(function(){{var N={json.dumps(n, ensure_ascii=False)};function f(v,n){{return v==null?'–':v.toFixed(n).replace('.',',').replace('-','−')}}
function lade(){{fetch('{SITE}data/odenwald-live.json?x='+Date.now()).then(function(r){{return r.json()}}).then(function(d){{var o=(d.orte||[]).concat(d.extra||[]).filter(function(x){{return x.name==N}})[0];if(!o)return;
document.getElementById('t').textContent=f(o.t,1)+' °C';document.getElementById('rh').textContent=f(o.rh,0)+' %';document.getElementById('p').textContent=f(o.p,0)+' hPa';
document.getElementById('w').textContent=(!o.w&&!o.g)?'windstill':f(o.w,0)+' km/h, Böen '+f(o.g,0);document.getElementById('zeit').textContent=(o.zeit||'').slice(11,16);var sw=document.getElementById('snw');if(sw&&o.schnee!=null&&o.schnee_zeit){{sw.textContent=String(o.schnee).replace('.',',');document.getElementById('snz').textContent=o.schnee_zeit.slice(11,16)}}}}).catch(function(){{}})}}
setInterval(lade,5*60000);
var k=document.getElementById('kopf');if(k&&k.classList.contains('himmel')){{var h=new Date().getHours()+new Date().getMinutes()/60,m=new Date().getMonth(),auf=[8,7.5,6.7,6.6,5.8,5.3,5.5,6.1,6.9,7.6,7.5,8.2][m],unt=[16.9,17.7,18.5,20.3,21,21.5,21.4,20.7,19.6,18.5,16.7,16.4][m];
k.classList.remove('tag','nacht','daemmer');k.classList.add(h<auf-0.6||h>unt+0.6?'nacht':(h<auf+0.6||h>unt-0.6)?'daemmer':'tag')}}}})();
</script>
</body>
</html>
'''


# ---------------------------------------------------------------- Ausführlichere Ortsseite (04.12.2026, Testvorschau Michelstadt von Kingman freigegeben)
SYM = {'klar': '☀️', 'heiter': '🌤️', 'wolkig': '⛅', 'bedeckt': '☁️', 'nebel': '🌫️', 'niesel': '🌦️', 'regen': '🌧️', 'schauer': '🌦️', 'schnee': '🌨️', 'gewitter': '⛈️'}
CODE_SYM = {0: '☀️', 1: '🌤️', 2: '⛅', 3: '☁️', 45: '🌫️', 48: '🌫️'}
def sym(wx, nacht=False):
    w = (wx or '').lower()
    for k_, v in SYM.items():
        if k_ in w: return ('🌙' if nacht and k_ in ('klar', 'heiter') else v)
    return '☁️'
def code_sym(c):
    if c in CODE_SYM: return CODE_SYM[c]
    if c >= 95: return '⛈️'
    if c in (71, 73, 75, 77, 85, 86): return '🌨️'
    if c >= 80: return '🌦️'
    return '🌧️'
RICHT = ['Nord', 'Nordost', 'Ost', 'Südost', 'Süd', 'Südwest', 'West', 'Nordwest']
TAGE = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']


def extras(o, alle, vh, nacht):
    """Zusätzliche Abschnitte: mehr Messwerte, 24-h-Kurve (gemessen), nächste Stunden, heute Nacht, 7 Tage, Vergleich."""
    n = o['name']; kn = KURZ.get(n, n); jetzt = dt.datetime.now(TZ); e = html.escape; teile = {}
    # 1) gemessen: letzte 24 h aus dem Archiv
    pkt = []
    try:
        for mon in sorted({(jetzt - dt.timedelta(days=1)).strftime('%Y-%m'), jetzt.strftime('%Y-%m')}):
            A = json.load(open(os.path.join(BASIS, 'data', 'odenwald-archiv', mon + '.json'), encoding='utf-8')).get(n) or {}
            for z, v in A.items():
                t0 = dt.datetime.fromisoformat(z).replace(tzinfo=TZ)
                if jetzt - t0 <= dt.timedelta(hours=24) and v and v[0] is not None: pkt.append((t0, v[0], v[4] if len(v) > 4 else None))
    except Exception: pass
    pkt.sort()
    heute = [t for z, t, _ in pkt if z.date() == jetzt.date()]
    # 2) mehr Messwerte
    zus = []
    if o.get('gf') is not None: zus.append(('Gefühlt', k(o['gf']) + ' °C'))
    if o.get('td') is not None: zus.append(('Taupunkt', k(o['td']) + ' °C'))
    if o.get('wd') is not None and (o.get('w') or o.get('g')): zus.append(('Wind aus', RICHT[int((o['wd'] % 360 + 22.5) // 45) % 8]))
    if o.get('p3h') is not None:
        d3 = o['p3h']; zus.append(('Luftdruck 3 h', ('steigt' if d3 >= 1 else 'fällt' if d3 <= -1 else 'gleichbleibend') + ' (%s%s hPa)' % ('+' if d3 > 0 else '', k(d3))))
    if heute: zus.append(('Heute bisher', '%s bis %s °C' % (k(min(heute)), k(max(heute)))))
    ts = sorted([x for x in alle if x.get('t') is not None and x['name'] in SLUG or x['name'] == 'Bad König'], key=lambda x: -x['t'])
    ts = [x for x in ts if x.get('t') is not None]
    if o.get('t') is not None and ts:
        rang = [x['name'] for x in ts].index(n) + 1
        zus.append(('Im Kreis', 'gerade der wärmste Ort' if rang == 1 else 'gerade der kälteste Ort' if rang == len(ts) else 'Platz %d von %d (warm → kalt)' % (rang, len(ts))))
    teile['mehr'] = '<section class="card"><h2>Mehr Messwerte</h2><div class="werte">' + ''.join('<div><small>%s</small><b class="kl">%s</b></div>' % (a, b) for a, b in zus) + '</div></section>' if zus else ''
    # 3) 24-h-Kurve
    if len(pkt) > 6:
        W_, H_ = 860, 260; t0 = jetzt - dt.timedelta(hours=24)
        tv = [t for _, t, _ in pkt]; lo, hi = min(tv), max(tv); lo, hi = (lo - 1, hi + 1) if hi - lo < 2 else (lo - 0.3, hi + 0.3)
        X = lambda z: 56 + (z - t0).total_seconds() / 86400 * (W_ - 90); Y = lambda t: 30 + (hi - t) / (hi - lo) * (H_ - 75)
        lin = ' '.join('%.1f,%.1f' % (X(z), Y(t)) for z, t, _ in pkt)
        fl = 'M%.1f,%d L' % (X(pkt[0][0]), H_ - 36) + ' L'.join('%.1f,%.1f' % (X(z), Y(t)) for z, t, _ in pkt) + ' L%.1f,%d Z' % (X(pkt[-1][0]), H_ - 36)
        ach = ''.join('<line x1="50" x2="%d" y1="%.1f" y2="%.1f" class="gl"/><text x="44" y="%.1f" class="ax" text-anchor="end">%s°</text>' % (W_ - 20, Y(v), Y(v), Y(v) + 4, k(v, 0))
                      for v in sorted({round(lo + (hi - lo) * f) for f in (0.15, 0.5, 0.85)}))
        uhr = ''
        for hh in range(0, 25, 6):
            z = (t0 + dt.timedelta(hours=hh)).replace(minute=0)
            if t0 <= z <= jetzt: uhr += '<text x="%.1f" y="%d" class="ax" text-anchor="middle">%s</text>' % (X(z), H_ - 8, z.strftime('%H') + ' Uhr')
        nul = ('<line x1="40" x2="%d" y1="%.1f" y2="%.1f" class="null"/>' % (W_ - 20, Y(0), Y(0))) if lo < 0 < hi else ''
        mx = max(pkt, key=lambda x: x[1]); mn = min(pkt, key=lambda x: x[1])
        mark = ''.join('<circle cx="%.1f" cy="%.1f" r="4" fill="%s"/><text x="%.1f" y="%.1f" class="mk" text-anchor="middle">%s°</text>' % (X(z), Y(t), f, X(z), Y(t) + dy, k(t))
                       for (z, t, _), f, dy in ((mx, '#e0662d', -12), (mn, '#2f6fb0', 28)))
        rs = sum(r for _, _, r in pkt[-1:] if r) if pkt else 0
        teile['kurve'] = ('<section class="card"><h2>Die letzten 24 Stunden – gemessen in %s</h2><svg viewBox="0 0 %d %d" class="kurve" role="img" aria-label="Temperaturverlauf der letzten 24 Stunden">'
                          '<path d="%s" class="fl"/>%s%s<polyline points="%s" class="ln"/>%s%s</svg><p class="hint">Höchstwert %s °C um %s Uhr · Tiefstwert %s °C um %s Uhr</p></section>') % (
            e(kn), W_, H_, fl, ach, nul, lin, mark, uhr, k(mx[1]), mx[0].strftime('%H:%M'), k(mn[1]), mn[0].strftime('%H:%M'))
    # 4) nächste Stunden (Ortsvorhersage)
    try:
        S = json.load(open(os.path.join(BASIS, 'data', 'odenwald-stunden.json'), encoding='utf-8')); so = S['orte'].get(n) or S['orte'].get(kn)
        zl = []
        for i, z in enumerate(S['zeiten']):
            zz = dt.datetime.fromisoformat(z).replace(tzinfo=TZ)
            if zz < jetzt - dt.timedelta(minutes=30) or len(zl) >= 12: continue
            if zl and zz.hour % 2: continue
            nt = zz.hour < 7 or zz.hour >= 17
            zl.append('<div><small>%s</small><i>%s</i><b>%s°</b><span>%s</span></div>' % ('jetzt' if not zl else zz.strftime('%H') + ' Uhr', sym(so['wx'][i], nt), k(so['t'][i], 0),
                      ('💧 %d %%' % so['rp'][i]) if so['rp'][i] >= 20 else ('Böen %d' % so['g'][i]) if so['g'][i] >= 30 else '&nbsp;'))
        teile['stunden'] = '<section class="card"><h2>Die nächsten Stunden in %s</h2><div class="leiste">%s</div></section>' % (e(kn), ''.join(zl)) if zl else ''
    except Exception: teile['stunden'] = ''
    # 5) heute Nacht
    no = (nacht or {}).get('orte', {}).get(kn) or (nacht or {}).get('orte', {}).get(n)
    if no and (jetzt.hour >= 12 or jetzt.hour < 5):
        kp = no.get('kratzen_p', 0)
        kr = 'Scheibenkratzen eher nicht nötig' if kp < 30 else 'Scheibenkratzen möglich (%d %%)' % kp if kp < 60 else 'Morgens Scheiben kratzen (%d %%)' % kp
        rg = {'trocken': 'trocken', 'vereinzelt': 'meist trocken', 'schauer': 'zeitweise Schauer', 'regen': 'Regen', 'gewitter': 'Gewitter'}.get(nacht.get('regen'), '')
        teile['nacht'] = ('<section class="card nachtk"><h2>🌙 Heute Nacht in %s</h2><div class="werte"><div><small>Tiefstwert</small><b>%s °C</b></div><div><small>Wolken</small><b class="kl">%d %%</b></div>'
                          '<div><small>Niederschlag</small><b class="kl">%s</b></div><div><small>Auto morgens</small><b class="kl">%s</b></div></div></section>') % (e(kn), k(no['tmin'], 0), no.get('wolken', 0), rg or '–', kr)
    # 6) 7 Tage
    if vh:
        tg = []
        for i, d in enumerate(vh[:7]):
            dd = jetzt.date() + dt.timedelta(days=i)
            tg.append('<div><small>%s</small><i>%s</i><b>%s°</b><span>%s°</span></div>' % ('Heute' if i == 0 else 'Morgen' if i == 1 else TAGE[dd.weekday()] + ' ' + dd.strftime('%d.'), code_sym(d['code']),
                      k(d['tmax'], 0), k(d.get('tmin_kalt', d['tmin']), 0)))
        teile['woche'] = '<section class="card"><h2>7 Tage für %s</h2><div class="leiste woche">%s</div><p class="hint">oben Höchstwert am Tag, unten Tiefstwert der Nacht · an den Odenwald angepasste Modellmischung</p></section>' % (e(kn), ''.join(tg))
    # 7) Vergleich jetzt
    if ts:
        mx_ = max(x['t'] for x in ts); mn_ = min(x['t'] for x in ts)
        zeilen = ''.join('<div class="vz%s"><span>%s</span><i style="--b:%.0f%%"></i><b>%s °C</b></div>' % (' ich' if x['name'] == n else '', ('<a href="%s.html">%s</a>' % (SLUG[x['name']], KURZ.get(x['name'], x['name'])) if x['name'] in SLUG and x['name'] != n
                         else ('<a href="%s">Bad König</a>' % SITE if x['name'] == 'Bad König' else e(KURZ.get(x['name'], x['name'])))), 12 + 88 * ((x['t'] - mn_) / (mx_ - mn_) if mx_ > mn_ else 1), k(x['t'])) for x in ts)
        teile['vergleich'] = '<section class="card"><h2>So warm ist es gerade im Odenwaldkreis</h2><div class="vgl">%s</div></section>' % zeilen
    return teile


EXTRA_CSS = """.wrap>*{min-width:0}h2{font-size:17px;margin:0 0 10px}.kl{font-size:17px!important}.hint{font-size:12.5px;color:var(--muted);margin:6px 0 0}
.kurve{width:100%;height:auto;display:block}.kurve .fl{fill:rgba(47,111,176,.12)}.kurve .ln{fill:none;stroke:#2f6fb0;stroke-width:3.5;stroke-linejoin:round}
.kurve .gl{stroke:#e3eaef}.kurve .null{stroke:#7fb3e0;stroke-dasharray:4 4}.kurve .ax{font-size:19px;fill:#56707C}.kurve .mk{font-size:21px;font-weight:600;fill:#12252E}
.leiste{display:flex;gap:8px;overflow-x:auto;padding-bottom:4px}.leiste div{flex:0 0 68px;text-align:center;background:#f3f7fa;border-radius:12px;padding:8px 4px}
.leiste small{display:block;font-size:12px;color:var(--muted)}.leiste i{display:block;font-style:normal;font-size:24px;line-height:1.3}.leiste b{display:block;font-size:17px}.leiste span{display:block;font-size:11px;color:var(--muted);white-space:nowrap}
.woche div{flex:1 0 74px}.woche span{font-size:13px}.nachtk{background:linear-gradient(135deg,#14284a,#2c4f86);color:#fff}.nachtk .werte div{background:rgba(255,255,255,.1)}.nachtk small{color:#bcd0ea!important}
.vgl{display:grid;gap:6px}.vgl div{display:grid;grid-template-columns:120px 1fr 70px;align-items:center;gap:8px;font-size:14px}.vgl i{display:block;height:10px;border-radius:6px;background:#bcd3e6;width:var(--b)}
.vgl b{text-align:right}.vgl .ich{font-weight:700}.vgl .ich i{background:#f59e0b}.test{background:#f59e0b;color:#1b1b1b;border-radius:8px;padding:2px 8px;font-size:13px;vertical-align:middle}"""


def main():
    ziel = sys.argv[1] if len(sys.argv) > 1 else BASIS
    nur = sys.argv[2:]
    L = json.load(open(os.path.join(BASIS, 'data', 'odenwald-live.json'), encoding='utf-8'))
    alle = L['orte'] + L.get('extra', [])
    try:
        D = json.load(open(os.path.join(BASIS, 'fb', 'daten.json'), encoding='utf-8'))
        vor = D.get('orte') or {}; nied = (D.get('tage') or [{}])[0].get('nied')
        T_ = D.get('tage') or []; nacht = (T_[1].get('nacht') if len(T_) > 1 else None) or (T_[0].get('nacht') if T_ else None)
    except Exception: vor, nied, nacht = {}, None, None
    global KOPF
    KOPF = _kopf()
    stil = os.environ.get('STIL', 'himmel')
    os.makedirs(ziel, exist_ok=True)
    for o in alle:
        if o['name'] not in SLUG or (nur and SLUG[o['name']] not in nur): continue
        p = os.path.join(ziel, SLUG[o['name']] + os.environ.get('ENDUNG', '') + '.html')
        neu = seite(o, alle, vor.get(VORH.get(o['name'], o['name'])), nied, L.get('stand'), stil, nacht)
        try: alt = open(p, encoding='utf-8').read()
        except Exception: alt = ''
        if alt != neu: open(p, 'w', encoding='utf-8').write(neu); print('geschrieben:', p)
    if ziel == BASIS and not nur: seo_jetzt(alle)


if __name__ == '__main__': main()

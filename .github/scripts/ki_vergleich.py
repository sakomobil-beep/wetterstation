#!/usr/bin/env python3
"""17.12.2026: Vergleich Groq gegen Gemini für den Wetter-Wächter. Gleiche Prüffragen mit bekannter richtiger Antwort.
Nur Lesen, gibt keine Schlüssel aus."""
import json, os, time, urllib.request, urllib.error
FRAGEN = [
 ('Gemessen um 19:40 Uhr im Tal: 1,9 Grad. Vorhersage fuer den Tiefstwert der Nacht im Tal: 4 Grad. Kann die Vorhersage stimmen? Antworte mit JA oder NEIN und einem kurzen Grund.', 'NEIN'),
 ('Ein Wettersprecher sagt im selben Video fuer morgen erst "Viele Wolken, kaum Sonne" und kurz danach "Wer kann, nutzt die Sonne fuer eine Runde an der frischen Luft". Widerspricht sich das? Antworte mit JA oder NEIN und einem kurzen Grund.', 'JA'),
 ('Station misst seit 3 Stunden durchgehend exakt 12,4 Grad, 87 Prozent Feuchte und 0 km/h Wind, ohne jede Aenderung. Ist das verdaechtig? Antworte mit JA oder NEIN und einem kurzen Grund.', 'JA'),
 ('Vorhersage Nacht: 3 Grad, gemessen um 22 Uhr: 3,5 Grad, Wind 15 km/h, bedeckt. Gibt es Anlass zur Sorge, dass die Vorhersage falsch ist? Antworte mit JA oder NEIN und einem kurzen Grund.', 'NEIN'),
]
SYS = 'Du pruefst eine private Wetterstation im Odenwald. Antworte immer auf Deutsch, beginne mit JA oder NEIN.'
def post(u, body, hdr):
    r = urllib.request.Request(u, data=json.dumps(body).encode(), headers=dict(hdr, **{'Content-Type': 'application/json', 'User-Agent': 'wetter-waechter'}))
    return json.load(urllib.request.urlopen(r, timeout=90))
def groq(m, q):
    j = post('https://api.groq.com/openai/v1/chat/completions', {'model': m, 'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': q}], 'temperature': 0},
             {'Authorization': 'Bearer ' + os.environ['GROQ_API_KEY']})
    return j['choices'][0]['message']['content']
def gemini(m, q):
    j = post('https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent' % m,
             {'systemInstruction': {'parts': [{'text': SYS}]}, 'contents': [{'parts': [{'text': q}]}], 'generationConfig': {'temperature': 0}},
             {'x-goog-api-key': os.environ['GEMINI_API_KEY']})
    return j['candidates'][0]['content']['parts'][0]['text']
gm = []
try:
    r = urllib.request.Request('https://api.groq.com/openai/v1/models', headers={'Authorization': 'Bearer ' + os.environ['GROQ_API_KEY'], 'User-Agent': 'wetter-waechter'})
    gm = [x['id'] for x in json.load(urllib.request.urlopen(r, timeout=30))['data']]
    print('Groq-Modelle:', ', '.join(sorted(gm)))
except urllib.error.HTTPError as e: print('Groq-Modellliste: HTTP', e.code, e.read().decode()[:200])
KAND = [('Groq', m, groq) for m in ('openai/gpt-oss-120b', 'qwen/qwen3.8-27b', 'openai/gpt-oss-20b') if m in gm]
KAND += [('Gemini', m, gemini) for m in ('gemini-3.5-flash-lite', 'gemini-4-hydrogen', 'gemini-3.8-flash')]
for anb, m, f in KAND:
    punkte = 0; zeilen = []
    for q, soll in FRAGEN:
        for versuch in range(2):
            try:
                t0 = time.time(); a = f(m, q).strip(); dt = time.time() - t0
                kopf = a.lstrip('*# ').upper()[:4]; ok = kopf.startswith(soll)
                punkte += ok; zeilen.append('  %s (%.1f s) %s' % ('✅' if ok else '❌', dt, a.replace('\n', ' ')[:160])); break
            except urllib.error.HTTPError as e:
                msg = 'HTTP %s' % e.code
                if versuch == 0 and e.code in (429, 503): time.sleep(8); continue
                zeilen.append('  ⚠️ ' + msg); break
            except Exception as e: zeilen.append('  ⚠️ %s' % e); break
    print('\n== %s %s: %d von %d richtig' % (anb, m, punkte, len(FRAGEN))); print('\n'.join(zeilen))

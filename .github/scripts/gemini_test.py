#!/usr/bin/env python3
"""17.12.2026: Test, ob der Gemini-Schlüssel (Secret GEMINI_API_KEY, Projekt „Wetter-Wacht“) funktioniert.
Listet die verfügbaren Textmodelle und stellt jedem Wunschmodell eine kurze Testfrage. Gibt den Schlüssel nie aus."""
import json, os, sys, urllib.request, urllib.error
KEY = os.environ.get('GEMINI_API_KEY', '').strip()
if not KEY: sys.exit('Secret GEMINI_API_KEY fehlt')
B = 'https://generativelanguage.googleapis.com/v1beta'
def get(u):
    r = urllib.request.Request(u, headers={'x-goog-api-key': KEY})
    return json.load(urllib.request.urlopen(r, timeout=30))
try:
    M = get(B + '/models?pageSize=200').get('models', [])
except urllib.error.HTTPError as e:
    sys.exit('Modellliste fehlgeschlagen: %s %s' % (e.code, e.read().decode()[:300]))
namen = [m['name'].split('/')[-1] for m in M if 'generateContent' in m.get('supportedGenerationMethods', [])]
print('Verfügbare Textmodelle (%d):' % len(namen)); [print('  ', n) for n in namen]
wunsch = []
for teil in ('3.5-flash-lite', '4-hydrogen', 'gemma-4-31b'):
    k = [n for n in namen if teil in n]
    if k: wunsch.append(sorted(k, key=len)[0])
frage = {'contents': [{'parts': [{'text': 'Antworte in einem kurzen deutschen Satz: Gemessen 1,9 Grad um 19:40 Uhr, angesagt 4 Grad fuer die Nacht im Tal. Passt das zusammen?'}]}]}
ok = 0
for n in wunsch:
    try:
        r = urllib.request.Request(B + '/models/%s:generateContent' % n, data=json.dumps(frage).encode(), headers={'x-goog-api-key': KEY, 'Content-Type': 'application/json'})
        j = json.load(urllib.request.urlopen(r, timeout=60))
        t = j['candidates'][0]['content']['parts'][0]['text'].strip()
        print('\n✅ %s antwortet: %s' % (n, t[:300])); ok += 1
    except urllib.error.HTTPError as e:
        print('\n❌ %s: HTTP %s %s' % (n, e.code, e.read().decode()[:200]))
    except Exception as e:
        print('\n❌ %s: %s' % (n, e))
print('\nErgebnis: %d von %d Wunschmodellen antworten.' % (ok, len(wunsch)))

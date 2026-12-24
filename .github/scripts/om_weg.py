"""24.12.2026 (Kingman): Open-Meteo zuerst über den eigenen Cloudflare-Worker fragen (cloudflare/open-meteo.js).

GitHub-Rechner teilen sich ihre Internetadressen mit anderen, deshalb war das Tageskontingent abends manchmal schon
verbraucht (429). Über Cloudflare zählt Open-Meteo nur unsere eigenen Abrufe.
Reihenfolge: Cloudflare -> wie bisher direkt -> (im jeweiligen Skript) Reserve/DWD-Ausfallschutz.
Ohne das Kennwort OM_KEY ändert sich nichts. Einbinden genügt: import om_weg
"""
import os, urllib.request

WORKER = 'https://open-meteo.sakomobil.workers.dev'
DIREKT = 'https://api.open-meteo.com/v1/forecast?'
KEY = (os.environ.get('OM_KEY') or '').strip()
AUS = []      # Worker in diesem Lauf ausgefallen -> nicht bei jeder Abfrage erneut warten
_GEMELDET = []
_urlopen = urllib.request.urlopen


def urlopen(url, *a, **k):
    adr = url.full_url if isinstance(url, urllib.request.Request) else url
    if KEY and not AUS and isinstance(adr, str) and adr.startswith(DIREKT):
        try:
            r = _urlopen(urllib.request.Request(WORKER + '/v1/forecast?' + adr[len(DIREKT):],
                                                headers={'User-Agent': 'wetter-badkoenig.de', 'X-OM-Key': KEY}), timeout=30)
            if not _GEMELDET: _GEMELDET.append(1); print('Open-Meteo über Cloudflare.', flush=True)
            return r
        except Exception as e:
            AUS.append(1); print('Open-Meteo über Cloudflare nicht möglich (%s) – frage direkt.' % e, flush=True)
    return _urlopen(url, *a, **k)


urllib.request.urlopen = urlopen

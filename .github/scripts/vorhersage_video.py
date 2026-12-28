#!/usr/bin/env python3
"""Themenvideo „Max erklärt: Wie entsteht eine Wettervorhersage?“ (Querformat 1280×720, ca. 8–9 Minuten) – 15.12.2026.
Nur für YouTube (kein Autopost). Gleiches Gerüst wie das Mümlingtal-Video (mtal_video.py): spannender Einstieg vor der Titelkarte,
Max im dunkelblauen Sakko ohne Mütze, gleiche Stimme wie in den Wettervideos, Musik 2,5 %, Untertitel, Kapitelmarken, Vorschaubild.
Szenen laufen im Takt der Sprechteile (themen_video.ab()).
Fakten: DWD (Radiosonden, Radar, ICON-D2), ECMWF (IFS 9 km, 51 Läufe, KI-Modell AIFS), eigene Daten (data/lernen-bias.json,
data/lernen-kreis.json, data/lernen-verlauf.json; Modellmischung wie odw_stunden.GEW).
Ausgabe: fb/thema-vorhersage.mp4 + .json + .srt + -thumb.jpg
Layout-Regel: Inhalte oben/mittig (y 70–560, x < 1040); unten links Textkarte, unten rechts Max."""
import os, sys, math, random
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import themen_video as T
from themen_video import W, H, F, verlauf, pfeil, wolke, GELB

T.STAND = 'Stand: Dezember 2026'
T.ZIEL = 'thema-vorhersage'
T.LOOK = 'normal'
T.OUTFIT_STUDIO = 'sakko'
T.NEU_MAX = True
T.RATE = '+2%'
T.MUSIK = os.path.join(T.WV.ROOT, 'video', 'musik', 'wissen.mp3')   # „Curious Minds“ – passt zum Wissensthema
T.MUSIK_VOL = 0.025
T.TITEL_NACH = 1
T.OHNE_EINBLENDUNG = (0,)
T.KARTEN_MAX = 1
T.GERAEUSCH = None
T.MARKEN = {'Wie entsteht eine Wettervorhersage?': 'Der Blick in die Zukunft'}
T.TITEL = 'Max erklärt: Wie entsteht eine Wettervorhersage?'
T.KARTE_TITEL = ('Wie entsteht eine Wettervorhersage?', 'Max erklärt · Von der Messung über den Supercomputer bis zur Vorhersage für Bad König')
T.LINK = 'wetter-badkoenig.de'
T.INTRO = ('Morgen 7 Grad, ab 14 Uhr Regen – aber woher wissen wir das? Max erklärt, wie aus Wetterballons, Satelliten und Supercomputern '
           'eine Vorhersage wird, warum Tag 5 unsicherer ist als Tag 1, was ein Schmetterling damit zu tun hat – und wie unsere Wetterstation '
           'in Bad König jeden Tag dazulernt.')
T.TAGS = '#Wettervorhersage #Wettermodell #ICON #ECMWF #Wetter #Odenwald #BadKönig #MaxErklärt'
T.QUELLEN = ('Quellen: Deutscher Wetterdienst (Radiosonden, Wetterradar, ICON-D2) · ECMWF (IFS, Ensemble, KI-Modell AIFS) · '
             'eigene Auswertung Station Bad König (IBADKN33) · wetter-badkoenig.de')
T.STATISCH = ('fazit',)

ab = T.ab
NACHT_O, NACHT_U = (6, 12, 34), (22, 36, 72)
WEISS, HELL = (255, 255, 255), (200, 215, 235)
BLAU, KALT, WARM, GRUEN, ROSA = (90, 170, 255), (90, 170, 255), (255, 170, 80), (110, 220, 150), (255, 130, 190)
_C = {}
rnd = random.Random(15)
STERNE = [(rnd.uniform(0, 1040), rnd.uniform(60, 600), rnd.uniform(0.6, 2.0), rnd.uniform(0, 6.3)) for _ in range(140)]

T.KAPITEL = [
    dict(titel='Wie entsteht eine Wettervorhersage?', szene='v_hook', teile=[
        ('Morgen in Bad König: 7 Grad, ab 14 Uhr Regen. So eine Vorhersage lest ihr jeden Tag.', None),
        ('Aber hinter dieser einen Zeile steckt eine unglaubliche Reise: Wetterballons in 30 Kilometern Höhe, Satelliten im All und Supercomputer, die rund um die Uhr rechnen.', None),
        ('Und am Ende spielt sogar ein Schmetterling eine Rolle. Wie kann man eigentlich in die Zukunft schauen? Genau das zeige ich euch heute.', None),
    ]),
    dict(titel='Wie entsteht eine Wettervorhersage?', szene='v_globus', teile=[
        ('Hallo und herzlich willkommen zu einer neuen Folge von „Max erklärt“. Heute schauen wir hinter die Kulissen der Wettervorhersage.', ('Heute', 'hinter den Kulissen der Vorhersage')),
        ('Eine Vorhersage entsteht in drei großen Schritten: Erst wird gemessen, dann wird gerechnet, und am Ende wird ausgewertet. Und bei uns kommt noch ein vierter Schritt dazu: Max lernt dazu.', ('Drei Schritte', 'messen · rechnen · auswerten')),
    ]),
    dict(titel='1. Messen: Wie ist das Wetter jetzt?', szene='v_messen', teile=[
        ('Wer wissen will, wie das Wetter morgen wird, muss zuerst ganz genau wissen, wie es jetzt ist. Und zwar nicht nur bei uns, sondern auf der ganzen Welt.', ('Schritt 1', 'den Ist-Zustand messen')),
        ('Tausende Wetterstationen messen am Boden Temperatur, Luftdruck, Feuchte und Wind. Auch unsere Station in Bad König misst laufend mit.', ('Bodenstationen', 'Temperatur, Druck, Feuchte, Wind')),
        ('Aber Wetter passiert nicht nur am Boden. Deshalb steigen an rund 1000 Orten weltweit jeden Tag Wetterballons auf, in Deutschland an rund 20 Standorten, zweimal am Tag. Sie messen bis in 20 bis 30 Kilometer Höhe, bis der Ballon platzt.', ('Wetterballons', 'zweimal täglich bis ca. 30 km')),
        ('Dazu kommen Satelliten aus dem All, Messungen von Flugzeugen und Schiffen, und 18 Wetterradare in Deutschland, die Regen in einem Umkreis von 150 Kilometern erkennen.', ('Satellit und Radar', '18 Radare in Deutschland')),
    ]),
    dict(titel='2. Die Atmosphäre in Würfeln', szene='v_gitter', teile=[
        ('Jetzt kommt der Trick: Die Atmosphäre wird in lauter kleine Kästchen zerlegt, wie ein riesiges dreidimensionales Schachbrett. Für jedes Kästchen rechnet der Computer Temperatur, Wind, Druck und Feuchte.', ('Das Gitter', 'die Luft in Kästchen zerlegt')),
        ('Je kleiner die Kästchen, desto genauer. Das europäische Modell ECMWF rechnet weltweit mit Kästchen von 9 Kilometern. Seht ihr, wie grob unser Odenwald damit aussieht? Das ganze Mümlingtal verschwindet in ein, zwei Kästchen.', ('ECMWF', 'Kästchen von 9 km')),
        ('Das deutsche Modell ICON-D2 vom Deutschen Wetterdienst rechnet dagegen mit nur rund 2 Kilometern. Jetzt erkennt man das Tal, die Höhen und sogar einzelne Bergrücken.', ('ICON-D2', 'Kästchen von rund 2 km')),
        ('Und dann geht es los: Mit den Gesetzen der Physik rechnet der Computer aus, wie sich jedes Kästchen in den nächsten Minuten verändert. Dann den nächsten Schritt, und den nächsten, Stunde für Stunde, Tag für Tag in die Zukunft.', ('Physik', 'Schritt für Schritt in die Zukunft')),
    ]),
    dict(titel='3. Supercomputer und KI', szene='v_rechner', teile=[
        ('Das sind unvorstellbar viele Rechnungen. Deshalb laufen die Wettermodelle auf Supercomputern, beim Deutschen Wetterdienst in Offenbach und beim Europäischen Wetterzentrum in Bologna.', ('Supercomputer', 'Offenbach und Bologna')),
        ('Das Modell ICON-D2 wird alle 3 Stunden neu berechnet und schaut 48 Stunden in die Zukunft. Jeder neue Lauf bekommt die neuesten Messwerte.', ('ICON-D2', 'alle 3 Stunden neu, 48 h voraus')),
        ('Ganz neu dabei ist die künstliche Intelligenz. Das europäische KI-Modell AIFS hat aus Jahrzehnten Wetterdaten gelernt. Es braucht laut ECMWF rund tausendmal weniger Energie für eine Vorhersage, ist aber noch gröber aufgelöst.', ('KI-Modell AIFS', 'rund 1000-mal weniger Energie')),
    ]),
    dict(titel='4. Chaos und der Schmetterling', szene='v_ensemble', teile=[
        ('Jetzt zum Schmetterling. Das Wetter ist ein chaotisches System. Schon winzige Messfehler wachsen mit jedem Rechenschritt, bis nach einigen Tagen ganz andere Ergebnisse herauskommen.', ('Chaos', 'kleine Fehler wachsen')),
        ('Man sagt: Ein Flügelschlag eines Schmetterlings kann irgendwann über einen Sturm entscheiden. Das ist natürlich bildlich gemeint, aber es zeigt das Problem sehr gut.', ('Schmetterlingseffekt', 'bildlich gemeint')),
        ('Deshalb rechnen die Wetterdienste nicht nur eine Vorhersage, sondern ganz viele, jeweils mit leicht veränderten Startwerten. Beim europäischen Modell sind es 51 Läufe. Das nennt man ein Ensemble.', ('Ensemble', '51 Läufe beim ECMWF')),
        ('Seht ihr, wie die Linien am Anfang eng beieinander liegen und dann auseinanderlaufen? Je weiter sie auseinandergehen, desto unsicherer ist die Vorhersage. Genau deshalb konnte zehn Tage vor Heiligabend noch niemand sagen, ob es weiße Weihnachten gibt.', ('Spaghetti-Grafik', 'je breiter, desto unsicherer')),
    ]),
    dict(titel='5. Vom Modell zu Max', szene='v_pipeline', teile=[
        ('Und wie kommt die Vorhersage jetzt zu uns nach Bad König? Wir nehmen nicht nur ein Modell, sondern mischen vier.', ('Unsere Mischung', 'vier Wettermodelle')),
        ('ICON-D2 vom Deutschen Wetterdienst zählt am meisten, dann das französische Modell AROME, dazu das europäische Modell und ICON-EU. Wie stark jedes Modell zählt, hängt davon ab, wie gut es in den letzten Wochen getroffen hat.', ('Gewichtung', 'wer gut trifft, zählt mehr')),
        ('Daraus entstehen Stunde für Stunde die Werte für Bad König und die Odenwald-Orte. Und daraus mache ich dann meine Videos, die Website und die Push-Nachrichten bei Unwetter.', ('Ergebnis', 'Website, Videos, Push')),
    ]),
    dict(titel='6. Max lernt dazu', szene='v_lernen', teile=[
        ('Jetzt kommt das Besondere: Jede Stunde vergleicht das System die Vorhersage mit dem, was unsere Station in Bad König wirklich misst.', ('Jede Stunde', 'Vorhersage gegen Messung')),
        ('Und dabei ist etwas Spannendes herausgekommen: In klaren Nächten sind die Modelle bei uns im Tal oft deutlich zu warm, im Schnitt um mehr als ein Grad. Kennt ihr den Grund? Genau, der Kaltluftsee aus unserem Mümlingtal-Video.', ('Klare Nächte', 'Modelle bei uns zu warm')),
        ('Das System hat das gelernt und korrigiert die Werte je nach Wetterlage: klar, wolkig oder windig. So wird die Vorhersage für Bad König genauer als jedes einzelne Modell allein.', ('Korrektur', 'je nach Wetterlage')),
    ]),
    dict(titel='7. Wie weit kann man schauen?', szene='v_reichweite', teile=[
        ('Wie weit kann man also in die Zukunft schauen? Für morgen und übermorgen sind die Vorhersagen heute sehr zuverlässig.', ('Tag 1 und 2', 'sehr zuverlässig')),
        ('Für Tag 3 bis 5 stimmt meist die große Richtung, bei Details wie der genauen Regenzeit kann es aber noch Überraschungen geben.', ('Tag 3 bis 5', 'die Richtung stimmt meist')),
        ('Ab etwa einer Woche sieht man nur noch einen Trend, also ob es eher wärmer oder kälter, nasser oder trockener wird. Und wer euch heute schon das Wetter in drei Wochen genau verspricht, der kann es nicht wissen.', ('Ab Tag 7', 'nur noch ein Trend')),
    ]),
    dict(titel='Fazit', szene='fazit', teile=[
        ('Fassen wir zusammen: Eine Wettervorhersage beginnt mit Millionen Messungen am Boden, in der Luft und aus dem All.', None),
        ('Supercomputer zerlegen die Atmosphäre in Kästchen und rechnen sie Schritt für Schritt in die Zukunft. Weil das Wetter chaotisch ist, rechnet man viele Varianten, und daraus erkennt man, wie sicher eine Vorhersage ist.', None),
        ('Und bei uns kommt noch dazu: Unsere Station in Bad König prüft jede Stunde nach und hilft so, die Vorhersage für den Odenwald immer besser zu machen.', None),
        ('Wenn euch das Video gefallen hat, lasst gern ein Like da und abonniert den Kanal. Und schreibt in die Kommentare: Welches Wetter-Thema soll ich als Nächstes erklären? Danke fürs Zuschauen, und bis zum nächsten Mal bei „Max erklärt“!', None),
    ]),
]


# ---------------------------------------------------------------- Hilfen
def sterne(d, t, a=1.0):
    for x, y, r, ph in STERNE:
        c = int((150 + 105 * (0.55 + 0.45 * math.sin(t * 1.7 + ph))) * a)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(c, c, min(255, c + 20)))


def nacht():
    if 'nacht' not in _C: _C['nacht'] = verlauf(W, H, NACHT_O, NACHT_U).convert('RGBA')
    return _C['nacht'].copy()


def ueberschrift(d, txt, sub=None):
    d.text((540, 92), txt, font=F(34), fill=WEISS, anchor='mm')
    if sub: d.text((540, 132), sub, font=F(21, False), fill=HELL, anchor='mm')


def sicht(t, a, dauer=0.6):
    return max(0.0, min(1.0, (t - a) / dauer))


def einblend(im, lay, a):
    if a <= 0: return
    if a < 1: lay.putalpha(lay.split()[3].point(lambda v: int(v * a)))
    im.alpha_composite(lay)


def ikon_ballon(d, x, y, s=1.0):
    d.ellipse([x - 26 * s, y - 34 * s, x + 26 * s, y + 18 * s], fill=(240, 240, 245))
    d.line([x, y + 18 * s, x, y + 55 * s], fill=HELL, width=2)
    d.rectangle([x - 7 * s, y + 55 * s, x + 7 * s, y + 68 * s], fill=(255, 140, 60))


def ikon_satellit(d, x, y, s=1.0):
    d.rectangle([x - 14 * s, y - 10 * s, x + 14 * s, y + 10 * s], fill=(220, 220, 230))
    for sx in (-1, 1):
        d.rectangle([x + sx * 18 * s, y - 8 * s, x + sx * 58 * s, y + 8 * s] if sx > 0 else [x - 58 * s, y - 8 * s, x - 18 * s, y + 8 * s], fill=(60, 110, 210), outline=(160, 190, 240))
    d.line([x, y - 10 * s, x, y - 24 * s], fill=HELL, width=2); d.ellipse([x - 4 * s, y - 28 * s, x + 4 * s, y - 20 * s], fill=GELB)


def ikon_rechner(d, x, y, s=1.0, t=0.0):
    for k in range(3):
        x0 = x - 54 * s + k * 38 * s
        d.rounded_rectangle([x0, y - 50 * s, x0 + 32 * s, y + 50 * s], radius=4, fill=(35, 45, 70), outline=(110, 130, 170))
        for j in range(8):
            an = math.sin(t * 7 + k * 3 + j * 1.7) > 0.2
            d.rectangle([x0 + 6 * s, y - 42 * s + j * 11 * s, x0 + 12 * s, y - 38 * s + j * 11 * s], fill=GRUEN if an else (40, 70, 50))
            d.line([x0 + 16 * s, y - 40 * s + j * 11 * s, x0 + 27 * s, y - 40 * s + j * 11 * s], fill=(90, 105, 140), width=1)


def schmetterling(d, x, y, s=1.0, t=0.0):
    f = 0.55 + 0.45 * abs(math.sin(t * 6))
    for sx in (-1, 1):
        d.ellipse([x + sx * 4 * s - (30 * f * s if sx < 0 else 0), y - 26 * s, x + sx * 4 * s + (30 * f * s if sx > 0 else 0), y + 2 * s], fill=ROSA)
        d.ellipse([x + sx * 4 * s - (22 * f * s if sx < 0 else 0), y, x + sx * 4 * s + (22 * f * s if sx > 0 else 0), y + 22 * s], fill=(200, 110, 230))
    d.rounded_rectangle([x - 3 * s, y - 22 * s, x + 3 * s, y + 22 * s], radius=3, fill=(40, 30, 40))


# ---------------------------------------------------------------- Globus (orthografisch)
KONT = T.KONT


def ortho(lo, la, lo0, la0, cx, cy, r):
    lo, la, lo0, la0 = map(math.radians, (lo, la, lo0, la0))
    cosc = math.sin(la0) * math.sin(la) + math.cos(la0) * math.cos(la) * math.cos(lo - lo0)
    x = r * math.cos(la) * math.sin(lo - lo0)
    y = r * (math.cos(la0) * math.sin(la) - math.sin(la0) * math.cos(la) * math.cos(lo - lo0))
    return cx + x, cy - y, cosc > 0


def globus(im, cx, cy, r, lo0, la0=35, punkte=0.0, t=0.0):
    gl = Image.new('RGBA', (W, H), (0, 0, 0, 0)); gd = ImageDraw.Draw(gl)
    gd.ellipse([cx - r - 30, cy - r - 30, cx + r + 30, cy + r + 30], fill=(80, 150, 255, 90))
    im.alpha_composite(gl.filter(ImageFilter.GaussianBlur(22)))
    d = ImageDraw.Draw(im)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(24, 70, 130))
    for name, pts in KONT.items():
        dicht = []
        for i in range(len(pts)):   # Kanten verdichten, damit die Kugel rund wirkt
            a, b = pts[i], pts[(i + 1) % len(pts)]
            for k in range(6): dicht.append((a[0] + (b[0] - a[0]) * k / 6, a[1] + (b[1] - a[1]) * k / 6))
        P = [ortho(lo, la, lo0, la0, cx, cy, r) for lo, la in dicht]
        if sum(1 for p in P if p[2]) < 3: continue
        Q = []
        for x, y, v in P:
            if v: Q.append((x, y))
            else:   # Punkte auf der Rückseite an den Rand drücken
                ang = math.atan2(y - cy, x - cx); Q.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        d.polygon(Q, fill=(80, 140, 95))
    if punkte > 0:   # Messpunkte
        rr = random.Random(9)
        for i in range(int(260 * punkte)):
            lo, la = rr.uniform(-180, 180), rr.uniform(-60, 72)
            x, y, v = ortho(lo, la, lo0, la0, cx, cy, r)
            if v:
                a = 0.5 + 0.5 * math.sin(t * 3 + i)
                d.ellipse([x - 2.5, y - 2.5, x + 2.5, y + 2.5], fill=(255, 230, 120) if i % 3 else (140, 220, 255))
    # Lichtkante
    sh = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
    sd.ellipse([cx - r + 30, cy - r + 20, cx + r + 60, cy + r + 50], fill=(0, 0, 20, 90))
    m = Image.new('L', (W, H), 0); ImageDraw.Draw(m).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    sh.putalpha(Image.composite(sh.split()[3], Image.new('L', (W, H), 0), m)); im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))


# ---------------------------------------------------------------- Relief Odenwald
def relief_ausschnitt(w, h):
    """Ausschnitt um Bad König (lon 8.86–9.14, lat 49.58–49.84) aus data/odenwald-relief.png auf w×h."""
    key = ('rel', w, h)
    if key in _C: return _C[key]
    r = Image.open(os.path.join(T.WV.ROOT, 'data', 'odenwald-relief.png')).convert('RGB')
    lo0, lo1, la0, la1 = 8.8, 9.18, 49.473, 49.857
    X = lambda lo: (lo - lo0) / (lo1 - lo0) * r.width
    Y = lambda la: (la1 - la) / (la1 - la0) * r.height
    box = (int(X(8.86)), int(Y(49.84)), int(X(9.14)), int(Y(49.58)))
    a = r.crop(box).resize((w, h), Image.LANCZOS)
    a = ImageEnhance.Color(ImageEnhance.Contrast(a).enhance(1.9)).enhance(1.5)
    km_px = w / ((9.14 - 8.86) * 72.0)   # 1° Länge ≈ 72 km bei 49,7° N
    _C[key] = (a, km_px, lambda lo, la: ((lo - 8.86) / 0.28 * w, (49.84 - la) / 0.26 * h))
    return _C[key]


def gerastert(img, km_px, km):
    z = max(1, int(round(km * km_px)))
    k = img.resize((max(1, img.width // z), max(1, img.height // z)), Image.BOX)
    return k.resize(img.size, Image.NEAREST), z


# ---------------------------------------------------------------- Szenen
def szene(name, t, p):
    if name == 'v_hook':
        im = nacht(); d = ImageDraw.Draw(im); sterne(d, t, 0.8)
        # Vorhersage-Karte wie auf dem Handy
        a = sicht(t, 0.2)
        k = Image.new('RGBA', (W, H), (0, 0, 0, 0)); kd = ImageDraw.Draw(k)
        kd.rounded_rectangle([390, 170, 690, 520], radius=34, fill=(245, 248, 255, 255), outline=(255, 255, 255), width=4)
        kd.text((540, 212), 'Bad König · Morgen', font=F(24), fill=(40, 50, 80), anchor='mm')
        wolke(kd, 540, 300, 46, (150, 165, 190))
        for i in range(6):
            xx = 500 + i * 16; yy = 335 + ((t * 90 + i * 23) % 40)
            kd.line([xx, yy, xx - 5, yy + 14], fill=(60, 120, 220), width=3)
        kd.text((540, 420), '7°', font=F(92), fill=(30, 40, 70), anchor='mm')
        kd.text((540, 488), 'Regen ab 14 Uhr', font=F(26), fill=(40, 90, 190), anchor='mm')
        einblend(im, k, a); d = ImageDraw.Draw(im)
        # die Reise: Symbole erscheinen im Takt der Sprache
        b = ab(1)
        if t > b + 3.0:
            ikon_ballon(d, 220, 230 - 10 * math.sin(t), 1.2); d.text((220, 330), 'Wetterballon', font=F(20), fill=WEISS, anchor='mm')
            d.text((220, 356), '30 km hoch', font=F(17, False), fill=HELL, anchor='mm'); pfeil(d, 290, 260, 380, 300, (140, 170, 220), 3, 12)
        if t > b + 5.0:
            ikon_satellit(d, 860, 200 + 6 * math.sin(t * 1.3), 1.1); d.text((860, 262), 'Satellit', font=F(20), fill=WEISS, anchor='mm')
            pfeil(d, 790, 230, 700, 280, (140, 170, 220), 3, 12)
        if t > b + 7.0:
            ikon_rechner(d, 220, 470, 1.0, t); d.text((220, 545), 'Supercomputer', font=F(20), fill=WEISS, anchor='mm')
            pfeil(d, 290, 450, 380, 420, (140, 170, 220), 3, 12)
        c = ab(2)
        if t > c + 0.3:
            schmetterling(d, 860, 430 + 8 * math.sin(t * 2), 1.4, t); d.text((860, 500), 'Schmetterling?', font=F(20), fill=ROSA, anchor='mm')
            pfeil(d, 800, 420, 700, 400, (220, 140, 200), 3, 12)
        if t > c + 3.0:
            al = int(255 * sicht(t, c + 3.0, 0.8))
            d.rounded_rectangle([250, 74, 830, 134], radius=16, fill=(60, 20, 30, al), outline=GELB + (al,), width=3)
            d.text((540, 104), 'Wie schaut man in die Zukunft?', font=F(32), fill=GELB + (al,), anchor='mm')
        return im.convert('RGB')

    if name == 'v_globus':
        im = nacht(); d = ImageDraw.Draw(im); sterne(d, t)
        globus(im, 540, 360, 230, -20 + t * 4, 30, punkte=min(1, t / 8), t=t)
        d = ImageDraw.Draw(im)
        if t > ab(1):
            for i, (n, c) in enumerate((('1  Messen', BLAU), ('2  Rechnen', GELB), ('3  Auswerten', GRUEN), ('+  Max lernt', ROSA))):
                if t > ab(1, 1.0 + i * 2.0):
                    y = 160 + i * 64
                    d.rounded_rectangle([40, y, 260, y + 50], radius=12, fill=(14, 24, 52), outline=c, width=3)
                    d.text((60, y + 25), n, font=F(24), fill=c, anchor='lm')
        return im.convert('RGB')

    if name == 'v_messen':
        im = nacht(); d = ImageDraw.Draw(im); sterne(d, t, 0.6)
        # Boden mit Landschaft
        d.rectangle([0, 470, 1040, H], fill=(28, 46, 40))
        d.polygon([(0, 470)] + [(x, 450 + 18 * math.sin(x / 90)) for x in range(0, 1041, 20)] + [(1040, 470)], fill=(34, 58, 46))
        ueberschrift(d, 'Messen: Wie ist das Wetter jetzt?')
        # Bodenstation (immer)
        sx = 150
        d.line([sx, 470, sx, 360], fill=HELL, width=4); d.rectangle([sx - 22, 352, sx + 22, 372], fill=(230, 230, 235))
        for k in range(3):
            an = t * 6 + k * 2.1
            d.line([sx, 345, sx + 22 * math.cos(an), 345 + 8 * math.sin(an)], fill=HELL, width=3)
        if t > ab(1): d.text((sx, 495), 'Bodenstation', font=F(19), fill=WEISS, anchor='mm')
        # Ballon steigt
        if t > ab(2):
            tb = t - ab(2); y = max(170, 440 - tb * 22)
            ikon_ballon(d, 370, y, 1.0 + (440 - y) / 600)
            d.line([300, 470, 300, 170], fill=(80, 100, 140), width=2)
            for hkm, yy in ((10, 380), (20, 275), (30, 170)):
                d.line([292, yy, 308, yy], fill=HELL, width=2); d.text((285, yy), '%d km' % hkm, font=F(16, False), fill=HELL, anchor='rm')
            if y <= 172:
                d.text((370, 150), 'platzt!', font=F(22), fill=GELB, anchor='mm')
            d.text((370, 495), 'Wetterballon', font=F(19), fill=WEISS, anchor='mm')
        if t > ab(3):
            # Satellit kreist, Radar dreht
            ikon_satellit(d, 620 + 60 * math.sin(t * 0.5), 190, 0.9); d.text((620, 250), 'Satellit', font=F(19), fill=WEISS, anchor='mm')
            rx, ry = 820, 420
            d.ellipse([rx - 110, ry - 110, rx + 110, ry + 110], outline=(60, 160, 90), width=2)
            d.ellipse([rx - 55, ry - 55, rx + 55, ry + 55], outline=(60, 160, 90), width=1)
            an = t * 2.2
            for k in range(14):
                a2 = an - k * 0.05
                d.line([rx, ry, rx + 110 * math.cos(a2), ry + 110 * math.sin(a2)], fill=(80, 230, 120, 255 - k * 17), width=3)
            for bx, by in ((790, 380), (860, 450), (840, 400)):
                d.ellipse([bx - 9, by - 7, bx + 9, by + 7], fill=(70, 140, 255))
            d.rectangle([rx - 10, ry - 4, rx + 10, ry + 30], fill=(220, 220, 230))
            d.text((rx, 555), 'Wetterradar', font=F(19), fill=WEISS, anchor='mm')
            # Flugzeug
            fx = (t * 80) % 1100 - 40
            d.polygon([(fx, 300), (fx - 40, 294), (fx - 40, 306)], fill=(230, 230, 240)); d.polygon([(fx - 18, 300), (fx - 30, 284), (fx - 26, 300)], fill=(200, 200, 215))
        return im.convert('RGB')

    if name == 'v_gitter':
        im = nacht(); d = ImageDraw.Draw(im)
        rel, kmpx, P = relief_ausschnitt(480, 400)
        x0, y0 = 300, 150
        if t < ab(1):   # Würfel-Schachbrett in 3D
            ueberschrift(d, 'Die Atmosphäre als Schachbrett', 'jedes Kästchen: Temperatur, Wind, Druck, Feuchte')
            for lag in range(4):
                for i in range(7):
                    for j in range(5):
                        bx = 270 + i * 70 + j * 26; by = 520 - lag * 75 - j * 18
                        f = 0.5 + 0.5 * math.sin(t * 2 + i * 0.7 + j + lag)
                        c = (int(60 + 80 * f), int(110 + 60 * (1 - f)), int(200 - 40 * f))
                        d.polygon([(bx, by), (bx + 62, by), (bx + 82, by - 16), (bx + 20, by - 16)], outline=c, fill=None)
                        d.line([bx, by, bx, by - 60], fill=c); d.line([bx + 62, by, bx + 62, by - 60], fill=c)
            return im.convert('RGB')
        km = 9 if t < ab(2) else 2.2
        if ab(2) <= t < ab(2, 1.2): km = 9 - (9 - 2.2) * sicht(t, ab(2), 1.2)
        bild, z = gerastert(rel, kmpx, km)
        im.paste(bild, (x0, y0))
        d = ImageDraw.Draw(im)
        for x in range(0, 480, z): d.line([x0 + x, y0, x0 + x, y0 + 400], fill=(0, 0, 0), width=1)
        for y in range(0, 400, z): d.line([x0, y0 + y, x0 + 480, y0 + y], fill=(0, 0, 0), width=1)
        bx, by = P(9.012, 49.743)
        d.ellipse([x0 + bx - 8, y0 + by - 8, x0 + bx + 8, y0 + by + 8], fill=(255, 60, 60), outline=WEISS, width=2)
        d.text((x0 + bx + 14, y0 + by), 'Bad König', font=F(18), fill=WEISS, anchor='lm', stroke_width=2, stroke_fill=(0, 0, 0))
        d.rectangle([x0 - 3, y0 - 3, x0 + 483, y0 + 403], outline=(150, 170, 210), width=3)
        mini = rel.resize((200, 167), Image.LANCZOS); im.paste(mini, (830, 300)); d = ImageDraw.Draw(im)
        d.rectangle([828, 298, 1031, 468], outline=WEISS, width=2); d.text((930, 485), 'Wirklichkeit', font=F(19), fill=WEISS, anchor='mm')
        mx_, my_ = 830 + bx * 200 / 480, 300 + by * 167 / 400; d.ellipse([mx_ - 5, my_ - 5, mx_ + 5, my_ + 5], fill=(255, 60, 60))
        lab = ('Modell ECMWF: Kästchen 9 km' if km > 5 else 'Modell ICON-D2: Kästchen rund 2 km')
        d.rounded_rectangle([x0, 90, x0 + 480, 136], radius=12, fill=(14, 24, 52), outline=GELB if km > 5 else GRUEN, width=3)
        d.text((x0 + 240, 113), lab, font=F(22), fill=GELB if km > 5 else GRUEN, anchor='mm')
        if t > ab(3):   # Rechenschritte als laufende Uhr
            st = int((t - ab(3)) * 4) % 49
            d.rounded_rectangle([850, 170, 1040, 250], radius=14, fill=(14, 24, 52), outline=WEISS, width=2)
            d.text((945, 195), 'Rechenschritt', font=F(17, False), fill=HELL, anchor='mm')
            d.text((945, 228), '+%d h' % st, font=F(30), fill=WEISS, anchor='mm')
        return im.convert('RGB')

    if name == 'v_rechner':
        im = nacht(); d = ImageDraw.Draw(im)
        if t < ab(2):
            ueberschrift(d, 'Supercomputer rechnen rund um die Uhr')
            for k in range(4):   # Reihe von Schränken
                ikon_rechner(d, 180 + k * 170, 330, 1.5 - k * 0.08, t + k)
            for i, (ort, sub) in enumerate((('Offenbach', 'Deutscher Wetterdienst'), ('Bologna', 'Europäisches Wetterzentrum'))):
                x = 290 + i * 480
                d.rounded_rectangle([x - 170, 440, x + 170, 510], radius=14, fill=(14, 24, 52), outline=BLAU, width=3)
                d.text((x, 462), ort, font=F(26), fill=WEISS, anchor='mm'); d.text((x, 492), sub, font=F(18, False), fill=HELL, anchor='mm')
            if t > ab(1):   # Uhr mit Läufen
                cx, cy, r = 920, 300, 70
                d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=WEISS, width=4)
                for h in range(0, 24, 3):
                    a = h / 24 * 2 * math.pi - math.pi / 2
                    d.ellipse([cx + r * 0.78 * math.cos(a) - 6, cy + r * 0.78 * math.sin(a) - 6, cx + r * 0.78 * math.cos(a) + 6, cy + r * 0.78 * math.sin(a) + 6], fill=GRUEN)
                a = (t * 0.5) % (2 * math.pi) - math.pi / 2
                d.line([cx, cy, cx + r * 0.7 * math.cos(a), cy + r * 0.7 * math.sin(a)], fill=GELB, width=4)
                d.text((cx, cy + r + 20), 'alle 3 Stunden neu', font=F(18), fill=GRUEN, anchor='mm')
            return im.convert('RGB')
        ueberschrift(d, 'Neu: Wettermodelle mit künstlicher Intelligenz')
        # neuronales Netz
        schichten = [5, 7, 7, 4]
        pos = [[(250 + i * 180, 190 + j * (300 / (n - 1))) for j in range(n)] for i, n in enumerate(schichten)]
        for i in range(len(pos) - 1):
            for a in pos[i]:
                for b in pos[i + 1]:
                    f = 0.5 + 0.5 * math.sin(t * 3 + a[1] / 40 + b[1] / 50 + i)
                    d.line([a, b], fill=(int(60 + 120 * f), int(80 + 90 * f), 200), width=1)
        for col in pos:
            for x, y in col: d.ellipse([x - 12, y - 12, x + 12, y + 12], fill=(30, 50, 90), outline=BLAU, width=3)
        if t > ab(2, 3.0):
            d.rounded_rectangle([270, 520, 790, 580], radius=14, fill=(14, 24, 52), outline=GRUEN, width=3)
            d.text((530, 550), 'rund 1000-mal weniger Energie', font=F(26), fill=GRUEN, anchor='mm')
        return im.convert('RGB')

    if name == 'v_ensemble':
        im = nacht(); d = ImageDraw.Draw(im)
        if t < ab(2):   # Schmetterling und wachsende Abweichung
            ueberschrift(d, 'Kleine Ursache – große Wirkung')
            schmetterling(d, 200, 330, 2.0, t)
            for k in range(1, 7):   # sich ausbreitende Wellen
                rr = ((t * 50 + k * 60) % 380)
                d.ellipse([200 - rr, 330 - rr * 0.6, 200 + rr, 330 + rr * 0.6], outline=(255, 130, 190, max(0, 200 - int(rr / 2))), width=3)
            if t > ab(1, 2):
                wolke(d, 820, 260, 60, (120, 130, 150))
                for i in range(4):
                    xx = 790 + i * 22; d.line([xx, 300, xx - 14, 340], fill=GELB, width=4)
                d.text((820, 380), 'Sturm?', font=F(28), fill=GELB, anchor='mm')
            return im.convert('RGB')
        ueberschrift(d, 'Ensemble: viele Läufe statt einer Vorhersage', 'Temperatur für Bad König, Tag 1 bis 10 (Beispiel)')
        gx0, gx1, gy0, gy1 = 130, 960, 170, 520
        for tag in range(1, 11):
            x = gx0 + (tag - 1) / 9 * (gx1 - gx0)
            d.line([x, gy0, x, gy1], fill=(40, 52, 88), width=1); d.text((x, gy1 + 18), 'Tag %d' % tag, font=F(15, False), fill=HELL, anchor='mm')
        d.line([gx0, gy1, gx1, gy1], fill=(120, 140, 180), width=2)
        n = min(51, int(1 + (t - ab(2)) * 8))
        fort = min(1.0, (t - ab(2)) / 6)
        rr = random.Random(51)
        for m in range(n):
            y = 0.0; pts = []; v = rr.gauss(0, 1)
            for s in range(0, 91):
                tag = s / 10
                if tag / 9 > fort: break
                y += rr.gauss(0, 0.07 + 0.05 * tag) + v * 0.004 * tag
                pts.append((gx0 + tag / 9 * (gx1 - gx0), (gy0 + gy1) / 2 - (y + 0.6 * math.sin(tag * 0.8)) * 22))
            if len(pts) > 1:
                c = (90, 170, 255) if m else (255, 255, 255)
                d.line(pts, fill=c, width=1 if m else 3)
        if t > ab(3, 3):
            d.text((gx0 + 60, gy0 + 20), 'eng = sicher', font=F(22), fill=GRUEN, anchor='lm')
            d.text((gx1 - 10, gy0 + 20), 'breit = unsicher', font=F(22), fill=GELB, anchor='rm')
        d.text((gx1, gy1 + 44), '51 Läufe', font=F(19), fill=HELL, anchor='rm')
        return im.convert('RGB')

    if name == 'v_pipeline':
        im = nacht(); d = ImageDraw.Draw(im)
        ueberschrift(d, 'So entsteht die Vorhersage für Bad König')
        modelle = [('ICON-D2', 'Deutscher Wetterdienst', 40, GRUEN), ('AROME', 'Météo-France', 30, BLAU), ('ECMWF', 'Europa', 15, GELB), ('ICON-EU', 'Deutscher Wetterdienst', 15, (180, 160, 255))]
        for i, (n, q, g, c) in enumerate(modelle):
            if t < ab(0, 1.5 + i * 0.8): continue
            y = 170 + i * 92
            d.rounded_rectangle([40, y, 330, y + 76], radius=14, fill=(14, 24, 52), outline=c, width=3)
            d.text((60, y + 26), n, font=F(26), fill=c, anchor='lm'); d.text((60, y + 54), q, font=F(16, False), fill=HELL, anchor='lm')
            if t > ab(1):
                d.text((315, y + 38), '%d %%' % g, font=F(26), fill=WEISS, anchor='rm')
            pfeil(d, 335, y + 38, 450, 330, (110, 130, 170), 3, 12)
        # Mischer
        d.ellipse([450, 260, 590, 400], fill=(30, 46, 86), outline=WEISS, width=3)
        a = t * 1.5
        for k in range(3):
            an = a + k * 2.09
            d.line([520, 330, 520 + 55 * math.cos(an), 330 + 55 * math.sin(an)], fill=GELB, width=5)
        d.text((520, 425), 'Mischung', font=F(20), fill=WEISS, anchor='mm')
        if t > ab(1, 4):
            d.text((520, 455), 'nach Trefferquote', font=F(17, False), fill=HELL, anchor='mm')
        if t > ab(2):
            pfeil(d, 595, 330, 680, 330, WEISS, 4, 16)
            ausg = [('Website', 'Stunde für Stunde'), ('Max-Videos', 'morgens und abends'), ('Push', 'bei Unwetter')]
            for i, (n, s) in enumerate(ausg):
                if t < ab(2, 1 + i * 1.2): continue
                y = 200 + i * 100
                d.rounded_rectangle([690, y, 1010, y + 76], radius=14, fill=(14, 24, 52), outline=GRUEN, width=3)
                d.text((850, y + 26), n, font=F(24), fill=WEISS, anchor='mm'); d.text((850, y + 54), s, font=F(16, False), fill=HELL, anchor='mm')
        return im.convert('RGB')

    if name == 'v_lernen':
        im = nacht(); d = ImageDraw.Draw(im)
        if t < ab(1):   # Vergleich Vorhersage gegen Messung
            ueberschrift(d, 'Jede Stunde: Vorhersage gegen Messung')
            for i, (n, c) in enumerate((('Vorhersage', GELB), ('Messung Bad König', BLAU))):
                d.rounded_rectangle([200 + i * 360, 220, 480 + i * 360, 400], radius=20, fill=(14, 24, 52), outline=c, width=4)
                d.text((340 + i * 360, 260), n, font=F(24), fill=c, anchor='mm')
                v = 3.4 if i == 0 else 2.1
                d.text((340 + i * 360, 340), ('%.1f °C' % v).replace('.', ','), font=F(56), fill=WEISS, anchor='mm')
            d.text((520, 310), '≠', font=F(64), fill=WEISS, anchor='mm')
            if t > ab(0, 3):
                d.text((520, 460), 'Unterschied wird gespeichert', font=F(26), fill=GRUEN, anchor='mm')
            return im.convert('RGB')
        ueberschrift(d, 'Wie stark lagen die Modelle in Bad König daneben?', 'mittlere Abweichung in klaren Nächten (eigene Auswertung, Herbst 2026)')
        werte = [('ICON-D2', 1.47), ('ICON-EU', 2.30), ('ECMWF', 2.26), ('AROME', 2.09)]
        for i, (n, v) in enumerate(werte):
            y = 200 + i * 78
            f = sicht(t, ab(1, 2 + i * 0.6), 1.0)
            d.text((300, y + 24), n, font=F(24), fill=WEISS, anchor='rm')
            d.rounded_rectangle([320, y, 320 + v / 2.5 * 520 * f, y + 48], radius=10, fill=(255, 150, 70))
            if f > 0.8: d.text((330 + v / 2.5 * 520, y + 24), ('%.1f Grad zu warm' % v).replace('.', ','), font=F(22), fill=WARM, anchor='lm')
        if t > ab(2):
            d.rounded_rectangle([200, 496, 880, 550], radius=14, fill=(14, 24, 52), outline=GRUEN, width=3)
            d.text((540, 523), 'Korrektur je nach Wetterlage: klar · wolkig · windig', font=F(23), fill=GRUEN, anchor='mm')
        return im.convert('RGB')

    if name == 'v_reichweite':
        im = nacht(); d = ImageDraw.Draw(im)
        ueberschrift(d, 'Wie weit kann man in die Zukunft schauen?')
        stufen = [('Tag 1–2', 'sehr zuverlässig', GRUEN, 1.0, 0), ('Tag 3–5', 'die Richtung stimmt meist', GELB, 0.7, 1), ('ab Tag 7', 'nur noch ein Trend', (255, 140, 90), 0.4, 2), ('3 Wochen', 'genau? unmöglich', (200, 90, 90), 0.12, 2)]
        for i, (n, s, c, q, teil) in enumerate(stufen):
            if t < ab(teil, 0.5 + (2.5 if i == 3 else 0)): continue
            y = 180 + i * 92
            d.rounded_rectangle([140, y, 940, y + 76], radius=16, fill=(14, 24, 52), outline=c, width=3)
            d.text((170, y + 38), n, font=F(28), fill=c, anchor='lm')
            d.text((380, y + 38), s, font=F(24), fill=WEISS, anchor='lm')
            for k in range(5):
                an = k < round(q * 5)
                d.ellipse([740 + k * 38, y + 22, 770 + k * 38, y + 52], fill=c if an else (40, 52, 88))
        return im.convert('RGB')

    if name == 'fazit':
        if 'fz' not in _C:
            try:
                b = Image.open(os.path.join(T.WV.ROOT, 'video', 'hintergruende', 'limesturm-vielbrunn.jpg')).convert('RGB')
                sc = max(W / b.width, H / b.height); b = b.resize((int(b.width * sc) + 1, int(b.height * sc) + 1), Image.LANCZOS)
                b = b.crop(((b.width - W) // 2, (b.height - H) // 2, (b.width - W) // 2 + W, (b.height - H) // 2 + H)).convert('RGBA')
                b.alpha_composite(Image.new('RGBA', (W, H), (10, 15, 30, 90))); _C['fz'] = b.convert('RGB')
            except Exception as e:
                print('Fazit-Bild nicht geladen:', e); _C['fz'] = verlauf(W, H, NACHT_O, NACHT_U)
        return _C['fz'].copy()
    return verlauf(W, H, NACHT_O, NACHT_U)


T.szene_bild = szene


def vorschaubild():
    """YouTube-Vorschaubild: große Frage, Globus mit Messpunkten, Ensemble-Fächer, Max im Sakko."""
    im = nacht(); d = ImageDraw.Draw(im); sterne(d, 1.0)
    globus(im, 330, 470, 250, -10, 35, punkte=1.0, t=1.0)
    d = ImageDraw.Draw(im)
    rr = random.Random(3)
    for m in range(30):   # Fächer der Läufe
        y = 0.0; pts = []
        for s in range(0, 61):
            tag = s / 6; y += rr.gauss(0, 0.12 + 0.1 * tag)
            pts.append((560 + s * 7, 330 - y * 14))
        d.line(pts, fill=(255, 210, 90) if m % 5 == 0 else (120, 190, 255), width=2)
    def txt(xy, t_, size, fill):
        d.text(xy, t_, font=F(size), fill=fill, anchor='lm', stroke_width=max(4, size // 12), stroke_fill=(0, 0, 0))
    txt((40, 75), 'WIE ENTSTEHT', 78, (255, 255, 255))
    txt((40, 170), 'DIE VORHERSAGE?', 78, GELB)
    d.rounded_rectangle([540, 470, 930, 560], radius=18, fill=(14, 24, 52), outline=GELB, width=5)
    d.text((735, 515), 'Tag 1 ≠ Tag 10', font=F(42), fill=GELB, anchor='mm')
    try:
        f = T.WV.MaxFigur('normal', None, bool(T.WV.PULLI[0]), 0.9)
        mx = f.bild(pose=T.WV.POSEN['zeigt'], ausdruck='staunen')
        im.alpha_composite(mx, (W - mx.width + 30, H - mx.height + 120))
    except Exception as e:
        print('Max im Vorschaubild fehlt:', e)
    return im


T.THUMB = vorschaubild

if __name__ == '__main__':
    T.main()

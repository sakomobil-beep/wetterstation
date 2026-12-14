#!/usr/bin/env python3
"""Themenvideo „Max erklärt: Warum ist es im Mümlingtal nachts so kalt?“ (Querformat 1280×720, ca. 9 Minuten) – 14.12.2026.
Nur für YouTube (kein Autopost). Max leger (Softshell mit Weste, Look 'kuehl', nicht weihnachtlich), aktuelle Max-Animation,
gleiche Stimme und Sprechgeschwindigkeit wie in den Wettervideos, ruhige Hintergrundmusik (Calm Acoustic Nature).
Eigene Grafiken; Messwerte aus data/odenwald-archiv (Nacht zum 24.11.2026) und data/archiv/tage-2026.json (Station IBADKN33).
Ausgabe: fb/thema-muemlingtal.mp4 + fb/thema-muemlingtal.json
Layout-Regel: Inhalte der Szenen oben/mittig (y 70–440) bzw. rechts davon; unten links (Karten) und unten rechts (Max) bleiben frei."""
import os, sys, math, random
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import themen_video as T
from themen_video import W, H, F, verlauf, pfeil, GELB, ROT

T.STAND = 'Stand: Dezember 2026'
T.ZIEL = 'thema-muemlingtal'
T.LOOK = 'normal'         # ohne Mütze (Frisur sichtbar)
T.OUTFIT_STUDIO = 'sakko' # dunkelblaues Sakko mit weißem Hemd und oranger Krawatte (Kingman, 14.12.2026)
T.TITEL_NACH = 1          # spannender Einstieg: erst das Rätsel, dann die Titelkarte
T.OHNE_EINBLENDUNG = (0,)
T.KARTEN_MAX = 1          # nur eine Karte, damit nichts die Grafiken überdeckt
T.GERAEUSCH = ((0, 1, 4), 0.05)   # leiser Nachtwind unter Einstieg, Begrüßung und „Kaltluft fließt bergab“
T.MARKEN = {'Warum ist es im Mümlingtal nachts so kalt?': 'Das Rätsel'}
T.NEU_MAX = True
T.RATE = '+2%'            # wie in den Wettervideos
T.MUSIK = os.path.join(T.WV.ROOT, 'video', 'musik', 'hintergrund.mp3')   # „Calm Acoustic Nature Music“ (Pixabay)
T.MUSIK_VOL = 0.025      # Kingman 14.12.2026: 2,5 % (unter dem Nachtwind fast ganz aus)
T.TITEL = 'Max erklärt: Warum ist es im Mümlingtal nachts so kalt?'
T.KARTE_TITEL = ('Warum ist es im Mümlingtal nachts so kalt?', 'Max erklärt · Kaltluftsee, Inversion und Talnebel im Odenwald')
T.LINK = 'wetter-badkoenig.de'
T.INTRO = ('Morgens Scheiben kratzen in Bad König – und oben auf den Höhen ist es wärmer? Max erklärt, warum sich in klaren Nächten '
           'ein Kaltluftsee im Mümlingtal bildet, was eine Inversion ist und was das für Frost, Glätte und Nebel bedeutet – '
           'mit echten Messwerten unserer Wetterstation in Bad König und den Odenwald-Orten.')
T.TAGS = '#Odenwald #BadKönig #Mümlingtal #Kaltluftsee #Inversion #Frost #Wetter #MaxErklärt'
T.QUELLEN = ('Quellen: eigene Messwerte Station Bad König (IBADKN33) · Odenwald-Stationen (DWD 03284 Michelstadt, DWD 00330 Oberzent-Beerfelden, '
             'IMOSSA13 Mossautal) · Deutscher Wetterdienst (Wetterlexikon) · wetter-badkoenig.de')
T.STATISCH = ('fazit',)

# Echte Werte: Nacht 23./24.11.2026 (data/odenwald-archiv/2026-11.json), Stundenwerte 16 Uhr bis 12 Uhr
STUNDEN = ['16', '18', '20', '22', '0', '2', '4', '6', '8', '10', '12']
KURVEN = [('Bad König', 184, (120, 200, 255), [0.2, -2.5, -4.2, -5.5, -6.2, -7.0, -7.4, -7.9, -8.0, -5.1, -0.4]),
          ('Michelstadt', 208, (150, 160, 255), [2.8, -2.5, -4.0, -5.4, -6.2, -7.3, -7.6, -8.4, -8.4, -4.2, 0.7]),
          ('Mossautal', 315, (120, 230, 190), [-1.2, -2.9, -4.1, -5.6, -6.2, -7.0, -7.6, -8.0, -7.8, -4.2, 2.6]),
          ('Oberzent', 430, (255, 190, 90), [-0.9, -2.6, -3.1, -2.7, -3.8, -4.2, -3.9, -3.6, -4.0, -0.8, 1.9])]

# Kältekarte: Mümlingtal schematisch (Süden unten), ca. 13 Pixel pro Kilometer
def FLUSS(y):   # x-Lage der Mümling in Abhängigkeit von y (Beerfelden unten, Bad König oben)
    return 520 + 25 * math.sin((y - 140) / 70) - (y - 300) * 0.06
ORTE = {'Bad König': (FLUSS(185) + 8, 185), 'Michelstadt': (FLUSS(282) + 6, 282), 'Mossautal': (FLUSS(312) - 120, 312), 'Oberzent': (FLUSS(430) + 150, 430)}

T.KAPITEL = [
    dict(titel='Warum ist es im Mümlingtal nachts so kalt?', szene='n_hook', teile=[
        ('Minus 7,9 Grad. Das hat unsere Wetterstation in Bad König an einem Novembermorgen gemessen.', None),
        ('Und jetzt passt auf: Oben in Beerfelden, 250 Meter höher, waren es zur selben Zeit nur minus 3,6 Grad.', None),
        ('Oben wärmer als unten? Eigentlich unmöglich. Und trotzdem passiert genau das bei uns im Odenwald jeden Winter. Heute lösen wir das Rätsel.', None),
    ]),
    dict(titel='Warum ist es im Mümlingtal nachts so kalt?', szene='n_nacht', teile=[
        ('Hallo und herzlich willkommen zu einer neuen Folge von „Max erklärt“. Ihr kennt das bestimmt: Morgens steht ihr in Bad König am Auto und kratzt die Scheiben frei.', ('Das Rätsel', 'unten Eis, oben frei')),
        ('Und wer oben in Beerfelden oder Vielbrunn wohnt, fährt ganz entspannt los. Dabei lernt man schon in der Schule: Je höher, desto kälter.', None),
        ('Warum ist es bei uns im Tal nachts trotzdem oft am kältesten? Das schauen wir uns jetzt Schritt für Schritt an, mit echten Messwerten aus dem Odenwald.', None),
    ]),
    dict(titel='1. Eine Nacht im November', szene='n_raetsel', teile=[
        ('Schauen wir uns eine ganz konkrete Nacht an: die Nacht zum 24. November 2026. Der Himmel war sternenklar, es war fast windstill.', ('24. November 2026', 'sternenklar und windstill')),
        ('Morgens um 6 Uhr zeigte unsere Station in Bad König, auf 184 Metern Höhe, minus 7,9 Grad. In Michelstadt, ebenfalls unten im Tal, waren es sogar minus 8,4 Grad.', ('Im Tal um 6 Uhr', 'Bad König −7,9 °C')),
        ('Und jetzt kommt es: Oben in Oberzent-Beerfelden, auf rund 430 Metern, waren es nur minus 3,6 Grad. Das ist mehr als 4 Grad wärmer als bei uns im Tal.', ('Auf der Höhe', 'Oberzent −3,6 °C')),
        ('Normalerweise müsste es dort oben rund anderthalb Grad kälter sein als in Bad König. Denn pro 100 Meter Höhe wird es im Schnitt etwa 0,65 Grad kühler. In dieser Nacht war es aber genau umgekehrt.', ('Normal wären', '−0,65 Grad pro 100 m')),
    ]),
    dict(titel='2. Der Boden strahlt seine Wärme ab', szene='n_strahlung', teile=[
        ('Um das zu verstehen, fangen wir ganz unten an: beim Boden. Tagsüber wärmt die Sonne den Boden auf. Nachts gibt er diese Wärme wieder ab, und zwar als unsichtbare Wärmestrahlung nach oben.', ('Wärmestrahlung', 'der Boden gibt Wärme ab')),
        ('Bei einer klaren Nacht geht diese Wärme fast ungebremst ins Weltall. Der Boden kühlt dann sehr schnell aus, und mit ihm die Luft direkt darüber.', ('Klare Nacht', 'Wärme geht ins All')),
        ('Ganz anders ist es, wenn Wolken am Himmel sind. Die Wolken wirken wie eine Bettdecke. Sie schicken einen Teil der Wärme wieder zurück zum Boden. Deshalb sind bewölkte Nächte im Winter meist milder.', ('Wolken', 'wirken wie eine Bettdecke')),
        ('Dazu kommt der Wind. Weht er, wird die Luft ständig durchmischt, und die kalte Luft am Boden kann sich nicht sammeln. Bleibt es windstill, bleibt die Kälte unten liegen.', ('Wind', 'mischt die Luft durch')),
    ]),
    dict(titel='3. Kaltluft fließt bergab', szene='n_fluss', teile=[
        ('Und jetzt kommt das Besondere an unserem Mümlingtal. Kalte Luft ist schwerer als warme Luft. Sie verhält sich ein bisschen wie Wasser.', ('Kaltluft', 'ist schwerer als warme Luft')),
        ('Auf den Wiesen und Feldern an den Hängen kühlt die Luft in klaren Nächten stark ab. Dann fängt sie an, langsam die Hänge hinunterzufließen, ganz leise, wie ein unsichtbarer Bach.', ('Hangabwind', 'Kaltluft fließt die Hänge hinab')),
        ('Unten im Tal sammelt sich diese kalte Luft. Sie kann nicht weg, denn das Tal ist rundherum von Bergen umgeben. Stunde für Stunde wird der Kaltluftsee tiefer.', ('Kaltluftsee', 'die Kälte sammelt sich im Tal')),
        ('Bei uns kommt noch dazu: Auch aus den vielen Seitentälern, aus Richtung Kimbach, Zell oder Etzen-Gesäß, fließt kalte Luft nach. Bad König liegt mitten in so einem Sammelbecken.', ('Seitentäler', 'liefern zusätzliche Kaltluft')),
    ]),
    dict(titel='4. Die Inversion', szene='n_inversion', teile=[
        ('Was dabei entsteht, nennen die Meteorologen eine Inversion. Das heißt übersetzt: Umkehrung.', ('Inversion', 'Umkehrung der Temperatur')),
        ('Normalerweise nimmt die Temperatur mit der Höhe ab. Das seht ihr links: Oben auf 430 Metern wären es dann etwa minus 9,5 Grad. Rechts seht ihr unsere Nacht: Unten ist es am kältesten, und oben auf der Höhe war es fast 4 Grad wärmer.', ('Normal', 'oben kälter als unten')),
        ('An den Hängen liegt dann oft eine wärmere Zone. Die Fachleute nennen das die warme Hangzone. Nicht ohne Grund stehen viele Obstbäume und früher auch die Weinberge an den Hängen und nicht unten im Tal.', ('Warme Hangzone', 'Obst und Wein am Hang')),
        ('Morgens, wenn die Sonne den Boden wieder erwärmt, löst sich die Inversion auf. Die Luft wird durchmischt, und plötzlich steigt die Temperatur im Tal ganz schnell an.', ('Am Morgen', 'die Sonne löst die Inversion auf')),
    ]),
    dict(titel='5. Was die Stationen gemessen haben', szene='n_karte', teile=[
        ('Schauen wir uns das jetzt an echten Messwerten an. Zuerst im Zeitraffer: die Nacht zum 24. November, von 18 Uhr abends bis 6 Uhr morgens.', ('Zeitraffer', '18 Uhr bis 6 Uhr')),
        ('Achtet auf die Farben. Die Orte unten im Tal, Bad König, Michelstadt und Mossautal, werden Stunde für Stunde blauer. Nur Oberzent oben auf der Höhe bleibt deutlich wärmer.', ('Kältekarte', 'das Tal füllt sich mit Kaltluft')),
    ]),
    dict(titel='5. Was die Stationen gemessen haben', szene='n_messung', teile=[
        ('Und so sieht das als Kurve aus, für die ganze Nacht von 16 Uhr nachmittags bis 12 Uhr mittags.', ('Messwerte', 'vier Stationen im Odenwald')),
        ('Am Nachmittag liegen alle Orte noch eng beieinander. Doch sobald die Sonne weg ist, rutschen die Talorte nach unten: Bad König, Michelstadt und auch Mossautal fallen Stunde für Stunde weiter.', ('Am Abend', 'die Talorte kühlen schneller ab')),
        ('Oberzent oben auf der Höhe bleibt dagegen die ganze Nacht bei etwa minus 3 bis minus 4 Grad stehen. Dort oben liegt die Station schon über dem Kaltluftsee.', ('Oberzent', 'bleibt über dem Kaltluftsee')),
        ('Und dann der Morgen: Zwischen 8 und 12 Uhr steigt die Temperatur in Bad König um fast 8 Grad. Die Sonne hat den Kaltluftsee aufgelöst.', ('8 bis 12 Uhr', '+7,6 Grad in Bad König')),
    ]),
    dict(titel='6. Was das für uns bedeutet', szene='n_folgen', teile=[
        ('Was bedeutet das alles für uns im Alltag? Ziemlich viel.', None),
        ('Erstens: Frost und Glätte. Im Tal friert es oft, wenn es auf den Höhen noch gerade so über null ist. Unsere Station in Bad König hatte dieses Jahr schon 77 Frostnächte.', ('Frost', '77 Frostnächte in Bad König')),
        ('Zweitens: Nebel. Wenn die feuchte Luft im Kaltluftsee weiter abkühlt, entsteht Talnebel. Dann liegt das Mümlingtal morgens unter einer weißen Decke, und auf den Höhen scheint schon die Sonne.', ('Talnebel', 'unten grau, oben Sonne')),
        ('Drittens: Spätfrost im Frühling. Wenn die Obstbäume schon blühen, kann eine einzige klare Nacht im Tal die Blüten erfrieren lassen.', ('Spätfrost', 'Gefahr für die Blüten')),
        ('Und es gibt auch eine gute Seite: Im Sommer bringt uns die Kaltluft angenehm kühle Nächte. Im Hitzesommer 2026 hatten wir in Bad König nur eine einzige Tropennacht. Und am 14. August lagen zwischen Nacht und Nachmittag sogar 25 Grad: von 11,2 auf 36,7 Grad.', ('Sommer', 'nur 1 Tropennacht · 25 Grad Spanne')),
    ]),
    dict(titel='7. Wann es besonders kalt wird', szene='n_wann', teile=[
        ('Wann wird es im Tal also besonders kalt? Es gibt fünf Zutaten.', None),
        ('Ein klarer Himmel, damit die Wärme ins All entweichen kann. Kaum Wind, damit die kalte Luft liegen bleibt. Und eine lange Nacht, deshalb passiert das im Herbst und Winter am stärksten.', ('Die Zutaten', 'klar · windstill · lange Nacht')),
        ('Dazu trockene Luft, denn feuchte Luft bremst die Abkühlung. Und wenn Schnee liegt, wird es noch extremer, weil Schnee die Wärme besonders gut abstrahlt.', ('Noch dazu', 'trockene Luft · Schnee')),
        ('Genau darauf achtet übrigens auch unsere Vorhersage. Bei klaren, windstillen Nächten rechnet sie für die Talorte tiefere Werte. Das seht ihr auch auf unserer Glätte-Karte für die Gemeinden auf wetter badkoenig punkt de.', ('Unsere Vorhersage', 'rechnet den Kaltluftsee mit ein')),
    ]),
    dict(titel='Fazit', szene='fazit', teile=[
        ('Fassen wir zusammen: In klaren, windstillen Nächten strahlt der Boden seine Wärme ins All ab. Die kalte, schwere Luft fließt die Hänge hinunter und sammelt sich im Mümlingtal zu einem Kaltluftsee.', None),
        ('So entsteht eine Inversion: Unten in Bad König ist es kälter als oben auf den Höhen. In der Nacht zum 24. November waren es über 4 Grad Unterschied.', None),
        ('Das bringt uns Frost, Glätte und Talnebel, aber im Sommer auch angenehm kühle Nächte.', None),
        ('Wenn euch das Video gefallen hat, lasst gern ein Like da und abonniert den Kanal, damit ihr keine Folge verpasst. Und schreibt in die Kommentare: Wo im Odenwald wohnt ihr, eher im Tal oder auf der Höhe? Danke fürs Zuschauen, und bis zum nächsten Mal bei „Max erklärt“!', None),
    ]),
]

# ---------------------------------------------------------------- Farben und Hilfen
NACHT_O, NACHT_U = (6, 10, 30), (24, 34, 70)
WEISS = (255, 255, 255)
HELL = (200, 215, 235)
KALT = (90, 170, 255)
WARM = (255, 170, 80)
_C = {}
rnd = random.Random(24)
STERNE = [(rnd.uniform(0, 1040), rnd.uniform(60, 330), rnd.uniform(0.6, 2.2), rnd.uniform(0, 6.3)) for _ in range(170)]
_ROOT = T.WV.ROOT


def huegel(pts_y, x0=0, x1=1040, n=60):
    return [(x0 + (x1 - x0) * i / n, pts_y(i / n)) for i in range(n + 1)]


def himmel():
    if 'himmel' in _C: return _C['himmel'].copy()
    im = verlauf(W, H, NACHT_O, NACHT_U).convert('RGBA')
    gl = Image.new('RGBA', (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(gl)
    g.ellipse([800 - 90, 120 - 90, 800 + 90, 120 + 90], fill=(200, 215, 255, 60))     # Mondhof
    gl = gl.filter(ImageFilter.GaussianBlur(28)); im.alpha_composite(gl)
    d = ImageDraw.Draw(im)
    d.ellipse([772, 92, 828, 148], fill=(240, 240, 225))
    d.ellipse([786, 100, 840, 150], fill=NACHT_O + (0,))                               # Sichel-Schatten
    d.ellipse([786, 100, 840, 150], fill=(10, 16, 40))
    _C['himmel'] = im
    return im.copy()


def sterne(d, t):
    for x, y, r, ph in STERNE:
        a = 0.55 + 0.45 * math.sin(t * 1.7 + ph)
        c = int(150 + 105 * a)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(c, c, min(255, c + 20)))


def talform(x):
    """Höhe (y in Pixel) der vorderen Hänge an der Stelle x; Talgrund bei x≈560 (links von Max)."""
    u = (x - 560) / (560 if x < 560 else 720)
    return 300 + 210 * (1 - min(1, abs(u)) ** 1.6) + 10 * math.sin(x / 45)


def landschaft():
    """Querschnitt Mümlingtal über die ganze Breite: (hintere Höhen, vordere Hänge) als zwei Ebenen, zwischengespeichert."""
    if 'land' in _C: return _C['land']
    hi = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(hi)
    hinten = [(x, 330 + 40 * math.sin(x / 150) + 25 * math.sin(x / 61)) for x in range(0, W + 1, 16)]
    d.polygon(hinten + [(W, H), (0, H)], fill=(28, 40, 70))
    vo = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(vo)
    vorn = [(x, talform(x)) for x in range(0, W + 1, 8)]
    d.polygon(vorn + [(W, H), (0, H)], fill=(18, 30, 45))
    for x in range(20, W, 34):            # Wald auf den Hängen
        y = talform(x)
        if y < 470:
            d.polygon([(x, y - 22), (x - 9, y + 2), (x + 9, y + 2)], fill=(14, 40, 34))
    _C['land'] = (hi, vo)
    return _C['land']


def thermo_pin(d, x, y, txt, col, sub=None):
    d.rounded_rectangle([x - 62, y - 38, x + 62, y + (18 if sub else 2)], radius=10, fill=(12, 20, 40), outline=col, width=3)
    d.text((x, y - 18), txt, font=F(24), fill=col, anchor='mm')
    if sub: d.text((x, y + 4), sub, font=F(15, False), fill=HELL, anchor='mm')
    d.line([x, y + (18 if sub else 2), x, y + 30], fill=col, width=3)
    d.ellipse([x - 5, y + 27, x + 5, y + 37], fill=col)


def ueberschrift(d, txt, sub=None):
    d.text((560, 92), txt, font=F(34), fill=WEISS, anchor='mm')
    if sub: d.text((560, 132), sub, font=F(21, False), fill=HELL, anchor='mm')


def kachel(d, x, y, w, h, gross, klein, col, sicht=1.0):
    if sicht <= 0: return
    d.rounded_rectangle([x, y, x + w, y + h], radius=18, fill=(18, 30, 58), outline=col, width=4)
    d.text((x + w / 2, y + h * 0.40), gross, font=F(40), fill=col, anchor='mm')
    d.text((x + w / 2, y + h * 0.76), klein, font=F(19, False), fill=HELL, anchor='mm')


# ---------------------------------------------------------------- Szenen
def szene(name, t, p):
    if name == 'n_hook':   # spannender Einstieg: zwei große Thermometer-Zahlen, Tal gegen Höhe
        im = himmel(); hi, vo = landschaft(); im.alpha_composite(hi); im.alpha_composite(vo)
        sh = Image.new('RGBA', (W, H), (4, 8, 22, 150)); im.alpha_composite(sh); d = ImageDraw.Draw(im); sterne(d, t * 0.5)
        def zahl(x, y, wert, col, titel_, sub_, sicht):
            if sicht <= 0: return
            box = Image.new('RGBA', (420, 250), (0, 0, 0, 0)); bd = ImageDraw.Draw(box)
            bd.rounded_rectangle([0, 0, 419, 249], radius=26, fill=(10, 18, 40, 230), outline=col + (255,), width=5)
            bd.text((210, 46), titel_, font=F(28), fill=WEISS, anchor='mm')
            bd.text((210, 132), ('%.1f °C' % wert).replace('.', ',').replace('-', '−'), font=F(84), fill=col, anchor='mm')
            bd.text((210, 214), sub_, font=F(20, False), fill=HELL, anchor='mm')
            sc = 0.6 + 0.4 * min(1, sicht * 1.6) + 0.04 * max(0, 1 - abs(sicht - 0.7) * 4)
            box = box.resize((int(420 * sc), int(250 * sc)), Image.LANCZOS)
            al = box.split()[3].point(lambda v: int(v * min(1, sicht * 2))); box.putalpha(al)
            im.alpha_composite(box, (int(x - box.width / 2), int(y - box.height / 2)))
        # erste Zahl zählt herunter
        f1 = max(0, min(1, (t - 0.3) / 2.5)); w1 = -7.9 * (1 - (1 - f1) ** 3)
        zahl(290, 290, w1, KALT, 'Bad König · Tal', '184 m · 24.11.2026, 6 Uhr', min(1, t / 0.6))
        f2 = max(0, min(1, (t - 8.6) / 2.0)); w2 = -3.6 * (1 - (1 - f2) ** 3)
        zahl(760, 290, w2, WARM, 'Oberzent · Höhe', '430 m · zur selben Zeit', (t - 8.2) / 0.6)
        d = ImageDraw.Draw(im)
        if t > 16.0:   # Unterschied pulsiert
            pu = int(3 + 3 * (1 + math.sin(t * 5)))
            d.rounded_rectangle([285, 436, 765, 504], radius=16, fill=(60, 20, 20), outline=GELB, width=pu)
            d.text((525, 470), 'oben 4,3 Grad wärmer!', font=F(36), fill=GELB, anchor='mm')
        if t > 17.0:
            a = int(255 * min(1, (t - 17.0) / 0.8))
            d.text((525, 120), 'Wie kann das sein?', font=F(44), fill=(255, 255, 255, a), anchor='mm')
        return im.convert('RGB')

    if name == 'n_karte':   # Kältekarte im Zeitraffer: Mümlingtal von Süden nach Norden, Stationen färben sich nach Messwert
        if 'karte' not in _C:
            kb = verlauf(W, H, (16, 26, 44), (26, 40, 62)).convert('RGBA'); kd = ImageDraw.Draw(kb)
            rnd2 = random.Random(7)
            for _ in range(260):   # Höhenzüge als helle Flecken
                x, y = rnd2.uniform(150, 1000), rnd2.uniform(150, 470); r = rnd2.uniform(20, 55)
                if abs(x - FLUSS(y)) > 70: kd.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=(40, 58, 70, 60))
            fl = [(FLUSS(y), y) for y in range(140, 480, 6)]
            tal = Image.new('RGBA', (W, H), (0, 0, 0, 0)); td = ImageDraw.Draw(tal)
            td.line(fl, fill=(12, 18, 32, 255), width=90); tal = tal.filter(ImageFilter.GaussianBlur(18)); kb.alpha_composite(tal)
            kd = ImageDraw.Draw(kb); kd.line(fl, fill=(70, 130, 200), width=4)
            kd.text((FLUSS(300) + 20, 330), 'Mümling', font=F(17, False), fill=(110, 160, 220))
            kd.text((180, 160), 'N ↑', font=F(18), fill=HELL)
            _C['karte'] = kb
        im = _C['karte'].copy()
        f = max(0, min(1, (t - 2) / 22))   # 18 Uhr -> 6 Uhr
        stunde = 18 + 12 * f
        # Kaltluft im Tal: blauer Schleier wächst
        sch = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sch)
        sd.line([(FLUSS(y), y) for y in range(140, 480, 6)], fill=(60, 140, 255, int(140 * f)), width=int(30 + 60 * f))
        sch = sch.filter(ImageFilter.GaussianBlur(16)); im.alpha_composite(sch); d = ImageDraw.Draw(im)
        idx = [1, 2, 3, 4, 5, 6, 7]   # Stundenwerte 18..6 Uhr in KURVEN
        pos = f * 6; i0 = int(min(5, pos)); a_ = pos - i0
        def farbe(v):
            u = max(0, min(1, (v + 9) / 8)); return (int(40 + 215 * u), int(110 + 60 * u), int(255 - 175 * u))
        for n, hm, col, werte in KURVEN:
            v = werte[idx[i0]] * (1 - a_) + werte[idx[i0 + 1]] * a_
            x, y = ORTE[n]; c = farbe(v)
            gl = 26 + 4 * math.sin(t * 3)
            d.ellipse([x - gl, y - gl, x + gl, y + gl], fill=c + (70,))
            d.ellipse([x - 15, y - 15, x + 15, y + 15], fill=c, outline=WEISS, width=2)
            lx = x + 34 if n != 'Mossautal' else x - 34
            d.text((lx, y - 12), '%s (%d m)' % (n, hm), font=F(19), fill=WEISS, anchor='lm' if lx > x else 'rm')
            d.text((lx, y + 13), ('%.1f °C' % v).replace('.', ',').replace('-', '−'), font=F(22), fill=c, anchor='lm' if lx > x else 'rm')
        # Uhr oben rechts (links von Max)
        hh = int(stunde) % 24; mm = int((stunde % 1) * 60)
        d.rounded_rectangle([830, 160, 1040, 240], radius=16, fill=(10, 18, 40), outline=GELB, width=3)
        d.text((935, 200), '%02d:%02d Uhr' % (hh, mm // 10 * 10), font=F(36), fill=GELB, anchor='mm')
        d.text((935, 262), '23./24. November 2026', font=F(16, False), fill=HELL, anchor='mm')
        d.text((560, 92), 'Die Nacht im Zeitraffer', font=F(32), fill=WEISS, anchor='mm')
        return im.convert('RGB')

    if name == 'n_nacht':
        im = himmel(); d = ImageDraw.Draw(im); sterne(d, t)
        hi, vo = landschaft(); im.alpha_composite(hi); im.alpha_composite(vo)
        d = ImageDraw.Draw(im)
        # Lichter von Bad König im Talgrund
        for i, (x, y) in enumerate(((470, 492), (492, 498), (515, 494), (540, 500), (562, 495), (585, 499))):
            a = 180 + int(60 * math.sin(t * 2 + i))
            d.rectangle([x, y, x + 7, y + 6], fill=(255, 210, 120, a))
        # Nebelschwaden im Tal (wachsen langsam)
        neb = Image.new('RGBA', (W, H), (0, 0, 0, 0)); nd = ImageDraw.Draw(neb)
        f = min(1, t / 25)
        for k in range(5):
            x = 280 + k * 110 + 30 * math.sin(t * 0.3 + k)
            nd.ellipse([x - 130, 470 - 20 * f - k * 3, x + 130, 520 + 10 * f], fill=(200, 215, 235, int(50 * f)))
        neb = neb.filter(ImageFilter.GaussianBlur(14)); im.alpha_composite(neb); d = ImageDraw.Draw(im)
        if t > 9:
            thermo_pin(d, 520, 400, '−7,9 °C', KALT, 'Bad König · Tal')
        if t > 13:
            thermo_pin(d, 110, 245, '−3,6 °C', WARM, 'Höhe · 430 m')
            thermo_pin(d, 1010, 250, '−3,6 °C', WARM, 'Höhe · 430 m')
        d.text((40, 90), 'Mümlingtal bei Nacht', font=F(30), fill=WEISS)
        return im.convert('RGB')

    if name == 'n_raetsel':
        im = verlauf(W, H, NACHT_O, NACHT_U); d = ImageDraw.Draw(im)
        ueberschrift(d, 'Nacht zum 24. November 2026 · 6 Uhr', 'sternenklar, fast windstill')
        # Höhenachse links, Säulen je Ort (Länge = Temperatur unter 0)
        orte = [('Oberzent', 430, -3.6, WARM), ('Mossautal', 315, -8.0, (120, 230, 190)), ('Michelstadt', 208, -8.4, (150, 160, 255)), ('Bad König', 184, -7.9, KALT)]
        x0, y0 = 300, 175
        d.line([x0, y0 - 10, x0, y0 + 4 * 62], fill=(90, 110, 150), width=2)
        for i, (n, hm, v, c) in enumerate(orte):
            y = y0 + i * 62
            d.text((x0 - 16, y + 20), '%s · %d m' % (n, hm), font=F(22), fill=WEISS, anchor='rm')
            f = max(0, min(1, (t - 1.5 - i * 1.2) / 1.5))
            l = abs(v) / 9 * 560 * f
            d.rounded_rectangle([x0, y + 4, x0 + max(8, l), y + 38], radius=8, fill=c)
            if f > 0.6: d.text((x0 + l + 14, y + 21), ('%.1f °C' % v).replace('.', ',').replace('-', '−'), font=F(26), fill=c, anchor='lm')
        if t > 22:   # Erwartung nach Lehrbuch
            d.rounded_rectangle([560, 440, 1000, 520], radius=14, fill=(40, 26, 30), outline=GELB, width=3)
            d.text((780, 465), 'Lehrbuch: oben ~1,6 Grad kälter', font=F(22), fill=GELB, anchor='mm')
            d.text((780, 496), 'gemessen: oben 4,3 Grad wärmer!', font=F(22), fill=WARM, anchor='mm')
        return im

    if name == 'n_strahlung':
        im = verlauf(W, H, NACHT_O, NACHT_U).convert('RGBA'); d = ImageDraw.Draw(im)
        bewoelkt = t > 21
        # Boden
        d.rectangle([0, 470, 1040, H], fill=(40, 34, 28))
        d.rectangle([0, 462, 1040, 472], fill=(46, 70, 40))
        # Wärmewellen vom Boden nach oben
        for k in range(7):
            x = 90 + k * 140
            for j in range(4):
                ph = (t * 60 + j * 70 + k * 25) % 280
                y = 455 - ph
                if y < 175 or (bewoelkt and y < 230):
                    continue
                a = max(0, 255 - int(ph * 0.6))
                pts = [(x + 10 * math.sin((y + s) / 14), y + s) for s in range(0, 40, 4)]
                d.line(pts, fill=(255, 140, 60, a), width=4); d.polygon([(pts[0][0], pts[0][1] - 10), (pts[0][0] - 7, pts[0][1] + 2), (pts[0][0] + 7, pts[0][1] + 2)], fill=(255, 140, 60, a))
        if bewoelkt:   # Wolkendecke wirft Wärme zurück
            for k in range(6):
                x = 60 + k * 180
                for dx, dy, r in ((-60, 10, 50), (-10, -15, 65), (50, 5, 52)):
                    d.ellipse([x + dx - r, 175 + dy - r * 0.6, x + dx + r, 175 + dy + r * 0.6], fill=(150, 160, 185))
            for k in range(7):
                x = 160 + k * 140; ph = (t * 60 + k * 40) % 200
                y = 230 + ph
                pts = [(x + 10 * math.sin((y + s) / 14), y + s) for s in range(0, 40, 4)]
                d.line(pts, fill=(255, 190, 120, 200 - int(ph * 0.8)), width=3)
            d.text((520, 92), 'Bewölkte Nacht: die Wolken sind die Bettdecke', font=F(30), fill=WEISS, anchor='mm')
            d.text((520, 128), 'ein Teil der Wärme kommt zurück', font=F(21, False), fill=HELL, anchor='mm')
        else:
            sterne(d, t)
            d.text((520, 92), 'Klare Nacht: die Wärme geht ins All', font=F(30), fill=WEISS, anchor='mm')
            d.text((520, 128), 'der Boden kühlt schnell aus', font=F(21, False), fill=HELL, anchor='mm')
            if t > 4:
                thermo_pin(d, 880, 410, '−8 °C', KALT, 'am Boden')
        return im.convert('RGB')

    if name == 'n_fluss':
        im = himmel(); d = ImageDraw.Draw(im); sterne(d, t)
        hi, vo = landschaft(); im.alpha_composite(hi)
        # Kaltluftsee zwischen den vorderen Hängen: steigt mit der Zeit
        pegel = 505 - min(95, max(0, t - 12) * 3.2)
        see = Image.new('RGBA', (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(see)
        sd.rectangle([0, pegel, W, H], fill=(70, 150, 255, 135))
        im.alpha_composite(see); im.alpha_composite(vo); d = ImageDraw.Draw(im)
        wl = [(x, pegel + 3 * math.sin(x / 40 + t)) for x in range(0, W + 1, 8) if talform(x) > pegel + 2]
        if len(wl) > 1: d.line(wl, fill=(170, 215, 255), width=2)
        # Kaltluftteilchen rutschen die Hänge hinab
        for k in range(30):
            links = k % 2 == 0
            u = ((t * 0.05 + k * 0.071) % 0.46)
            x = 40 + u * 520 if links else 1240 - u * 680
            y = talform(x) - 12
            if y > pegel - 4: continue
            a = int(230 * min(1, u * 6))
            d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=(150, 205, 255, a))
        if t > 3:
            pfeil(d, 170, 300, 360, 420, (150, 205, 255), 5, 18); pfeil(d, 960, 300, 760, 420, (150, 205, 255), 5, 18)
        d.text((560, 92), 'Kalte Luft fließt wie Wasser ins Tal', font=F(30), fill=WEISS, anchor='mm')
        if t > 14:
            d.rounded_rectangle([470, pegel + 14, 650, pegel + 48], radius=10, fill=(12, 26, 60), outline=KALT, width=2)
            d.text((560, pegel + 31), 'Kaltluftsee', font=F(22), fill=KALT, anchor='mm')
        if t > 30:
            d.text((230, 170), 'Kaltluft aus Kimbach', font=F(19, False), fill=HELL, anchor='mm')
            d.text((900, 170), 'Kaltluft aus Zell', font=F(19, False), fill=HELL, anchor='mm')
        return im.convert('RGB')

    if name == 'n_inversion':
        # Zwei Luftsäulen: links normale Nacht (oben kälter), rechts Inversion (unten am kältesten) – farbig von kalt bis warm
        im = verlauf(W, H, NACHT_O, NACHT_U).convert('RGBA'); d = ImageDraw.Draw(im)
        ueberschrift(d, 'Normal und Inversion im Vergleich')
        def farbe(v):   # −9 °C tiefblau … −3 °C orange
            u = max(0, min(1, (v + 9) / 6))
            a, b, c = (40, 90, 230), (120, 170, 220), (245, 160, 70)
            if u < 0.5:
                k = u * 2; return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))
            k = (u - 0.5) * 2; return tuple(int(b[i] + (c[i] - b[i]) * k) for i in range(3))
        y_oben, y_unten = 170, 440
        Y = lambda hm: y_unten - (hm - 184) / (430 - 184) * (y_unten - y_oben)
        for hm, txt in ((184, '184 m · Bad König'), (300, '300 m'), (430, '430 m · Oberzent')):
            d.text((250, Y(hm)), txt, font=F(18), fill=HELL, anchor='rm')
        saeulen = [(290, 'Normale Nacht', 'oben kälter', lambda hm: -7.9 - 0.0065 * (hm - 184), 1.5),
                   (600, 'Unsere Nacht (24.11., 6 Uhr)', 'unten am kältesten', lambda hm: -7.9 + (-0.1 * (hm - 184) / 116 if hm < 300 else -8.0 + 4.4 * (hm - 300) / 130 + 7.9), 9)]
        for x0, kopf, sub, fn, ab in saeulen:
            if t < ab: continue
            f = min(1, (t - ab) / 3)
            hm_max = 184 + (430 - 184) * f
            for k in range(0, 247, 3):
                hm = 184 + k
                if hm > hm_max: break
                d.rectangle([x0, Y(hm) - 3, x0 + 240, Y(hm) + 1], fill=farbe(fn(hm)))
            d.rounded_rectangle([x0, Y(430) - 4, x0 + 240, y_unten + 2], radius=6, outline=(150, 170, 210), width=2)
            d.text((x0 + 120, y_oben - 24), kopf, font=F(22), fill=WEISS, anchor='mm')
            if f >= 1:
                for hm in (184, 300, 430):
                    v = fn(hm); txt = ('%.1f °C' % v).replace('.', ',').replace('-', '−')
                    d.rounded_rectangle([x0 + 60, Y(hm) - 17 + (14 if hm == 430 else -12 if hm == 184 else 0), x0 + 180, Y(hm) + 15 + (14 if hm == 430 else -12 if hm == 184 else 0)], radius=8, fill=(10, 18, 36))
                    d.text((x0 + 120, Y(hm) - 1 + (14 if hm == 430 else -12 if hm == 184 else 0)), txt, font=F(22), fill=WEISS, anchor='mm')
                d.text((x0 + 120, y_unten + 24), sub, font=F(19), fill=KALT if x0 > 400 else HELL, anchor='mm')
        if t > 18:   # warme Hangzone an der rechten Säule
            d.rounded_rectangle([848, Y(430) - 4, 1010, Y(360)], radius=10, outline=WARM, width=3)
            d.text((929, Y(395)), 'warme\nHangzone', font=F(20), fill=WARM, anchor='mm', align='center')
            d.rounded_rectangle([848, Y(250), 1010, y_unten + 2], radius=10, outline=KALT, width=3)
            d.text((929, (Y(250) + y_unten) / 2), 'Kaltluftsee', font=F(20), fill=KALT, anchor='mm')
        return im.convert('RGB')

    if name == 'n_messung':
        im = verlauf(W, H, NACHT_O, NACHT_U); d = ImageDraw.Draw(im)
        ueberschrift(d, 'Nacht 23./24. November 2026', 'Temperatur in °C · 16 Uhr bis 12 Uhr')
        gx0, gx1, gy0, gy1 = 120, 940, 170, 430
        X = lambda i: gx0 + i / (len(STUNDEN) - 1) * (gx1 - gx0)
        Y = lambda v: gy0 + (3 - v) / 13.5 * (gy1 - gy0)
        for v in (3, 0, -3, -6, -9):
            d.line([gx0, Y(v), gx1, Y(v)], fill=(50, 64, 100), width=1)
            d.text((gx0 - 10, Y(v)), ('%d' % v).replace('-', '−'), font=F(16, False), fill=HELL, anchor='rm')
        d.line([gx0, Y(0), gx1, Y(0)], fill=(120, 140, 180), width=2)
        for i, s in enumerate(STUNDEN):
            d.text((X(i), gy1 + 18), s + ' Uhr' if i in (0, 4, 7, 10) else s, font=F(15, False), fill=HELL, anchor='mm')
        fort = min(len(STUNDEN) - 1, max(0, (t - 2) / 2.2))
        for n, hm, col, werte in KURVEN:
            pts = []
            for i in range(len(werte)):
                if i <= fort: pts.append((X(i), Y(werte[i])))
            ganz = int(fort)
            if ganz < len(werte) - 1 and fort > ganz:
                a = fort - ganz; v = werte[ganz] * (1 - a) + werte[ganz + 1] * a; pts.append((X(fort), Y(v)))
            if len(pts) > 1: d.line(pts, fill=col, width=5 if n in ('Bad König', 'Oberzent') else 3)
            if pts:
                x, y = pts[-1]; d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=col)
        # Legende oben rechts
        for i, (n, hm, col, w) in enumerate(KURVEN):
            d.rounded_rectangle([960, 175 + i * 40, 980, 195 + i * 40], radius=4, fill=col)
            d.text((988, 185 + i * 40), '%s (%d m)' % (n, hm), font=F(17), fill=WEISS, anchor='lm')
        if fort >= 7:
            d.text((X(7), Y(-8.4) + 22), '−7,9', font=F(20), fill=KALT, anchor='mm')
            d.text((X(7), Y(-3.6) - 22), '−3,6', font=F(20), fill=WARM, anchor='mm')
        return im

    if name == 'n_folgen':
        im = verlauf(W, H, NACHT_O, NACHT_U); d = ImageDraw.Draw(im)
        ueberschrift(d, 'Was der Kaltluftsee bei uns bewirkt')
        k = [('77', 'Frostnächte 2026 in Bad König', KALT, 6), ('Talnebel', 'unten grau, oben Sonne', (200, 210, 225), 12),
             ('Spätfrost', 'Gefahr für die Obstblüte', (255, 150, 180), 19), ('1', 'Tropennacht im Hitzesommer', WARM, 25),
             ('25 Grad', 'Spanne am 14. August', (255, 210, 120), 33)]
        for i, (a, b, c, ab) in enumerate(k):
            x = 40 + (i % 3) * 325; y = 160 + (i // 3) * 165
            kachel(d, x, y, 305, 145, a, b, c, 1 if t > ab else 0)
        return im

    if name == 'n_wann':
        im = verlauf(W, H, NACHT_O, NACHT_U); d = ImageDraw.Draw(im)
        ueberschrift(d, 'Die fünf Zutaten für eine kalte Talnacht')
        z = [('', 'klarer Himmel', 4), ('', 'kaum Wind', 7), ('', 'lange Nacht (Herbst und Winter)', 10), ('', 'trockene Luft', 16), ('', 'Schnee am Boden', 20)]
        for i, (sy, txt, ab) in enumerate(z):
            if t <= ab: continue
            y = 160 + i * 64
            d.rounded_rectangle([230, y, 890, y + 54], radius=14, fill=(18, 30, 58), outline=KALT, width=3)
            d.text((272, y + 27), '✓', font=F(32), fill=(110, 230, 150), anchor='mm')
            d.text((312, y + 27), txt, font=F(27), fill=WEISS, anchor='lm')
        return im

    if name == 'fazit':
        if 'fz' not in _C:
            try:
                b = Image.open(os.path.join(_ROOT, 'video', 'hintergruende', 'nebel-muemlingtal.jpg')).convert('RGB')
                sc = max(W / b.width, H / b.height); b = b.resize((int(b.width * sc) + 1, int(b.height * sc) + 1), Image.LANCZOS)
                b = b.crop(((b.width - W) // 2, (b.height - H) // 2, (b.width - W) // 2 + W, (b.height - H) // 2 + H)).convert('RGBA')
                sh = Image.new('RGBA', (W, H), (10, 15, 30, 80)); b.alpha_composite(sh)
                _C['fz'] = b.convert('RGB')
            except Exception as e:
                print('Fazit-Bild nicht geladen:', e); _C['fz'] = verlauf(W, H, NACHT_O, NACHT_U)
        return _C['fz'].copy()
    return verlauf(W, H, NACHT_O, NACHT_U)


T.szene_bild = szene


def _frost(im, box, staerke=1.0):
    x0, y0, x1, y1 = box; r = random.Random(3)
    lay = Image.new('RGBA', im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    for _ in range(int(260 * staerke)):
        x = r.uniform(x0, x1); y = r.uniform(y0, y1); l = r.uniform(8, 40); a = r.uniform(0, 6.3)
        for k in range(3):
            an = a + k * math.pi / 3
            d.line([(x - l * math.cos(an) / 2, y - l * math.sin(an) / 2), (x + l * math.cos(an) / 2, y + l * math.sin(an) / 2)], fill=(230, 245, 255, int(r.uniform(40, 110))), width=2)
    im.alpha_composite(lay)


def vorschaubild():
    """YouTube-Vorschaubild „KÄLTEFALLE MÜMLINGTAL“ (Entwurf B, von Kingman gewählt am 14.12.2026):
    Tal bei Nacht mit leuchtendem Kaltluftsee (−7,9 °C), −3,6 °C auf der Höhe, roter Pfeil, Max im Sakko staunend."""
    GE, ROT_ = (255, 214, 0), (230, 30, 40)
    def txt(d, xy, t, size, fill):
        d.text(xy, t, font=F(size), fill=fill, anchor='mm', stroke_width=max(4, size // 12), stroke_fill=(0, 0, 0))
    im = himmel(); hi, vo = landschaft(); im.alpha_composite(hi)
    see = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ImageDraw.Draw(see).rectangle([0, 400, W, H], fill=(40, 140, 255, 190)); im.alpha_composite(see)
    g = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ImageDraw.Draw(g).ellipse([300, 210, 820, 730], fill=(60, 170, 255, 150))
    im.alpha_composite(g.filter(ImageFilter.GaussianBlur(130))); im.alpha_composite(vo)
    d = ImageDraw.Draw(im)
    d.line([(x, 400 + 4 * math.sin(x / 30)) for x in range(0, W, 6) if talform(x) > 402], fill=(190, 230, 255), width=4)
    _frost(im, (300, 410, 820, 560), 0.6); d = ImageDraw.Draw(im)
    txt(d, (560, 480), '−7,9 °C', 96, (220, 240, 255))
    d.rounded_rectangle([20, 250, 250, 340], radius=16, fill=(255, 140, 30)); d.text((135, 295), '−3,6 °C', font=F(52), fill=(0, 0, 0), anchor='mm')
    txt(d, (135, 365), 'HÖHE', 40, (255, 255, 255))
    txt(d, (380, 70), 'KÄLTEFALLE', 100, GE); txt(d, (380, 170), 'MÜMLINGTAL', 70, (255, 255, 255))
    d.line([(760, 250), (640, 400)], fill=ROT_, width=16); d.polygon([(620, 425), (600, 375), (665, 390)], fill=ROT_)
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

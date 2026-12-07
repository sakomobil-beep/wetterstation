# Android-App „Odenwald-Wetter mit Max“ (Paket de.wetterbadkoenig.odenwetter)
Hülle (Trusted Web Activity) um die Web-App wetter-badkoenig.de/app/ – Inhalte und Aussehen kommen immer von der Website.
Neue APK nur nötig bei Änderung von Name, Icon, Farben oder Start-Adresse.

Bauen (29.11.2026, so gemacht):
1. Android-SDK (cmdline-tools, platforms;android-36, build-tools;36.0.0), Java 21
2. `npm i @bubblewrap/core` und `node gen.mjs` → Projekt; in app/build.gradle minSdkVersion 24, versionName/versionCode setzen, **minifyEnabled false** (mit Verkleinerung stürzt die App ab: Android 17 findet umbenannte Teile nicht – Fehler vom 29.11.2026)
3. `./gradlew assembleRelease`, dann zipalign + apksigner mit dem Schlüssel aus zentrale-daten/app-signatur (Alias odenwetter)
4. APK nach app/odenwetter.apk, in app/version.json „apk_version“ hochsetzen (die App zeigt dann „Neue App-Version verfügbar“)
Start-Adresse /app/?apk=<Version> – so erkennt die App, welche APK-Version installiert ist.
Fingerabdruck steht in .well-known/assetlinks.json – ohne passenden Eintrag zeigt die App eine Adressleiste.

Wichtig (29.11.2026, Android 17 / Galaxy S26 Ultra):
- minifyEnabled false (sonst Absturz: umbenannte Teile).
- ManageDataLauncherActivity MUSS im Manifest stehen (siehe AndroidManifest.xml hier), sonst Absturz beim Start, weil die Bibliothek sie bei jedem Start schaltet.
- Jede neue APK unter neuem Dateinamen veröffentlichen (z. B. odenwetter-105.apk), sonst nimmt das Handy die alte zwischengespeicherte Datei. odenwetter.apk zeigt immer auf die neueste.
- build.gradle und AndroidManifest.xml hier sind die Stände von 1.0.5.

## Widgets (ab APK 1.0.6, 30.11.2026)
Vier Startbildschirm-Widgets (nur Android): klein (2×1), mittel (4×2), breit A mit 24-h-Kurve (4×1), breit B mit Infos (4×1).
Code in `widgets/` (WidgetBasis.java zeichnet per Canvas, Daten: Worker = Live-Werte eigene Station, data/widget.json = 3 Tage, Warnung, Verlauf).
Aktualisierung: AlarmManager etwa alle 15 Min. (WidgetWecker) + updatePeriodMillis 30 Min. Antippen öffnet die App.
Beim Bauen: Dateien aus widgets/ nach app/src/main/java/de/wetterbadkoenig/odenwetter/ bzw. res/xml, res/layout; Vorschaubilder res/drawable-nodpi/vorschau_*.png; Receiver im Manifest.

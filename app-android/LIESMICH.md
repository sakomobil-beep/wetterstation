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

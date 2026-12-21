import { TwaManifest, TwaGenerator, ConsoleLog } from '@bubblewrap/core';
const m = new TwaManifest({
  packageId: 'de.wetterbadkoenig.odenwetter', host: 'wetter-badkoenig.de', name: 'Odenwald-Wetter mit Max', launcherName: 'Odenwetter',
  display: 'standalone', orientation: 'portrait', themeColor: '#123a63', themeColorDark: '#123a63', navigationColor: '#0d1b2a', navigationColorDark: '#0d1b2a',
  navigationDividerColor: '#0d1b2a', navigationDividerColorDark: '#0d1b2a', backgroundColor: '#0d1b2a',
  enableNotifications: true, startUrl: '/app/?apk=1.0', iconUrl: 'https://wetter-badkoenig.de/app/icon-512.png', maskableIconUrl: 'https://wetter-badkoenig.de/app/icon-maskable-512.png',
  splashScreenFadeOutDuration: 300, signingKey: { path: '/home/claude/apk-schluessel/odenwetter.keystore', alias: 'odenwetter' },
  appVersionName: '1.0', appVersionCode: 1, shortcuts: [], generatorApp: 'bubblewrap-cli', webManifestUrl: 'https://wetter-badkoenig.de/app/manifest.webmanifest',
  fallbackType: 'customtabs', features: {}, enableSiteSettingsShortcut: false, isChromeOSOnly: false, isMetaQuest: false, fullScopeUrl: 'https://wetter-badkoenig.de/app/',
  minSdkVersion: 21, orientation: 'portrait', fingerprints: [], additionalTrustedOrigins: [], retainedBundles: [], protocolHandlers: [], fileHandlers: [], launchHandlerClientMode: '', displayOverride: []
});
await new TwaGenerator().createTwaProject('/home/claude/apkbau/projekt', m, new ConsoleLog('gen'));
console.log('ok');

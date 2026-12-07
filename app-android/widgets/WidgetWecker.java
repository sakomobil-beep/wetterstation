package de.wetterbadkoenig.odenwetter;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Weckt alle 15 Minuten (ungefähr, akkuschonend) die Widgets zum Aktualisieren. */
public class WidgetWecker extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) { WidgetBasis.alleAktualisieren(c, goAsync()); }
}

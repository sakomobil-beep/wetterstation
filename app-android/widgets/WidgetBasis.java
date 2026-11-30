package de.wetterbadkoenig.odenwetter;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.SystemClock;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Calendar;
import java.util.Locale;

/**
 * Startbildschirm-Widgets der App „Odenwald-Wetter mit Max“ (30.11.2026).
 * Live-Werte kommen nur von der eigenen Station (Cloudflare-Worker), Vorhersage + Warnungen aus data/widget.json.
 * Das Widget wird als Bild gezeichnet (Canvas) und passt sich der Widget-Größe an.
 */
public abstract class WidgetBasis extends AppWidgetProvider {
    static final String LIVE = "https://wetter-badkoenig.sakomobil.workers.dev/?v=";
    static final String DATEN = "https://wetter-badkoenig.de/data/widget.json?v=";
    static final Class<?>[] ALLE = {KleinWidget.class, MittelWidget.class, BreitAWidget.class, BreitBWidget.class};

    /** 0 klein, 1 mittel, 2 breit A (24-h-Kurve), 3 breit B (Infos) */
    abstract int typ();

    static final float[][] MASS = {{170, 80}, {350, 170}, {350, 70}, {350, 70}};

    @Override public void onUpdate(Context c, AppWidgetManager m, int[] ids) { aktualisieren(c, getClass(), ids, goAsync()); planen(c); }
    @Override public void onEnabled(Context c) { planen(c); }
    @Override public void onAppWidgetOptionsChanged(Context c, AppWidgetManager m, int id, Bundle o) { zeichneAlle(c, getClass(), new int[]{id}, laden(c)); }

    // ---------------------------------------------------------------- Aktualisierung
    static void planen(Context c) {
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        PendingIntent pi = PendingIntent.getBroadcast(c, 7, new Intent(c, WidgetWecker.class), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        am.setInexactRepeating(AlarmManager.ELAPSED_REALTIME, SystemClock.elapsedRealtime() + AlarmManager.INTERVAL_FIFTEEN_MINUTES, AlarmManager.INTERVAL_FIFTEEN_MINUTES, pi);
    }

    static void alleAktualisieren(Context c, PendingResult pr) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        boolean irgendwas = false;
        for (Class<?> k : ALLE) if (m.getAppWidgetIds(new ComponentName(c, k)).length > 0) irgendwas = true;
        if (!irgendwas) { if (pr != null) pr.finish(); return; }
        new Thread(() -> {
            try {
                JSONObject[] d = holen(c);
                for (Class<?> k : ALLE) zeichneAlle(c, k, m.getAppWidgetIds(new ComponentName(c, k)), d);
            } catch (Throwable ignored) {
            } finally { if (pr != null) pr.finish(); }
        }).start();
    }

    static void aktualisieren(Context c, Class<?> k, int[] ids, PendingResult pr) {
        zeichneAlle(c, k, ids, laden(c));   // sofort mit den letzten Werten
        new Thread(() -> {
            try { zeichneAlle(c, k, ids, holen(c)); } catch (Throwable ignored) { } finally { if (pr != null) pr.finish(); }
        }).start();
    }

    static String lies(String u) throws Exception {
        HttpURLConnection h = (HttpURLConnection) new URL(u + System.currentTimeMillis()).openConnection();
        h.setConnectTimeout(8000); h.setReadTimeout(8000); h.setUseCaches(false);
        try (InputStream in = h.getInputStream()) {
            ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] buf = new byte[8192]; int n;
            while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
            return b.toString("UTF-8");
        } finally { h.disconnect(); }
    }

    static JSONObject[] holen(Context c) {
        SharedPreferences sp = c.getSharedPreferences("widget", Context.MODE_PRIVATE);
        SharedPreferences.Editor e = sp.edit();
        try { String s = lies(LIVE); new JSONObject(s); e.putString("live", s); } catch (Exception ignored) { }
        try { String s = lies(DATEN); new JSONObject(s); e.putString("daten", s); } catch (Exception ignored) { }
        e.apply();
        return laden(c);
    }

    static JSONObject[] laden(Context c) {
        SharedPreferences sp = c.getSharedPreferences("widget", Context.MODE_PRIVATE);
        JSONObject l = null, d = null;
        try { l = new JSONObject(sp.getString("live", "{}")); } catch (Exception ignored) { }
        try { d = new JSONObject(sp.getString("daten", "{}")); } catch (Exception ignored) { }
        return new JSONObject[]{l, d};
    }

    static void zeichneAlle(Context c, Class<?> k, int[] ids, JSONObject[] d) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        int typ = k == KleinWidget.class ? 0 : k == MittelWidget.class ? 1 : k == BreitAWidget.class ? 2 : 3;
        for (int id : ids) {
            try {
                Bundle o = m.getAppWidgetOptions(id);
                float dens = Math.min(c.getResources().getDisplayMetrics().density, 2.6f);
                int wdp = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, (int) MASS[typ][0]);
                int hdp = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, (int) MASS[typ][1]);
                if (wdp < 40) wdp = (int) MASS[typ][0];
                if (hdp < 30) hdp = (int) MASS[typ][1];
                Bitmap b = Bitmap.createBitmap(Math.max(1, (int) (wdp * dens)), Math.max(1, (int) (hdp * dens)), Bitmap.Config.ARGB_8888);
                new Zeichner(new Canvas(b), b.getWidth(), b.getHeight(), typ, d).malen();
                RemoteViews rv = new RemoteViews(c.getPackageName(), R.layout.widget_bild);
                rv.setImageViewBitmap(R.id.bild, b);
                Intent i = new Intent(c, LauncherActivity.class); i.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                rv.setOnClickPendingIntent(R.id.bild, PendingIntent.getActivity(c, 0, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
                m.updateAppWidget(id, rv);
            } catch (Throwable ignored) { }
        }
    }

    // ---------------------------------------------------------------- Zeichnen
    static class Zeichner {
        static final int BG = Color.rgb(13, 27, 42), K = Color.rgb(22, 40, 61), TX = Color.rgb(238, 244, 251), MU = Color.rgb(159, 180, 204),
                AK = Color.rgb(79, 179, 255), GE = Color.rgb(255, 210, 90);
        static final String[] TAG = {"So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"};
        final Canvas cv; final int W, H, typ; final float s, ox, oy;
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        final Typeface fett = Typeface.create("sans-serif-medium", Typeface.NORMAL), duenn = Typeface.create("sans-serif", Typeface.NORMAL);
        // Werte
        double temp = Double.NaN, gef = Double.NaN, wind = 0, regen = 0; int feuchte = -1, code = 3; String zeit = "–";
        JSONArray tage = new JSONArray(), verlauf = new JSONArray(); String warnText = null; int warnStufe = 0;

        Zeichner(Canvas cv, int W, int H, int typ, JSONObject[] d) {
            this.cv = cv; this.W = W; this.H = H; this.typ = typ;
            float dw = MASS[typ][0], dh = MASS[typ][1];
            s = Math.min(W / dw, H / dh); ox = (W - dw * s) / 2; oy = (H - dh * s) / 2;
            try {
                JSONObject ob = d[0].getJSONArray("observations").getJSONObject(0), me = ob.getJSONObject("metric");
                temp = me.getDouble("temp");
                gef = temp <= 10 ? me.optDouble("windChill", temp) : temp >= 26 ? me.optDouble("heatIndex", temp) : temp;
                wind = me.optDouble("windSpeed", 0); regen = me.optDouble("precipTotal", 0); feuchte = ob.optInt("humidity", -1);
                String t = ob.optString("obsTimeLocal", ""); if (t.length() >= 16) zeit = t.substring(11, 16);
            } catch (Exception ignored) { }
            try {
                code = d[1].optInt("code", 3); tage = d[1].optJSONArray("tage"); if (tage == null) tage = new JSONArray();
                verlauf = d[1].optJSONArray("verlauf"); if (verlauf == null) verlauf = new JSONArray();
                JSONArray w = d[1].optJSONArray("warn");
                if (w != null && w.length() > 0) { warnText = w.getJSONObject(0).optString("text", "").replace("Warnung vor ", ""); warnStufe = w.getJSONObject(0).optInt("stufe", 1); }
                if (Double.isNaN(temp)) { JSONObject l = d[1].optJSONObject("live"); if (l != null) { temp = l.optDouble("temp"); gef = l.optDouble("gefuehlt", temp); wind = l.optDouble("wind", 0); regen = l.optDouble("regen", 0); feuchte = l.optInt("feuchte", -1); } }
            } catch (Exception ignored) { }
        }

        float X(float x) { return ox + x * s; }
        float Y(float y) { return oy + y * s; }
        String gr(double v) { return Double.isNaN(v) ? "–" : String.format(Locale.GERMANY, "%.1f°", v); }
        int warnFarbe() { return warnStufe >= 4 ? Color.rgb(155, 63, 214) : warnStufe == 3 ? Color.rgb(224, 48, 30) : warnStufe == 2 ? Color.rgb(240, 138, 0) : Color.rgb(245, 196, 0); }

        void text(String t, float x, float y, float gr, int farbe, boolean f, Paint.Align a) {
            p.setShader(null); p.setStyle(Paint.Style.FILL); p.setColor(farbe); p.setTextSize(gr * s); p.setTypeface(f ? fett : duenn); p.setTextAlign(a);
            Paint.FontMetrics fm = p.getFontMetrics();
            cv.drawText(t, X(x), Y(y) - (fm.ascent + fm.descent) / 2, p);
        }

        void hintergrund(boolean verlaufFarbe) {
            p.setStyle(Paint.Style.FILL);
            if (verlaufFarbe) p.setShader(new LinearGradient(0, 0, W, 0, Color.argb(245, 18, 52, 92), Color.argb(245, 38, 38, 62), Shader.TileMode.CLAMP));
            else { p.setShader(null); p.setColor(Color.argb(240, 13, 27, 42)); }
            float r = 22 * s; cv.drawRoundRect(new RectF(0, 0, W, H), r, r, p); p.setShader(null);
        }

        void symbol(int c, float x, float y, float r) {
            p.setShader(null); p.setStyle(Paint.Style.FILL);
            if (c == 0) {
                p.setColor(GE); cv.drawCircle(X(x), Y(y), r * .5f * s, p);
                p.setStrokeWidth(Math.max(2, r / 8 * s));
                for (int i = 0; i < 8; i++) { double a = i * Math.PI / 4;
                    cv.drawLine(X(x + (float) Math.cos(a) * r * .65f), Y(y + (float) Math.sin(a) * r * .65f), X(x + (float) Math.cos(a) * r * .9f), Y(y + (float) Math.sin(a) * r * .9f), p); }
                return;
            }
            if (c == 1 || c == 2) { p.setColor(GE); cv.drawOval(new RectF(X(x - r * .1f), Y(y - r * .75f), X(x + r * .75f), Y(y + r * .1f)), p); }
            p.setColor(c < 51 ? Color.rgb(200, 214, 230) : Color.rgb(150, 170, 195));
            cv.drawOval(new RectF(X(x - r * .8f), Y(y - r * .25f), X(x - r * .05f), Y(y + r * .45f)), p);
            cv.drawOval(new RectF(X(x - r * .45f), Y(y - r * .65f), X(x + r * .4f), Y(y + r * .3f)), p);
            cv.drawOval(new RectF(X(x), Y(y - r * .3f), X(x + r * .8f), Y(y + r * .45f)), p);
            cv.drawRect(X(x - r * .45f), Y(y), X(x + r * .45f), Y(y + r * .45f), p);
            p.setStrokeWidth(Math.max(2, r / 8 * s));
            if (c == 45 || c == 48) { p.setColor(Color.rgb(200, 214, 230)); for (int k = 0; k < 3; k++) cv.drawLine(X(x - r * .8f), Y(y + r * .6f + k * r * .22f), X(x + r * .8f), Y(y + r * .6f + k * r * .22f), p); }
            else if (c >= 71 && c <= 77 || c == 85 || c == 86) { p.setColor(TX); for (int k = 0; k < 3; k++) cv.drawCircle(X(x - r * .5f + k * r * .5f), Y(y + r * .8f), r * .09f * s, p); }
            else if (c >= 51) { p.setColor(AK); for (int k = 0; k < 3; k++) cv.drawLine(X(x - r * .4f + k * r * .4f), Y(y + r * .6f), X(x - r * .5f + k * r * .4f), Y(y + r * .95f), p); }
        }

        void dreieck(float x, float y, float g, int farbe) {
            p.setShader(null); p.setStyle(Paint.Style.FILL); p.setColor(farbe);
            Path pa = new Path(); pa.moveTo(X(x - g / 2), Y(y + g / 2)); pa.lineTo(X(x + g / 2), Y(y + g / 2)); pa.lineTo(X(x), Y(y - g / 2)); pa.close(); cv.drawPath(pa, p);
        }

        String tagName(int i) {
            if (i == 0) return "Heute";
            try { String dd = tage.getJSONObject(i).getString("datum"); Calendar k = Calendar.getInstance();
                k.set(Integer.parseInt(dd.substring(0, 4)), Integer.parseInt(dd.substring(5, 7)) - 1, Integer.parseInt(dd.substring(8, 10)));
                return TAG[k.get(Calendar.DAY_OF_WEEK) - 1]; } catch (Exception e) { return ""; }
        }

        void tag(int i, float x, float yName, float ySym, float rSym, float yWert, float yRp, float gN, float gW, float gR) {
            if (i >= tage.length()) return;
            JSONObject t = tage.optJSONObject(i);
            text(tagName(i), x, yName, gN, MU, true, Paint.Align.CENTER);
            symbol(t.optInt("code", 3), x, ySym, rSym);
            text(Math.round(t.optDouble("max")) + "°/" + Math.round(t.optDouble("min")) + "°", x, yWert, gW, TX, true, Paint.Align.CENTER);
            text(t.optInt("rp") + "%", x, yRp, gR, AK, false, Paint.Align.CENTER);
        }

        void malen() {
            Paint.Align L = Paint.Align.LEFT, R = Paint.Align.RIGHT, C = Paint.Align.CENTER;
            if (typ == 0) {   // klein
                hintergrund(false);
                symbol(code, 34, 36, 17);
                text(gr(temp), 62, 30, 30, TX, true, L);
                text("gefühlt " + gr(gef) + " · " + zeit, 64, 56, 10, MU, false, L);
                text("Bad König", 64, 69, 10, AK, true, L);
                if (warnText != null) dreieck(154, 16, 13, warnFarbe());
            } else if (typ == 1) {   // mittel
                hintergrund(false);
                symbol(code, 36, 42, 20);
                text(gr(temp), 68, 36, 34, TX, true, L);
                text("gefühlt " + gr(gef), 70, 64, 11, MU, false, L);
                text("Bad König · " + zeit, 338, 20, 10, AK, true, R);
                String[][] w = {{Math.round(wind) + " km/h", "Wind"}, {String.format(Locale.GERMANY, "%.1f mm", regen), "Regen"}, {(feuchte < 0 ? "–" : feuchte + " %"), "Feuchte"}};
                for (int i = 0; i < 3; i++) { text(w[i][0], 184 + i * 58, 44, 11, TX, true, C); text(w[i][1], 184 + i * 58, 58, 9, MU, false, C); }
                for (int i = 0; i < 3 && i < tage.length(); i++) {
                    float x0 = 12 + i * 110; p.setShader(null); p.setColor(K); cv.drawRoundRect(new RectF(X(x0), Y(78), X(x0 + 104), Y(136)), 14 * s, 14 * s, p);
                    JSONObject t = tage.optJSONObject(i);
                    text(tagName(i), x0 + 12, 94, 11, TX, true, L);
                    symbol(t.optInt("code", 3), x0 + 86, 96, 9);
                    text(Math.round(t.optDouble("max")) + "° / " + Math.round(t.optDouble("min")) + "°", x0 + 12, 118, 12, TX, true, L);
                    text(t.optInt("rp") + "%", x0 + 94, 118, 10, AK, false, R);
                }
                if (warnText != null) {
                    p.setColor(warnFarbe()); cv.drawRoundRect(new RectF(X(12), Y(142), X(338), Y(162)), 10 * s, 10 * s, p);
                    dreieck(150, 152, 11, Color.rgb(40, 30, 0));
                    text("Warnung: " + warnText + (warnStufe > 1 ? " · Stufe " + warnStufe : ""), 162, 152, 11, Color.rgb(40, 30, 0), true, L);
                }
            } else if (typ == 2) {   // breit A – 24-Stunden-Kurve
                hintergrund(true);
                symbol(code, 22, 26, 12);
                text(gr(temp), 40, 28, 24, TX, true, L);
                text("Bad König · " + zeit, 14, 52, 8, AK, true, L);
                if (warnText != null) dreieck(98, 17, 12, warnFarbe());
                kurve(112, 222, 14, 48);
                for (int i = 0; i < 3; i++) tag(i, 246 + i * 35, 12, 30, 8, 48, 59, 8, 9, 8);
            } else {   // breit B – Infos wie mittel, ohne Wind
                hintergrund(true);
                symbol(code, 20, 24, 11);
                text(gr(temp), 36, 24, 22, TX, true, L);
                text("gefühlt " + gr(gef), 14, 44, 8, MU, false, L);
                text("Bad König · " + zeit, 14, 56, 8, AK, true, L);
                text("Regen", 108, 19, 8, MU, false, L); text(String.format(Locale.GERMANY, "%.1f mm", regen), 176, 19, 9, TX, true, R);
                text("Feuchte", 108, 35, 8, MU, false, L); text(feuchte < 0 ? "–" : feuchte + " %", 176, 35, 9, TX, true, R);
                p.setColor(Color.rgb(70, 90, 120)); p.setStrokeWidth(s); cv.drawLine(X(186), Y(12), X(186), Y(58), p);
                for (int i = 0; i < 3; i++) tag(i, 214 + i * 44, 12, 28, 8, 45, 57, 8, 9, 8);
                if (warnText != null) {
                    p.setColor(warnFarbe()); cv.drawRoundRect(new RectF(X(106), Y(54), X(178), Y(65)), 5 * s, 5 * s, p);
                    text("Warnung: " + warnText, 142, 59.5f, 7, Color.rgb(40, 30, 0), true, C);
                }
            }
        }

        void kurve(float x0, float x1, float y0, float y1) {
            int n = verlauf.length(); if (n < 3) return;
            long letzt = verlauf.optJSONArray(n - 1).optLong(0);
            java.util.ArrayList<Double> t = new java.util.ArrayList<>();
            for (int i = 0; i < n; i++) { JSONArray e = verlauf.optJSONArray(i); if (e == null || e.isNull(1) || e.optLong(0) < letzt - 86400) continue; t.add(e.optDouble(1)); }
            if (t.size() < 3) return;
            double lo = 999, hi = -999, mi = 999, ma = -999; double[] g = new double[t.size()];
            for (int i = 0; i < g.length; i++) { double sum = 0; int c = 0; for (int j = Math.max(0, i - 4); j <= Math.min(g.length - 1, i + 4); j++) { sum += t.get(j); c++; } g[i] = sum / c;
                lo = Math.min(lo, g[i]); hi = Math.max(hi, g[i]); mi = Math.min(mi, t.get(i)); ma = Math.max(ma, t.get(i)); }
            if (hi <= lo) hi = lo + 1;
            Path pa = new Path(), fl = new Path();
            for (int i = 0; i < g.length; i++) { float x = X(x0 + (x1 - x0) * i / (g.length - 1)), y = Y((float) (y1 - (g[i] - lo) / (hi - lo) * (y1 - y0)));
                if (i == 0) { pa.moveTo(x, y); fl.moveTo(x, Y(y1)); } else pa.lineTo(x, y); fl.lineTo(x, y); }
            fl.lineTo(X(x1), Y(y1)); fl.close();
            p.setShader(null); p.setStyle(Paint.Style.FILL); p.setColor(Color.argb(60, 79, 179, 255)); cv.drawPath(fl, p);
            p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(2 * s); p.setColor(AK); p.setStrokeJoin(Paint.Join.ROUND); cv.drawPath(pa, p);
            p.setStyle(Paint.Style.FILL); p.setColor(TX); cv.drawCircle(X(x1), Y((float) (y1 - (g[g.length - 1] - lo) / (hi - lo) * (y1 - y0))), 3 * s, p);
            text(String.format(Locale.GERMANY, "24 h: %.1f° bis %.1f°", mi, ma), x0, y1 + 9, 8, MU, false, Paint.Align.LEFT);
        }
    }
}

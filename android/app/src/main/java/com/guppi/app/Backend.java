package com.guppi.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.SystemClock;
import android.util.Log;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.HexFormat;

/** GUPPI's Python backend in this process: started once, reached over loopback like on the desktop. */
final class Backend {
    static final String TAG = "GUPPI";
    static final String URL_ROOT = "http://127.0.0.1:8765/";
    private static boolean started;
    private static String token;

    private Backend() {
    }

    static synchronized void start(Context context) {
        if (started) return;
        started = true;
        Context app = context.getApplicationContext();
        Bridge.init(app);
        String secret = token(app);
        new Thread(() -> {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(app));
                Python.getInstance().getModule("android_boot")
                        .callAttr("start", app.getFilesDir().getAbsolutePath(), secret);
            } catch (Throwable e) {
                Log.e(TAG, "backend failed to start", e);
            }
        }, "guppi-backend").start();
    }

    /**
     * Every app on the phone can reach 127.0.0.1, so the backend answers only requests that carry this install's
     * random token (guppi/web/guard.py): the WebView as a cookie, this class as a header.
     */
    static synchronized String token(Context context) {
        if (token != null) return token;
        SharedPreferences prefs = context.getApplicationContext().getSharedPreferences("guppi", Context.MODE_PRIVATE);
        token = prefs.getString("access_token", null);
        if (token == null) {
            byte[] bytes = new byte[32];
            new SecureRandom().nextBytes(bytes);
            token = HexFormat.of().formatHex(bytes);
            prefs.edit().putString("access_token", token).apply();
        }
        return token;
    }

    /** Blocks until the API answers, at most `timeoutMs`. */
    static boolean waitHealthy(long timeoutMs) {
        long end = SystemClock.elapsedRealtime() + timeoutMs;
        while (SystemClock.elapsedRealtime() < end) {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(URL_ROOT + "api/health").openConnection();
                c.setConnectTimeout(300);
                c.setReadTimeout(300);
                c.setRequestProperty("X-Guppi-Token", token);
                if (c.getResponseCode() == 200) return true;
            } catch (Exception ignored) {
                // still starting
            }
            SystemClock.sleep(150);
        }
        return false;
    }

    /** A capture, as the chat would send it (share target, widget). */
    static boolean capture(String text) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(URL_ROOT + "api/chat").openConnection();
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("X-Guppi-Token", token);
            c.setRequestProperty("Origin", URL_ROOT.substring(0, URL_ROOT.length() - 1));
            String body = "{\"text\":" + json(text) + ",\"mode\":\"CAPTURE\"}";
            try (OutputStream out = c.getOutputStream()) {
                out.write(body.getBytes(StandardCharsets.UTF_8));
            }
            return c.getResponseCode() / 100 == 2;
        } catch (Exception e) {
            Log.e(TAG, "capture failed", e);
            return false;
        }
    }

    private static String json(String text) {
        StringBuilder b = new StringBuilder("\"");
        for (char ch : text.toCharArray()) {
            switch (ch) {
                case '"': b.append("\\\""); break;
                case '\\': b.append("\\\\"); break;
                case '\n': b.append("\\n"); break;
                case '\r': b.append("\\r"); break;
                case '\t': b.append("\\t"); break;
                default:
                    if (ch < 0x20) b.append(String.format("\\u%04x", (int) ch));
                    else b.append(ch);
            }
        }
        return b.append('"').toString();
    }
}

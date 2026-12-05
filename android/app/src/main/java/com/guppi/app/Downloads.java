package com.guppi.app;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.provider.MediaStore;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** What the page offers for download (the JSON export) goes into the phone's Downloads folder (E171). */
final class Downloads {
    private Downloads() {
    }

    /** Saves the answer of `url`, one of the app's own backend, and returns the file name it got. */
    static String save(Context context, String url) throws IOException {
        if (!url.startsWith(Backend.URL_ROOT)) throw new IOException("not the app's own backend: " + url);
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setRequestProperty("X-Guppi-Token", Backend.token(context));
        if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) {
            throw new IOException("HTTP " + connection.getResponseCode());
        }
        String name = "guppi-export-" + new SimpleDateFormat("yyyy-MM-dd-HHmm", Locale.ROOT).format(new Date()) + ".json";
        ContentValues values = new ContentValues();
        values.put(MediaStore.Downloads.DISPLAY_NAME, name);
        values.put(MediaStore.Downloads.MIME_TYPE, "application/json");
        values.put(MediaStore.Downloads.IS_PENDING, 1);
        ContentResolver resolver = context.getContentResolver();
        Uri target = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
        if (target == null) throw new IOException("Downloads refused a new file");
        try (InputStream in = connection.getInputStream(); OutputStream out = resolver.openOutputStream(target)) {
            if (out == null) throw new IOException("Downloads gave no stream");
            in.transferTo(out);
        } catch (IOException error) {
            resolver.delete(target, null, null);
            throw error;
        }
        values.clear();
        values.put(MediaStore.Downloads.IS_PENDING, 0);
        resolver.update(target, values, null, null);
        return name;
    }
}

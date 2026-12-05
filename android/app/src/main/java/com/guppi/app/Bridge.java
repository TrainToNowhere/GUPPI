package com.guppi.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;

/** Called from Python (guppi/device.py): a reminder becomes a phone notification. */
public final class Bridge {
    static final String REMINDERS = "reminders";
    private static Context app;
    private static int next = 1000;

    private Bridge() {
    }

    static void init(Context context) {
        app = context.getApplicationContext();
        NotificationManager manager = app.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(
                REMINDERS, app.getString(R.string.channel_reminders), NotificationManager.IMPORTANCE_HIGH));
    }

    static Context context() {
        return app;
    }

    public static synchronized void notify(String title, String body) {
        if (app == null) return;
        PendingIntent open = PendingIntent.getActivity(app, 0, new Intent(app, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n = new Notification.Builder(app, REMINDERS)
                .setSmallIcon(R.drawable.ic_logo)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setContentIntent(open)
                .setAutoCancel(true)
                .build();
        app.getSystemService(NotificationManager.class).notify(next++, n);
    }
}

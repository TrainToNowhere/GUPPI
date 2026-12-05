package com.guppi.app;

import android.app.PendingIntent;
import android.content.Intent;
import android.service.quicksettings.TileService;

/** Quick-settings tile: a tap opens GUPPI's chat. */
public class CaptureTile extends TileService {
    @Override
    public void onClick() {
        Intent chat = new Intent("com.guppi.app.CHAT").setClass(this, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivityAndCollapse(PendingIntent.getActivity(this, 2, chat,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
    }
}

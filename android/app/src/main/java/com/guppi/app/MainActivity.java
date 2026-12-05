package com.guppi.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.graphics.Insets;
import android.view.WindowInsets;
import android.widget.FrameLayout;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

/** The Vue UI of the backend, plus what only a phone app can do: share target, notifications, microphone, files. */
public class MainActivity extends Activity {
    private static final int ASK_PERMISSIONS = 1;
    private static final int PICK_FILE = 2;
    private WebView web;
    private ValueCallback<Uri[]> filePicked;
    private PermissionRequest micRequest;
    private String route = "";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, mime, length) -> saveDownload(url));
        web.setBackgroundColor(0xFF1B2333);
        // Edge to edge (targetSdk 36): the page keeps clear of the status bar, the gesture bar and the keyboard. A
        // WebView draws under its own padding, so a frame around it takes the insets.
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(0xFF1B2333);
        frame.addView(web);
        frame.setOnApplyWindowInsetsListener((view, insets) -> {
            Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsets.CONSUMED;
        });
        setContentView(frame);
        CookieManager.getInstance().setCookie(Backend.URL_ROOT,
                "guppi_token=" + Backend.token(this) + "; Path=/; HttpOnly; SameSite=Strict");
        startForegroundService(new Intent(this, GuppiService.class));
        askPermissions();
        handle(getIntent());
        if (state != null) web.restoreState(state);
        else load();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handle(intent);
        load();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    /** Shared text is captured at once; the widget opens the chat. */
    private void handle(Intent intent) {
        route = "";
        if (intent == null) return;
        if (Intent.ACTION_SEND.equals(intent.getAction())) {
            String text = intent.getStringExtra(Intent.EXTRA_TEXT);
            String subject = intent.getStringExtra(Intent.EXTRA_SUBJECT);
            if (subject != null && text != null && !text.contains(subject)) text = subject + "\n" + text;
            if (text != null && !text.isBlank()) {
                String shared = text;
                new Thread(() -> {
                    boolean ok = Backend.waitHealthy(30000) && Backend.capture(shared);
                    runOnUiThread(() -> Toast.makeText(this,
                            ok ? R.string.shared_ok : R.string.shared_failed, Toast.LENGTH_SHORT).show());
                }).start();
            }
            route = "#chat";
        } else if ("com.guppi.app.CHAT".equals(intent.getAction())) {
            route = "#chat";
        }
    }

    private void load() {
        // Debug builds only: show another backend (a desktop instance on a database copy, via `adb reverse`) to
        // work on the phone layout with real entries.
        String dev = getIntent() == null ? null : getIntent().getStringExtra("dev_url");
        boolean debuggable = (getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        if (debuggable && dev != null) {
            web.clearCache(true);
            web.loadUrl(dev + route);
            return;
        }
        forgetOldPagesAfterAnUpdate();
        new Thread(() -> {
            boolean up = Backend.waitHealthy(60000);
            runOnUiThread(() -> {
                if (up) web.loadUrl(Backend.URL_ROOT + route);
                else Toast.makeText(this, R.string.backend_failed, Toast.LENGTH_LONG).show();
            });
        }, "guppi-wait").start();
    }

    /** An update brings a new web UI; a page the WebView kept from the old one would still show the old UI. */
    private void forgetOldPagesAfterAnUpdate() {
        long installed;
        try {
            installed = getPackageManager().getPackageInfo(getPackageName(), 0).lastUpdateTime;
        } catch (PackageManager.NameNotFoundException error) {
            return;
        }
        android.content.SharedPreferences prefs = getSharedPreferences("guppi", MODE_PRIVATE);
        if (prefs.getLong("ui_cache_of", 0) == installed) return;
        web.clearCache(true);
        prefs.edit().putLong("ui_cache_of", installed).apply();
    }

    /** The settings' export: a WebView ignores a download unless the app stores it itself. */
    private void saveDownload(String url) {
        new Thread(() -> {
            String message;
            try {
                message = getString(R.string.export_saved, Downloads.save(this, url));
            } catch (Exception error) {
                android.util.Log.w(Backend.TAG, "export download failed", error);
                message = getString(R.string.export_failed);
            }
            String shown = message;
            runOnUiThread(() -> Toast.makeText(this, shown, Toast.LENGTH_LONG).show());
        }, "guppi-download").start();
    }

    private void askPermissions() {
        String[] wanted = {Manifest.permission.POST_NOTIFICATIONS, Manifest.permission.RECORD_AUDIO};
        for (String p : wanted) {
            if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(wanted, ASK_PERMISSIONS);
                return;
            }
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (micRequest != null) {
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                micRequest.grant(micRequest.getResources());
            } else {
                micRequest.deny();
            }
            micRequest = null;
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code == PICK_FILE && filePicked != null) {
            filePicked.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            filePicked = null;
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        // The page closes what covers it first (window.guppiBack in App.vue); otherwise the app goes to the back.
        web.evaluateJavascript("window.guppiBack ? window.guppiBack() : false", handled -> {
            if (!"true".equals(handled)) moveTaskToBack(true);
        });
    }

    private class Chrome extends WebChromeClient {
        @Override
        public void onPermissionRequest(PermissionRequest request) {
            runOnUiThread(() -> {
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(request.getResources());
                } else {
                    micRequest = request;
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, ASK_PERMISSIONS);
                }
            });
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (filePicked != null) filePicked.onReceiveValue(null);
            filePicked = callback;
            try {
                startActivityForResult(params.createIntent(), PICK_FILE);
                return true;
            } catch (Exception e) {
                filePicked = null;
                return false;
            }
        }
    }
}

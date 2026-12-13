package app.nexora.mobile;

import android.net.Uri;
import android.os.Bundle;
import android.webkit.PermissionRequest;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.BridgeWebChromeClient;

/**
 * NEXORA shell activity.
 *
 * Capacitor's {@link BridgeWebChromeClient} already turns WebView
 * camera/microphone requests into Android runtime-permission prompts and
 * grants the WebView resources only after the user allows them. This
 * subclass narrows that grant to trusted origins only: the production
 * HTTPS origin (and local development hosts). Any other origin requesting
 * capture resources is denied outright, so a stray or redirected page can
 * never reach the camera or microphone through this shell.
 */
public class MainActivity extends BridgeActivity {

    private static final String TRUSTED_HOST = "nexora.oxytumzone.com";

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (getBridge() != null && getBridge().getWebView() != null) {
            getBridge()
                .getWebView()
                .setWebChromeClient(
                    new BridgeWebChromeClient(getBridge()) {
                        @Override
                        public void onPermissionRequest(PermissionRequest request) {
                            if (isTrustedOrigin(request.getOrigin())) {
                                // Runtime permission prompt + grant/deny handled
                                // by Capacitor's client.
                                super.onPermissionRequest(request);
                            } else {
                                request.deny();
                            }
                        }
                    }
                );
        }
    }

    private boolean isTrustedOrigin(Uri origin) {
        if (origin == null) {
            return false;
        }
        String host = origin.getHost();
        String scheme = origin.getScheme();
        if (TRUSTED_HOST.equals(host) && "https".equals(scheme)) {
            return true;
        }
        // Local development servers only (e.g. the Android emulator reaching
        // a dev machine on the host loopback alias).
        return "localhost".equals(host) || "127.0.0.1".equals(host) || "10.0.2.2".equals(host);
    }
}

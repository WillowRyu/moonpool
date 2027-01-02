import android.app.UiAutomation;
import android.graphics.Rect;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.util.Queue;
import java.util.concurrent.ConcurrentLinkedQueue;

/**
 * Android's own `uiautomator dump`, for more than one look. That command takes two seconds, most of them to start. This one
 * stays, and writes what is on the screen each time it reads an empty line. A short message of an app is in no window that can
 * be read. Android says it once, and it comes with the next look.
 *
 * A line with a name clicks twice on what has that name, as screen readers click. Of two quick touches Android drops the second
 * one most of the time.
 */
public final class Reader {
    public static void main(String[] none) throws Exception {
        Class<?> connection = Class.forName("com.android.uiautomator.core.UiAutomationShellWrapper");
        Object tool = connection.getConstructor().newInstance();
        connection.getMethod("connect").invoke(tool);
        UiAutomation screen = (UiAutomation) connection.getMethod("getUiAutomation").invoke(tool);
        Queue<String> said = new ConcurrentLinkedQueue<>();
        screen.setOnAccessibilityEventListener(event -> {
            if (event.getEventType() == AccessibilityEvent.TYPE_NOTIFICATION_STATE_CHANGED
                && "android.widget.Toast".contentEquals(event.getClassName())) {
                // The name of the app comes after it.
                said.add(event.getText().get(0).toString());
            }
        });
        Method dump = Class.forName("com.android.uiautomator.core.AccessibilityNodeInfoDumper")
            .getMethod("dumpWindowToFile", AccessibilityNodeInfo.class, File.class, int.class, int.class, int.class);
        File file = File.createTempFile("window", ".xml", new File("/data/local/tmp"));
        file.deleteOnExit();
        BufferedReader lines = new BufferedReader(new InputStreamReader(System.in));
        for (String line; (line = lines.readLine()) != null;) {
            // Android keeps what it has seen. Setting this again makes it forget.
            screen.setServiceInfo(screen.getServiceInfo());
            AccessibilityNodeInfo window = screen.getRootInActiveWindow();
            if (!line.isEmpty()) {
                AccessibilityNodeInfo named = window.findAccessibilityNodeInfosByText(line).get(0);
                for (int times = 0; times < 2; times++) named.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            } else if (window != null) {
                // Whatever is not inside the window cannot be seen, and gets no height here.
                Rect bounds = new Rect();
                window.getBoundsInScreen(bounds);
                dump.invoke(null, window, file, 0, bounds.right, bounds.bottom);
                Files.copy(file.toPath(), System.out);
            }
            for (String text; (text = said.poll()) != null;) System.out.println("\n<!-- said " + text + " -->");
            System.out.println("\n<!-- end -->");
            System.out.flush();
        }
        System.exit(0);
    }
}

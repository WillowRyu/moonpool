import android.app.UiAutomation;
import android.view.accessibility.AccessibilityNodeInfo;
import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.file.Files;

/**
 * Android's own `uiautomator dump`, for more than one look. That command takes two seconds, most of them to start. This one
 * stays, and writes what is on the screen each time it reads a line.
 */
public final class Reader {
    public static void main(String[] none) throws Exception {
        Class<?> connection = Class.forName("com.android.uiautomator.core.UiAutomationShellWrapper");
        Object tool = connection.getConstructor().newInstance();
        connection.getMethod("connect").invoke(tool);
        UiAutomation screen = (UiAutomation) connection.getMethod("getUiAutomation").invoke(tool);
        Method dump = Class.forName("com.android.uiautomator.core.AccessibilityNodeInfoDumper")
            .getMethod("dumpWindowToFile", AccessibilityNodeInfo.class, File.class, int.class, int.class, int.class);
        File file = File.createTempFile("window", ".xml", new File("/data/local/tmp"));
        file.deleteOnExit();
        BufferedReader lines = new BufferedReader(new InputStreamReader(System.in));
        while (lines.readLine() != null) {
            // Android keeps what it has seen. Setting this again makes it forget.
            screen.setServiceInfo(screen.getServiceInfo());
            AccessibilityNodeInfo window = screen.getRootInActiveWindow();
            if (window != null) {
                dump.invoke(null, window, file, 0, 1 << 20, 1 << 20);
                Files.copy(file.toPath(), System.out);
            }
            System.out.println("\n<!-- end -->");
            System.out.flush();
        }
        System.exit(0);
    }
}

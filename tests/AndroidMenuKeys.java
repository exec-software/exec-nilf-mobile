package software.exec.nilmobile;

import android.view.KeyEvent;

/** Run the packaged menu's key conversion on the host using Android's constant values. */
public final class AndroidMenuKeys {
    private static void check(int code, int expected) {
        int actual = Menus.shortcutKey(code);
        if (actual != expected) throw new AssertionError(code + " mapped to " + actual + ", expected " + expected);
    }

    public static void main(String[] args) {
        check(KeyEvent.KEYCODE_ESCAPE, 0x201);
        check(KeyEvent.KEYCODE_DPAD_LEFT, 0x202);
        check(KeyEvent.KEYCODE_DPAD_RIGHT, 0x203);
        check(KeyEvent.KEYCODE_FORWARD_DEL, 0x200);
        check(KeyEvent.KEYCODE_F1, 0x101);
        check(KeyEvent.KEYCODE_F12, 0x10c);
        check(KeyEvent.KEYCODE_A, 'A');
        check(KeyEvent.KEYCODE_9, '9');
        check(KeyEvent.KEYCODE_BACK, 0);
        check(KeyEvent.KEYCODE_DPAD_UP, 0);
        check(KeyEvent.KEYCODE_UNKNOWN, 0);
    }
}

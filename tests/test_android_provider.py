#!/usr/bin/env python3
"""Link a real Matrix UI app and verify its keyboard mappings. No device required."""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from test_ui import ROOT, nilmobile


def main():
    with tempfile.TemporaryDirectory(prefix="nil-android-ui-") as directory:
        project = Path(directory) / "counter"
        shutil.copytree(ROOT / "examples/counter", project, ignore=shutil.ignore_patterns("build"))
        subprocess.run([sys.executable, ROOT / "nilmobile", "build", project,
                        "--target", "android", "--release"], check=True, timeout=240)
        with zipfile.ZipFile(project / "build/android/nil2-counter-release-unsigned.apk") as apk:
            for abi in ("arm64-v8a", "x86_64"):
                library = apk.read(f"lib/{abi}/libnilapp.so")
                # GTK uses dlopen, so checking only DT_NEEDED would miss it.
                if b"libgtk-4.so" in library or b"gtk_init_check" in library:
                    raise AssertionError(f"{abi} pulled in the desktop GTK provider")
                if b"windows require an Android application" not in library:
                    raise AssertionError(f"{abi} is missing the Android window provider")
                print(f"{abi}: Android UI provider linked without GTK")
        tools = nilmobile.Toolchain()
        tools.android()
        classes = project / "build/android/classes"
        classpath = os.pathsep.join(map(str, (classes, tools.platform / "android.jar")))
        subprocess.run(["javac", "--release", "17", "-classpath", classpath, "-d", directory,
                        ROOT / "tests/AndroidMenuKeys.java"], check=True, timeout=30)
        subprocess.run(["java", "-classpath", directory + os.pathsep + classpath,
                        "software.exec.nilmobile.AndroidMenuKeys"], check=True, timeout=15)
        print("Android menu shortcut mappings passed")


if __name__ == "__main__":
    main()

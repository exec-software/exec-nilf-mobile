#!/usr/bin/env python3
"""Build guarded Ny app packages and Matrix test harnesses. No device or Wine required.

Use a target-aware NIL_SDK with Mobile runtimes. By default check both platforms.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from test_ui import ROOT, nilmobile, suite_project

APP = '''module mobile.targets
@if cfg(platform = "android") and cfg(arch = "arm64")
import nil.std.db
@elif cfg(platform = "android") and cfg(arch = "x86_64")
import nil.std.game
@endif

fn main() -> i32
@if cfg(platform = "android") and cfg(arch = "arm64")
    println("selected-android-arm64")
    println(db_available("sqlite"))
@elif cfg(platform = "android") and cfg(arch = "x86_64")
    println("selected-android-x64")
    println(games_available())
@elif cfg(platform = "windows-gnu") and cfg(platform = "windows") and cfg(arch = "x86_64")
    println("selected-win64")
@else
@error host selection leaked into a cross build
@endif
    return 0
end fn
'''

SUITE = '''book mobile.selection
note suite "nil.std.ui.desktop.selection"
@if cfg(platform = "android") and cfg(arch = "arm64")
armchoice begin test
    say "selected-android-arm64"
@elif cfg(platform = "android") and cfg(arch = "x86_64")
intelchoice begin test
    say "selected-android-x64"
@elif cfg(platform = "windows-gnu") and cfg(platform = "windows") and cfg(arch = "x86_64")
winchoice begin test
    say "selected-win64"
@else
@error did not select the test target
@endif
end test
'''

MARKERS = {"arm64-v8a": (b"selected-android-arm64", "armchoice"),
           "x86_64": (b"selected-android-x64", "intelchoice"),
           "windows": (b"selected-win64", "winchoice")}


def selected(data, profile):
    found = [key for key, (marker, _) in MARKERS.items() if marker in data]
    assert found == [profile], (profile, found)


def check_app(root, target):
    subprocess.run([sys.executable, ROOT / "nilmobile", "build", root, "--target", target, "--locked"],
                   check=True, env=dict(os.environ, XDG_DATA_HOME=str(root / "data")), timeout=240)
    work = root / "build" / target
    if target == "android":
        with zipfile.ZipFile(work / "hello-ny-debug.apk") as package:
            for abi, machine in (("arm64-v8a", 183), ("x86_64", 62)):
                selected((work / abi / "hello-ny.nil").read_bytes(), abi)
                library = package.read(f"lib/{abi}/libnilapp.so")
                assert library.startswith(b"\x7fELF\x02\x01") and struct.unpack_from("<H", library, 18)[0] == machine
                selected(library, abi)
            assert "lib/arm64-v8a/libsqlite3.so" in package.namelist()
            assert "lib/x86_64/libsqlite3.so" not in package.namelist()
            assert b"Noto Sans" in package.read("THIRD-PARTY-NOTICES.txt")
    else:
        selected((work / "hello-ny.nil").read_bytes(), target)
        with zipfile.ZipFile(work / "hello-ny-windows-x86_64.zip") as package:
            program = package.read("hello-ny/hello-ny.exe")
            pe = struct.unpack_from("<I", program, 60)[0]
            assert program.startswith(b"MZ") and program[pe:pe + 6] == b"PE\0\0\x64\x86"
            selected(program, target)
            assert "hello-ny/sqlite3.dll" not in package.namelist()


def check_suite(root, tools, target):
    suite = root / "selection.matrix"
    suite.write_text(SUITE)
    if target == "android":
        tools.android()
        profiles = {abi: tools.android_flags(abi) for abi in nilmobile.TRIPLES}
    else:
        profiles = {target: tools.windows_flags()}
    for profile, flags in profiles.items():
        project, tests = suite_project(tools, root / profile, suite, flags)
        assert [test["name"] for test in tests] == [MARKERS[profile][1]], tests
        if target == "android":
            program = nilmobile.android_programs(project, project.build / target, [profile], ("--test",))[profile]
        else:
            _, _, program = nilmobile.stage(project, target, (*flags, "--test"))
        selected(program.read_bytes(), profile)
        result = subprocess.run([tools.nil / "nilinterpreter", "--no-ai", "--strict-bounds", program, "--", tests[0]["id"]],
                                capture_output=True, timeout=30)
        assert result.returncode == 77 and result.stdout.strip() == MARKERS[profile][0], result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("android", "windows"))
    args = parser.parse_args()
    tools = nilmobile.Toolchain()
    if tools.target_inventory is None:
        parser.error("set NIL_SDK to a target-aware SDK with Mobile runtimes")
    with tempfile.TemporaryDirectory(prefix="nilmobile-targets-") as directory:
        root = Path(directory)
        for name in ("nil.project.nildata", "nil.mobile.nildata"):
            shutil.copy(ROOT / "examples/hello-ny" / name, root)
        (root / "src").mkdir()
        (root / "src/main.ny").write_text(APP)
        for target in ([args.target] if args.target else ["android", "windows"]):
            check_app(root, target)
            check_suite(root, tools, target)
            print(f"ok  {target} guarded application package and test selection")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Checks for nilmobile that need neither an SDK nor a device."""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
import zlib
import xml.etree.ElementTree as ElementTree
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("nilmobile", str(ROOT / "nilmobile"))
nilmobile = importlib.util.module_from_spec(importlib.util.spec_from_loader("nilmobile", loader))
loader.exec_module(nilmobile)
NAME = "{http://schemas.android.com/apk/res/android}"


class Versions(unittest.TestCase):
    def test_newest_is_numeric_and_ignores_previews(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            for name in ("android-9", "android-36.1", "android-36", "android-Baklava", "android-36-ext19"):
                (root / name).mkdir()
            self.assertEqual(nilmobile.newest(root, "android-*", "platform").name, "android-36.1")
            with self.assertRaises(nilmobile.Failure):
                nilmobile.newest(root / "android-9", "*", "NDK")


class TargetProfiles(unittest.TestCase):
    legacy = "Usage: nilcompiler [options]\n  --no-bundle\n"
    modern = legacy + "  --cfg-target=OS/ARCH\n  --list-targets\n"
    arm = dict(name="android/arm64", triple="aarch64-linux-android29", format="ELF", entry="main", object=True)
    intel = dict(name="android/x86_64", triple="x86_64-linux-android29", format="ELF", entry="main", object=True)
    windows = dict(name="windows-gnu/x86_64", triple="x86_64-w64-windows-gnu", format="COFF", entry="main", object=True)

    def report(self, *profiles):
        return json.dumps({"schema": "nil.targets.v1", "host": "linux/x86_64", "targets": profiles})

    def tools(self):
        tools = nilmobile.Toolchain.__new__(nilmobile.Toolchain)
        tools.nil = pathlib.Path("sdk")
        tools.min_api = 29
        return tools

    def test_new_sdk_selects_each_target_and_compiles_distinct_test_harnesses(self):
        tools = self.tools()
        project = types.SimpleNamespace(name="app", tools=tools, compile=mock.Mock())
        work = pathlib.Path("out")
        with mock.patch.object(nilmobile, "run", side_effect=[self.modern, self.report(self.arm, self.intel, self.windows)]) as run:
            self.assertEqual(tools.windows_flags(), ("--cfg-target=windows-gnu/x86_64",))
            programs = nilmobile.android_programs(project, work, ["arm64-v8a", "x86_64"], ("--test",))
            self.assertEqual([call.args[1] for call in run.call_args_list], ["--help", "--list-targets"])
        for abi, profile in (("arm64-v8a", "android/arm64"), ("x86_64", "android/x86_64")):
            self.assertEqual(programs[abi], work / abi / "app.nil")
            project.compile.assert_any_call("--no-bundle", "--cfg-target=" + profile, "--test", output=programs[abi])
        self.assertEqual(project.compile.call_count, 2)

    def test_legacy_compiler_shares_one_untargeted_file(self):
        project = types.SimpleNamespace(name="app", tools=self.tools(), compile=mock.Mock())
        work = pathlib.Path("out")
        with mock.patch.object(nilmobile, "run", side_effect=[self.legacy]):
            self.assertEqual(project.tools.windows_flags(), ())
            programs = nilmobile.android_programs(project, work, list(nilmobile.TRIPLES), ())
        self.assertEqual(set(programs.values()), {work / "app.nil"})
        project.compile.assert_called_once_with("--no-bundle", output=work / "app.nil")

    def test_partial_help_or_invalid_report_never_falls_back(self):
        for help_text in ("", "unrelated command", self.legacy + "--cfg-target=OS/ARCH",
                          self.legacy + "--list-targets", self.legacy + "--emit-object"):
            with self.subTest(help=help_text), mock.patch.object(nilmobile, "run", side_effect=[help_text]):
                with self.assertRaises(nilmobile.Failure):
                    self.tools().windows_flags()
        for report in ("not json", "[]", "{}", self.report(), self.report(None), self.report(self.arm, self.arm),
                       self.report(self.arm).replace("nil.targets.v1", "nil.targets.v2"),
                       self.report(dict(self.arm, object=1)), self.report(dict(self.arm, triple=None)),
                       nilmobile.Failure("inventory rejected")):
            with self.subTest(report=report), mock.patch.object(nilmobile, "run", side_effect=[self.modern, report]):
                with self.assertRaises(nilmobile.Failure):
                    self.tools().android_flags("arm64-v8a")

    def test_absent_or_incompatible_profiles_stop_before_first_compile(self):
        for row in (self.windows, dict(self.intel, object=False), dict(self.intel, format="COFF"),
                    dict(self.intel, entry="other"), dict(self.intel, triple="x86_64-linux-android30")):
            project = types.SimpleNamespace(tools=self.tools(), name="app", compile=mock.Mock())
            with self.subTest(row=row), mock.patch.object(nilmobile, "run", side_effect=[self.modern, self.report(self.arm, row)]):
                with self.assertRaisesRegex(nilmobile.Failure, "android/x86_64"):
                    nilmobile.android_programs(project, pathlib.Path("out"), list(nilmobile.TRIPLES), ())
                project.compile.assert_not_called()
        msvc = dict(self.windows, triple="x86_64-pc-windows-msvc")
        with mock.patch.object(nilmobile, "run", side_effect=[self.modern, self.report(msvc)]):
            with self.assertRaisesRegex(nilmobile.Failure, "windows-gnu/x86_64"):
                self.tools().windows_flags()

    def test_rejected_target_is_not_retried_as_host(self):
        project = types.SimpleNamespace(tools=self.tools(), name="app",
                                        compile=mock.Mock(side_effect=nilmobile.Failure("target rejected")))
        with mock.patch.object(nilmobile, "run", side_effect=[self.modern, self.report(self.arm)]):
            with self.assertRaisesRegex(nilmobile.Failure, "target rejected"):
                nilmobile.android_programs(project, pathlib.Path("out"), ["arm64-v8a"], ())
        project.compile.assert_called_once_with("--no-bundle", "--cfg-target=android/arm64",
                                                output=pathlib.Path("out/arm64-v8a/app.nil"))

    def test_cli_checks_the_requested_profiles_and_deduplicates_legacy(self):
        for target, probes, expected in (
                ("android", [self.legacy], [mock.call()]),
                ("android", [self.modern, self.report(self.arm, self.intel)],
                 [mock.call("--cfg-target=android/arm64"), mock.call("--cfg-target=android/x86_64")]),
                ("windows", [self.modern, self.report(self.windows)], [mock.call("--cfg-target=windows-gnu/x86_64")]),
                ("desktop", [], [mock.call()])):
            tools = self.tools()
            tools.android = mock.Mock()
            project = types.SimpleNamespace(tools=tools, check=mock.Mock())
            with self.subTest(target=target, expected=expected), mock.patch.object(nilmobile, "run", side_effect=probes), \
                    mock.patch.object(nilmobile, "Toolchain", return_value=tools), \
                    mock.patch.object(nilmobile, "Project", return_value=project), \
                    mock.patch.object(nilmobile, "build_" + target), mock.patch("builtins.print"), \
                    mock.patch.object(sys, "argv", ["nilmobile", "build", ".", "--target", target]):
                self.assertEqual(nilmobile.main(), 0)
                self.assertEqual(project.check.call_args_list, expected)


class ProjectResolution(unittest.TestCase):
    def test_local_packages_map_siblings_and_block_network_fallback(self):
        with tempfile.TemporaryDirectory(prefix="nil siblings ") as directory:
            root = pathlib.Path(directory).resolve()
            local = root / "exec-nil-framework-sample"
            # Linked worktrees have a .git file instead of a directory.
            local.mkdir()
            (local / ".git").touch()
            url = "https://github.com/exec-software/" + local.name + ".git"
            command = [sys.executable, ROOT / "scripts/local-packages.py", "--root", root]
            env = dict(os.environ, LC_ALL="C", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="example.keep", GIT_CONFIG_VALUE_0="set")

            def output(*args):
                return subprocess.check_output(command + list(args), env=env, cwd=root, text=True).strip()

            # --get-url applies Git's rewrite rules without making any connection.
            self.assertEqual(output("git", "ls-remote", "--get-url", url), local.as_uri())
            canonical = url.replace("exec-nil-framework-", "exec-nilf-")
            self.assertEqual(output("git", "ls-remote", "--get-url", canonical), local.as_uri())
            new = root / "exec-nilf-sample"
            (new / ".git").mkdir(parents=True)
            for remote in (url, canonical):
                self.assertEqual(output("git", "ls-remote", "--get-url", remote), new.as_uri())
            self.assertEqual(output("git", "config", "--get", "example.keep"), "set")
            self.assertEqual(output(sys.executable, "-c", "import os; print(os.environ['GIT_ALLOW_PROTOCOL'])"), "file")
            missing = subprocess.run(command + ["git", "ls-remote", "https://example.invalid/missing.git"],
                                     env=env, cwd=root, text=True, capture_output=True, timeout=5)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("transport 'https' not allowed", missing.stderr)

    def test_checked_and_compiled_imports_agree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory).resolve()
            tools = types.SimpleNamespace(nil=root / "test sdk")
            paths = [str(root), str(root / "app modules"), str(root / "cached dependency")]
            description = {"name": "app", "entry": str(root / "main.matrix"),
                           "outputDirectory": str(root / "out"), "includePaths": paths,
                           "packages": [{"name": "greet"}]}
            calls = []

            def process(command, **options):
                calls.append(command)
                if command[1] == "describe":
                    self.assertIsNone(options["stderr"], "fetch progress must stay out of JSON")
                    return subprocess.CompletedProcess(command, 0, json.dumps(description))
                if command[0].endswith("nilcompiler"):
                    self.assertEqual(options["cwd"], root)
                    self.assertEqual([command[i + 1] for i, flag in enumerate(command) if flag == "-I"], paths)
                    self.assertIn(description["entry"], command)
                return subprocess.CompletedProcess(command, 0)

            with mock.patch.object(subprocess, "run", side_effect=process):
                for locked in (True, False):
                    project = nilmobile.Project(root, tools, locked=locked)
                    project.check()
                    project.compile("--no-bundle", output=project.build / "app.nil")
                    self.assertEqual("--locked" in calls[-3], locked)
                    self.assertIn("--locked", calls[-2])

    def test_arguments_require_a_desktop_run(self):
        for command, target in (("build", "desktop"), ("run", "android")):
            result = subprocess.run([sys.executable, ROOT / "nilmobile", command, ".", "--target",
                                     target, "--", "--provider"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("program arguments", result.stderr)


class Manifest(unittest.TestCase):
    def render(self, **changes):
        mobile = {"schema": "nil.mobile.v1", "identifier": "com.example.app",
                  "label": "App", "versionCode": 3, "versionName": "1.2", **changes}
        tools = types.SimpleNamespace(read=lambda path: mobile, min_api=29,
                                      platform=pathlib.Path("android-36.1"))
        return nilmobile.android_manifest(types.SimpleNamespace(root=pathlib.Path(".")), tools, False)

    def test_values_are_escaped(self):
        root = ElementTree.fromstring(self.render(label='A "quoted" <label> & more').split("\n", 1)[1])
        self.assertEqual(root.find("application").get(NAME + "label"), 'A "quoted" <label> & more')
        self.assertEqual(root.find("uses-sdk").get(NAME + "targetSdkVersion"), "36")
        self.assertEqual(root.find("application").get(NAME + "debuggable"), "false")

    def test_bad_manifests_are_refused(self):
        for changes in ({"identifier": "app"}, {"identifier": "com.Example.app"},
                        {"identifier": 'com.x"y'}, {"schema": "nil.mobile.v2"}):
            with self.subTest(changes), self.assertRaises(nilmobile.Failure):
                self.render(**changes)


class Windows(unittest.TestCase):
    def resources(self, **changes):
        mobile = {"label": "App", "versionName": "1.2", **changes}
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "nil.mobile.nildata").touch()
            tools = types.SimpleNamespace(read=lambda path: mobile)
            return nilmobile.windows_resources(types.SimpleNamespace(root=root, tools=tools, name="app"))

    def test_version_and_quoting(self):
        script = self.resources(label='A "b" \\ c', versionName="1.2.70000-beta")
        self.assertIn('VALUE "FileDescription", "A ""b"" \\\\ c"', script)
        self.assertIn("FILEVERSION 1,2,65535,0\n", script)

    def test_a_label_cannot_add_resources(self):
        with self.assertRaises(nilmobile.Failure):
            self.resources(label="App\n2 24 other.manifest")


class Icons(unittest.TestCase):
    def png(self, size, filters, channels=4, **header):
        """A gradient, stored with the given row filters in turn."""
        rows = [bytes(value for x in range(size) for value in (x % 256, y % 256, (x + y) % 256, 255)[:channels])
                for y in range(size)]
        data, above = b"", bytes(size * channels)
        for y, row in enumerate(rows):
            kind = filters[y % len(filters)]
            encoded = bytearray([kind])
            for i, value in enumerate(row):
                a = row[i - channels] if i >= channels else 0
                b, c = above[i], above[i - channels] if i >= channels else 0
                p = a + b - c
                paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
                encoded.append((value - (0, a, b, (a + b) // 2, paeth)[kind]) % 256)
            data += encoded
            above = row
        fields = {"width": size, "height": size, "depth": 8, "color": 6 if channels == 4 else 2, "interlace": 0, **header}

        def chunk(name, body):
            return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
            ">IIBBBBB", fields["width"], fields["height"], fields["depth"], fields["color"], 0, 0, fields["interlace"])) \
            + chunk(b"IDAT", zlib.compress(data)) + chunk(b"IEND", b"")

    def load(self, raw):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "icon.png"
            path.write_bytes(raw)
            return nilmobile.Icon(path)

    def test_every_filter_decodes(self):
        for channels in (3, 4):
            icon = self.load(self.png(256, (0, 1, 2, 3, 4), channels))
            for y in (0, 1, 2, 3, 4, 255):
                self.assertEqual(icon.rows[y], bytes(v for x in range(256) for v in (x, y, (x + y) % 256, 255)))

    def test_scaled_sizes_read_back(self):
        icon = self.load(self.png(256, (4,)))
        again = self.load(icon.scaled(256))
        self.assertEqual(again.rows, icon.rows)
        kinds = icon.windows()
        reserved, kind, count = struct.unpack("<HHH", kinds[:6])
        self.assertEqual((reserved, kind, count), (0, 1, 8))
        for index in range(count):
            size, offset = struct.unpack("<II", kinds[6 + index * 16 + 8:6 + index * 16 + 16])
            self.assertEqual(kinds[offset:offset + 4], b"\x89PNG")
            self.assertLessEqual(offset + size, len(kinds))

    def test_unsuitable_pictures_are_refused(self):
        good = self.png(256, (0,))
        for raw in (b"", b"GIF89a", good[:200], self.png(128, (0,)), self.png(256, (0,), height=255),
                    self.png(256, (0,), depth=16), self.png(256, (0,), interlace=1), self.png(256, (0,), color=3)):
            with self.subTest(raw[:30]), self.assertRaises(nilmobile.Failure):
                self.load(raw)


class LinuxPackage(unittest.TestCase):
    def test_a_label_is_only_a_label(self):
        """Installs into a temporary home; the label would otherwise run commands."""
        label = "It's $(touch broken) `touch broken` 100% \\ \"x\""
        with tempfile.TemporaryDirectory(prefix="nil mobile $x ") as directory:
            root = pathlib.Path(directory)
            (root / "nil.mobile.nildata").touch()
            package, home = root / "app", root / "home"
            package.mkdir()
            (package / "app").write_text("#!/bin/sh\n")
            mobile = {"label": label, "identifier": "com.example.app"}
            (root / "LICENSE").write_text("framework license")
            (root / "app.nil").write_bytes(b"ui.v1.window")
            project = types.SimpleNamespace(root=root, name="app", tools=types.SimpleNamespace(read=lambda path: mobile, nil=root))
            nilmobile.package_linux(project, root / "app.nil", package, root / "app.tar.gz")
            with tarfile.open(root / "app.tar.gz") as archive:
                self.assertIn("app/THIRD-PARTY-NOTICES.txt", archive.getnames())
            environment = {"PATH": os.environ["PATH"], "HOME": str(home)}
            subprocess.run([package / "install.sh"], check=True, env=environment, cwd=root, capture_output=True)
            data = home / ".local/share"
            entry = (data / "applications/app.desktop").read_text()
            self.assertIn("Name=" + label.replace("\\", "\\\\") + "\n", entry)
            self.assertFalse(list(root.rglob("broken")))
            self.assertTrue((data / "nil-apps/com.example.app/app").is_file())
            if shutil.which("desktop-file-validate"):
                subprocess.run(["desktop-file-validate", data / "applications/app.desktop"], check=True)
            subprocess.run([data / "nil-apps/com.example.app/install.sh", "--remove"], check=True, env=environment, capture_output=True)
            self.assertFalse([path for path in data.rglob("*") if path.is_file() and path.name != "mimeinfo.cache"])


class Notices(unittest.TestCase):
    def write(self, program, *additional):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "notices").mkdir()
            for name, text in (("LICENSE", "framework license"), ("notices/stb.txt", "stb license"),
                               ("notices/noto-sans.txt", "font license")):
                (root / name).write_text(text)
            (root / "program.nil").write_bytes(program)
            project = types.SimpleNamespace(name="sample", tools=types.SimpleNamespace(nil=root))
            others = []
            for i, content in enumerate(additional):
                path = root / f"program-{i}.nil"
                path.write_bytes(content)
                others.append(path)
            return nilmobile.write_notices(project, root / "program.nil", root, *others).read_text()

    def test_every_program_carries_the_framework_license(self):
        text = self.write(b"ui.v1.window.open")
        self.assertIn("framework license", text)
        self.assertNotIn("font license", text)

    def test_games_also_carry_the_font_and_decoders(self):
        text = self.write(b"game.v1.open")
        for part in ("framework license", "stb license", "font license"):
            self.assertIn(part, text)

    def test_android_notices_cover_all_abis_once(self):
        text = self.write(b"ui.v1.window.open", b"game.v1.available", b"game.v1.open")
        for part in ("framework license", "stb license", "font license"):
            self.assertEqual(text.count(part), 1)

    def test_a_missing_text_stops_the_build(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "program.nil").write_bytes(b"game.v1.open")
            project = types.SimpleNamespace(name="sample", tools=types.SimpleNamespace(nil=root))
            with self.assertRaises(nilmobile.Failure):
                nilmobile.write_notices(project, root / "program.nil", root)


class Devices(unittest.TestCase):
    def test_counter_waits_for_its_controls_and_stops_on_a_missing_screen(self):
        import test_ui
        tools, device = mock.Mock(), mock.Mock()
        tools.read.return_value = {"identifier": "example.test"}
        device.screen.return_value = {"Hello, Matrix. Count: 0": {}}
        with mock.patch.object(test_ui.nilmobile, "Project", return_value=types.SimpleNamespace(root=ROOT)), \
                mock.patch.object(test_ui.nilmobile, "build_android"), \
                mock.patch.object(test_ui, "wait", side_effect=lambda condition, seconds: condition()) as wait, \
                mock.patch("builtins.print") as output:
            self.assertEqual(test_ui.counter(tools, device, ["x86_64"]), 1)
        output.assert_called_once_with("FAIL counter: opens")
        self.assertEqual(wait.call_args.args[1], 45)
        device.tap.assert_not_called()
        device.shell.assert_not_called()

    def pick(self, listing, wanted=None):
        with mock.patch.object(nilmobile, "run", return_value="List of devices attached\n" + listing):
            return nilmobile.pick_device(types.SimpleNamespace(adb="adb"), wanted)

    def test_selection(self):
        self.assertEqual(self.pick("A\tdevice\nB\tunauthorized\n"), "A")
        self.assertEqual(self.pick("A\tdevice\nB\tdevice\n", "B"), "B")

    def test_refusals_explain_themselves(self):
        for listing, wanted, text in (("", None, "no device"), ("A\tunauthorized\n", None, "USB debugging prompt"),
                                      ("A\tdevice\nB\tdevice\n", None, "--device"), ("A\toffline\n", "A", "offline")):
            with self.subTest(listing), self.assertRaisesRegex(nilmobile.Failure, text):
                self.pick(listing, wanted)


if __name__ == "__main__":
    unittest.main()

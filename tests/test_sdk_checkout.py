#!/usr/bin/env python3
"""Exercise the real mobile SDK updater using local Git repositories and a tiny build."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SDKCheckout(unittest.TestCase):
    def test_pinned_units_and_flat_checkout_share_the_cache(self):
        with tempfile.TemporaryDirectory(prefix="mobile sdk ") as tmp:
            root = Path(tmp)
            mobile, framework, unit = (root / name for name in ("mobile", "framework", "compiler"))
            env = dict(os.environ, NIL_FRAMEWORK_URL=framework.as_uri(), GIT_ALLOW_PROTOCOL="file")

            def git(cwd, *args):
                return subprocess.run(
                    ["git", "-c", "user.name=Example", "-c", "user.email=test@example.com",
                     "-c", "commit.gpgsign=false", *args], cwd=cwd, env=env,
                    check=True, capture_output=True, text=True).stdout.strip()

            def commit(repo, message):
                git(repo, "add", "-A")
                git(repo, "commit", "-qm", message)
                return git(repo, "rev-parse", "HEAD")

            for repo in (framework, unit):
                repo.mkdir()
                git(repo, "init", "-q")
            for project in (mobile, framework):
                (project / "scripts").mkdir(parents=True)
            updater = mobile / "scripts/update-sdk.sh"
            shutil.copy(ROOT / "scripts/update-sdk.sh", updater)
            shutil.copy(ROOT / "sqlite-release.txt", mobile)
            builder = framework / "scripts/build-sdk.sh"
            builder.write_text("""#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
test -z "$(git status --porcelain)"
mkdir -p "$NIL_SDK_DIR"
cp nilcompiler/value "$NIL_SDK_DIR/value"
printf '#!/bin/sh\\nexit 0\\n' > "$NIL_SDK_DIR/nilcompiler"
chmod +x "$NIL_SDK_DIR/nilcompiler"
""")
            builder.chmod(0o755)
            (framework / "nilcompiler").mkdir()
            (framework / "nilcompiler/value").write_text("flat")
            flat = commit(framework, "Single tree")
            (mobile / "framework-revision.txt").write_text(flat + "\n")

            (unit / "value").write_text("pinned")
            commit(unit, "Pinned compiler")
            git(framework, "rm", "-qr", "nilcompiler")
            git(framework, "submodule", "add", "-q", unit.as_uri(), "nilcompiler")
            split = commit(framework, "Pinned unit")
            (unit / "value").write_text("unselected tip")
            commit(unit, "Later compiler")
            # A parent commit is deliberately absent from the unit repository.
            git(framework, "update-index", "--cacheinfo", f"160000,{flat},nilcompiler")
            git(framework, "commit", "-qm", "Unavailable compiler commit")
            missing = git(framework, "rev-parse", "HEAD")

            def update(*args, success=True):
                result = subprocess.run([updater, "--host-only", *args], cwd=root, env=env,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
                return (mobile / "sdk/value").read_text()

            self.assertEqual(update(), "flat")
            self.assertEqual(update("--ref", split), "pinned")
            local = mobile / ".deps/framework/nilcompiler/work"
            local.write_text("local edit")
            self.assertEqual(update(success=False), "pinned")
            self.assertEqual(local.read_text(), "local edit")
            local.unlink()
            self.assertEqual(update("--ref", missing, success=False), "pinned")
            self.assertEqual(update(), "flat")
            self.assertEqual(update("--ref", split), "pinned")
            self.assertEqual((mobile / "framework-revision.txt").read_text(), flat + "\n")


if __name__ == "__main__":
    unittest.main()

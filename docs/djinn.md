# Package NIL Mobile with Djinn

The package contains the mobile launcher, platform adapters, revision pins and
packaging helpers.

Use Git, Python 3.9 or later and an x86-64 Linux host. From the project root,
fetch the [pinned Execute kit](https://github.com/exec-software/exec/tree/9b098a2906b07c1103a6d83a22af14e8c53c7604)
once into the user cache. For offline use, set `DJINN_KIT` to the absolute path
of a clean checkout at that revision and skip setup.

```sh
sh scripts/djinn.sh setup
sh scripts/djinn.sh inspect
sh scripts/djinn.sh check
sh scripts/djinn.sh package
```

The launcher verifies the kit before each action. Package from a clean source
checkout. Inspection and validation scan the entire checkout, including a
downloaded framework under `.deps/` if the SDK updater has already run.
Use a separate checkout for SDK builds so the source audit sees only Mobile.

Packaging compares selected files with the Git index, so stage intentional
changes to those files first. Review the selection in
[`djinn.nilf-mobile.nildata`](../djinn.nilf-mobile.nildata). No application code runs during these steps.

Find the local archive at
`.execute/djinn-void/packages/nilf-mobile-v1-rc.1.tar.gz`.
Its top directory is `nilf-mobile-v1-rc.1/`. The command does not publish a release.

## Run project checks

Run these actions separately after provisioning the project dependencies.

- `sh scripts/djinn.sh test` runs `python3 -B tests/test_audit_paths.py`.

## Local dependencies

`scripts/local-packages.py` accepts old and shortened repository names.
If both directories exist, the `exec-nilf-*` checkout supplies both URLs.
Existing dependency locks and digests stay intact.

## Before distribution

Validate the host toolchain separately for desktop, Android and Windows. The
source archive contains no downloaded SDK.

See the [packaging decision](adr/0001-djinn-source-package.md).

# ADR 0003 — Select source and providers for each application destination

Status — Implemented on the development branch

## Context

Changing the assembler triple after compiling source for the host left
host-only code in cross builds. Both Android libraries were based on the
same loose NIL file. Tests could discover a host test ID and ask another
platform to execute it. Newer framework archives also contained a desktop
UI implementation that the Android linker pulled in to resolve missing
provider methods, causing duplicate definitions.

## Decision

Read the SDK's `nil.targets.v1` inventory once per invocation. Require
the requested profile, object support, matching triple, format and `main`
entry. Use the same source selector for project checks, test discovery
and compilation. Android chooses `android/arm64` or `android/x86_64`.
MinGW uses `windows-gnu/x86_64`. Continue to assemble the checked loose
NIL for the corresponding ABI. Use that artifact to decide which native
dependencies each slice needs. Combine notices from all included slices.

A compiler without any target-selection options keeps its original
single-file path. Partial support, an invalid inventory or a rejected
target fails the build. Never retry a failed selection as a host build.

Use the paired runtime header to determine which provider methods are
declared. Supply those methods in the Android adapter and report unsupported
desktop operations explicitly. Map Escape, Left and Right to the shared
shortcut numbers. Keep folder selection, floating GTK controls, mounted
desktop views and live GTK debugging unavailable on Android.

The Counter test waits for the greeting and its next controls together.
It uses the same package-filtered snapshot for the assertion and tap.
On a slow cold launch, a missing screen ends the check before another
lookup can obscure that result with a missing-button exception.

## Tradeoffs

A universal Android application needs two front-end passes. Test IDs can
differ by ABI, so the device suite follows the preferred installed ABI.
The original SDK cannot select conditional source for a different platform.
Header detection keeps old SDKs usable and must be checked when the native
interface changes. This adds no new target to the launcher.

## Verification

With a target-aware SDK and its Mobile runtimes, run

```sh
python3 -B tests/test_nilmobile.py
python3 -B tests/test_target_builds.py
python3 -B tests/test_android_provider.py
python3 -B tests/test_packages.py --android
```

Inspect the APK for distinct ELF architectures, per-slice SQLite and
shared notices. Check the Windows PE and run the three selected Matrix
test IDs in the strict VM. Repeat the UI provider check with the pinned
SDK and build both Android and Windows examples with it. Run the suite
and Counter on an isolated emulator to verify display, input and restart.

# ADR 0002 — Fetch the source units of the selected NIL Framework revision

Status — Proposed

## Context

NIL Framework now stores the compiler, runtime and other source units as
Git submodules. A plain checkout leaves the unit directories empty. CMake
then stops at the first missing project, before the mobile SDK can be built.
Older pins contain the same paths as ordinary directories.

## Decision

Keep the framework checkout under `.deps/`. Before switching away from a
split revision, check each unit for edits and untracked files, then deinitialize
the clean worktrees. A failed fetch can leave a clean unit behind its recorded
commit. Allow deinitialization in that case so that the cache can recover.
After selecting the parent commit, synchronize the unit
URLs and check out its exact recursive gitlinks. Finish this step before
starting the parallel platform builds. Keep the existing revision and
SQLite pins, SDK layout and `NIL_SDK` override.

## Tradeoffs

The first split checkout fetches more repositories. Subsequent builds reuse
Git objects in the private cache. Missing unit revisions fail the update
before the installed SDK is replaced. A modified unit can prevent the
checkout from switching, so keep development work outside `.deps/`.

## Verification

Run `python3 -B tests/test_sdk_checkout.py`. It switches an offline fixture
between flat and split revisions, distinguishes a pinned unit from its newer
branch tip, and checks that an unavailable unit leaves the previous SDK intact.

For a host build run `scripts/update-sdk.sh --host-only --ref master`, then
`python3 -B tests/test_packages.py`. A subsequent `scripts/update-sdk.sh --host-only`
returns to the checked-in framework pin.

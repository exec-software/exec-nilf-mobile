# ADR 0001 — Package NIL Mobile sources with Djinn

Status — Proposed

## Context

Reviewers need a repeatable selection of the mobile launcher, platform adapters,
revision pins and packaging helpers. Copying an entire worktree can include
files that do not belong in a distributable archive.

## Decision

Use the Execute project driver and an explicit selection in
`djinn.nilf-mobile.nildata`. Keep the existing project structure and native
tooling. Verify the external kit revision before invoking it.
Use the shorter GitHub repository addresses for NIL. Retain the existing SDK
revisions and local checkout paths.

The offline resolver maps both GitHub names to one checkout. Prefer an
`exec-nilf-*` sibling when both names exist. This keeps previously locked
transitive dependencies usable without network access or a lockfile rewrite.

## Tradeoffs

The kit can be shared across checkouts. Offline development requires a
preloaded copy. Adding a new source directory may require a manifest update.
A reproducible source archive alone gives no runtime compatibility guarantee.

## Verification

Follow the [Djinn guide](../djinn.md) in a fresh checkout. Run the package
command twice and compare the archive hashes. Check the member list and
confirm that changing a selected file without staging it fails packaging.

Validate the host toolchain separately for desktop, Android and Windows. The
source archive contains no downloaded SDK.

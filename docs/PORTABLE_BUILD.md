# Standalone local candidate (0.16)

The portable build includes a pinned CPython interpreter, standard library and extraction dependencies. Core extraction, review, comparison and preservation do not require a separate Python or Homebrew installation. This candidate is for **Apple silicon**. It is ad-hoc signed for local testing, not yet Developer ID signed/notarized or a public downloadable release. The compiled deployment target is not a tested support matrix.

The installed app, archives, choices and receipts are not modified by building or running the synthetic tests. The candidate uses the existing storage layout and bundle identifier, with no database migration. Do not run two app versions against the same archive at once. Installing over a live review is a separate user action.

## Offline build from pinned inputs

Development requirements: an Apple silicon Mac, Xcode command-line tools and Python 3.14+ for the builder (including zstd tar support). These are **build** requirements, not receiving-Mac requirements.

```sh
python3 macos/portable_runtime.py download /private/tmp/wamedia-inputs
python3 macos/build.py /private/tmp/Wamedia.app --portable-inputs /private/tmp/wamedia-inputs
```

The first command explicitly downloads the immutable artifacts declared by `locks/macos-portable-python.json` and `locks/macos-preview-dependencies.json`, verifies SHA-256 and refuses mismatched existing files. The second runs offline, refuses an existing output and never reads a personal archive or installed environment. Build inputs and generated apps/reports remain outside Git.

The bundle resolves its interpreter relative to `Contents/Resources`, so relocation does not preserve build-host paths. There is no host interpreter fallback. Python runs with `-B -I -S` to disable bytecode writes and ignore user site/environment configuration. Runtime files and symlink targets are checked against the generated integrity manifest. Native dependencies and rpaths are audited, native binaries are signed before hashing, and the final app signature is verified after broker startup. Standard library caches must not be added after signing.

The runtime comes from Astral's python-build-standalone install-only distribution. Package-manager entry points, pip/ensurepip, development headers/static libraries and Tk/IDLE components are omitted. The complete upstream runtime license notices and extraction dependency notices are included in `Contents/Resources/Licenses`; provenance/versions/URLs/hashes are in `portable-provenance.json`. Optional AI models and MLX are not bundled. Existing AI experiments still require their separately reviewed runtime; they are not a prerequisite for the core app.

## Reproducible acceptance

```sh
python3 -m unittest discover -s tests -p test_portable_runtime.py -v
xcrun swiftc -module-cache-path /private/tmp/wamedia-test-cache macos/RuntimeConfiguration.swift tests/RuntimeConfigurationTests.swift -o /private/tmp/runtime-tests
/private/tmp/runtime-tests
python3 macos/portable_smoke.py /private/tmp/Wamedia.app /private/tmp/wamedia-portable-results
```

The output directory must not exist. Tests create disposable invented fixtures only. The driver:

- Copies the app into a different directory containing spaces and uses the copied interpreter.
- Starts the interpreter and native bridge under a Seatbelt profile denying access to Homebrew, other external Python locations and actual Wamedia application storage. Explicit denial canaries must pass.
- Executes the encrypted synthetic backup workflow using the bundled interpreter and dependencies: inventory, confirmed export, per-file verification, wrong password, pause/EOF, resume/retry, deduplication, selection persistence, folder preservation/reuse, comparison preparation and altered-output rejection.
- Checks that input source bytes and previously verified exports remain unchanged, and verifies the app signature after runtime use.

**Isolation scope:** macOS does not permit nesting sandbox-exec profiles. Native broker startup is tested with the outer denial profile; the full workflow harness runs outside that profile and its extraction workers use their own deny-default profiles. Bundled workers allow the embedded interpreter and reject reads of external Python locations. The driver has an empty temporary HOME and a system-only PATH. This is not a clean-OS virtual-machine test or an Intel/other-macOS qualification. Record those separately before a public beta. No personal Photos-library import is exercised by these tests.

The app also supports `--runtime-smoke NEW_JSON_PATH` for the native broker startup check. It uses disposable empty storage, writes only the requested result, never starts the UI and never reads Photos or personal archives. `--ui-smoke NEW_PNG_PATH` remains the invented-illustration UI test.

## Local disk image

After acceptance, package the candidate without installing it:

```sh
python3 macos/package_candidate.py /private/tmp/Wamedia.app /private/tmp/Wamedia-local.dmg
```

This produces a read-only DMG containing the app and testing instructions. It refuses to overwrite an existing output and verifies the image checksum. It does not publish a release or replace the installed app. Test the native broker directly from the mounted image as well as from the relocated app. A local ad-hoc candidate is not a substitute for notarization.

## Remaining distribution work

A clean receiving-Mac acceptance run, supported-system matrix, Developer ID/hardened-runtime/notarization pipeline and a reviewed downloadable release remain required. See [distribution milestones](DISTRIBUTION.md). Version 0.17 adds [selectable languages](LOCALIZATION.md). An updater and WhatsApp deletion remain outside scope.

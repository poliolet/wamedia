# First downloadable macOS release

Status: implementation plan with a [0.17 portable, localized local candidate](PORTABLE_BUILD.md). A signed/notarized public download and clean-machine qualification remain pending. Apache-2.0 is adopted; see [licensing](LICENSING.md).

## User experience to deliver

1. Download a signed and notarized disk image from a GitHub Release.
2. Open it, drag Wamedia to Applications and launch it normally.
3. Choose System language, Català, Español or English in Settings. Preserve that choice across launches.
4. Follow a short introduction to creating/selecting a completed encrypted Finder backup and granting Photos access.
5. Extract and verify available photos/videos/GIFs, compare with Photos, review choices and explicitly confirm preservation into Photos or a folder.

No Terminal, Homebrew, Python installation or developer tools should be needed on the receiving Mac. There is no WhatsApp deletion in this release. Optional AI must not be required for extraction, comparison or preservation.

## Baseline blockers and progress

- The legacy `--reviewed-runtime` mode records the build machine's `sys.executable`. The new `--portable-inputs` mode bundles a pinned interpreter and resolves it relative to the app; see its acceptance scope above.
- It compiles for the build machine's architecture and uses ad-hoc signing. A macOS 13 deployment target is not evidence that every workflow and bundled dependency is tested on macOS 13 or Intel.
- Python/native libraries need a complete, pinned, relocatable runtime inventory, license notices and signing treatment.
- `Bridge.start` uses the configured absolute interpreter path. Confinement profiles contain development paths. These must support the shipped layout without expanding access to personal data or permitting extraction networking.
- Version 0.17 includes ca/es/en catalogs, a persistent live selector, localized reports and permission descriptions. See [language behavior and acceptance](LOCALIZATION.md). macOS-owned panels may follow the system language.
- A local disk-image packager exists. A signed binary release pipeline and receiving-Mac acceptance remain pending.

## Increment 1: a portable core candidate

Deliver a separate development candidate containing the interpreter, standard library and pinned extraction dependencies. Resolve the interpreter relative to the bundle, with no build-host path fallback. Pin hashes and record provenance/license inventory. Preserve the private storage location, catalog compatibility, choices and receipts.

Build from a clean checkout with explicit inputs. Audit native load paths, architecture and minimum OS versions; reject references to build directories, Homebrew, external virtual environments and writable runtime modules. Include source LICENSE/NOTICE and all bundled third-party notices. Build and verify the worker/helper confinement around the new layout.

**Acceptance:** move the app to a different directory and run invented encrypted-backup inventory, export, hash verification, cancellation, resume and wrong-password cases without the developer Python environment. Repeat on a clean receiving Mac or VM without Homebrew/Xcode/Python and with a different user account. Launching the main window alone is insufficient. Product-network denial and source-write denial canaries must still pass.

**Support decision:** begin qualification with Apple silicon; do not advertise Intel or a minimum OS based solely on a compile flag. Add a tested Intel artifact or universal binary and test matrix before claiming those Macs are supported. Any excluded architecture/OS must be explicit on the download page.

## Increment 2: complete selectable localization

Deliver Catalan, Spanish and English, with a persistent Settings → Language choice and a System default. Unsupported system languages fall back to English. Show language names in their own language. Resolve the preference before constructing windows. If a safe restart is needed, explain it and let the user restart when idle; never cancel work or automatically close an active review.

Use stable message keys with packaged language resources compatible with the current build process. Translate complete sentences with placeholders and plural rules rather than concatenating fragments. Localize dates, counts and sizes consistently. Keep internal enums, database values, paths, hashes, protocol/error codes and review decisions language-independent.

Required coverage:

- Menus, Settings, onboarding, gallery, inspector, filters, duplicate review and fast review.
- Extraction, progress, pause/resume, comparisons, iCloud consent, preservation plans and receipts.
- Confirmations, empty states, errors with actionable messages, accessibility labels and tooltips.
- Photos permission purpose strings via localized bundle resources; system-owned dialog controls follow macOS behavior.
- Newly generated human-readable reports, help/manual and first-install instructions. Retain prior reports and machine-readable contracts unchanged.
- AI controls and fixed labels if shipped. Model-generated explanations require an explicit language strategy and evaluation; changing the interface language does not prove that inference output is translated.

Retain current C/N/D review bindings initially, with translated shortcut legends and menu commands. Test that text entry, sheets, held keys and command shortcuts retain precedence. Do not silently change existing users' keyboard actions with the language.

**Acceptance:** missing-key, placeholder/plural and untranslated-string checks plus synthetic end-to-end UI checks in each language. Exercise narrow windows, long messages, keyboard review, permission instructions and error paths. Switch languages/relaunch and prove that choices, duplicate representatives, resume positions and receipts are unchanged. Fully translated means all reachable product surfaces, not just the sidebar.

## Increment 3: installable release candidate

Deliver a versioned DMG with the app and Applications shortcut. Choose and keep a stable production bundle identifier before external distribution; explicitly handle any transition from the local development identifier, Photos permissions and existing storage. Do not silently create an empty second archive for existing users.

Sign nested executables/native libraries and the app using Developer ID Application with hardened runtime and secure timestamps, using only the entitlements actually required. Sign before computing any verification manifests affected by signing; verify the final sealed contents. Submit the distribution artifact for notarization and staple/validate the ticket. An ad-hoc or unsigned download does not meet the normal-installation acceptance bar.

**External prerequisite:** an Apple Developer Program membership, appropriate Developer ID identity and locally protected signing/notarization credentials. Do not commit credentials or personal signing-account data. This prerequisite does not block the earlier increments.

**Acceptance:** a browser-downloaded, quarantined DMG passes signature, notarization and Gatekeeper checks on supported receiving Macs. Test first launch, Photos grant/denial/recovery, iCloud opt-in, offline extraction, interrupted operations and upgrading from the previous candidate without data loss. Confirm no dependency installation or Terminal instruction is necessary. Validate the actual signed runtime, not only the earlier unsigned build.

## Increment 4: public beta

Publish only the tested artifact with version, architecture/OS requirements, checksums, license notices, release notes, privacy explanation and installation/user guides in all three languages. Use a release workflow that builds from a reviewed tag and excludes local data, reports, media, models, keys and development configuration. Keep operational evidence outside Git.

For the first beta, manual download-and-replace updates are sufficient if tested to preserve data; an automatic updater is a separate increment. Core use must work without enabling AI or downloading a model. If optional AI is not portable, tested and fully localized, expose it only in development builds until ready.

**Acceptance:** a new user completes download → install → encrypted-backup extraction → comparison → selection → verified preservation using only the app and guide. Publish limitations honestly: unavailable backup references and unresolved Photos coverage never become claims of complete preservation or safe deletion.

## Release gates

- [ ] Relocatable core runtime and complete bundled-license inventory.
- [ ] Validated supported architecture/OS matrix and clean-machine execution.
- [ ] Complete ca/es/en product coverage and persistent language selection.
- [ ] Choices, receipts, duplicates and upgrade/resume preservation checks.
- [ ] Developer ID signing, hardened runtime, notarization and Gatekeeper checks.
- [ ] Tested DMG, three-language guides and artifact privacy audit.
- [ ] Public beta acceptance and reviewed release artifacts.

## Apple references

- [Distribution on macOS](https://developer.apple.com/macos/distribution/)
- [Developer ID](https://developer.apple.com/developer-id/)
- [Notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
- [Packaging](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution)
- [Program enrollment](https://developer.apple.com/programs/enroll/)
- [Localization resources](https://developer.apple.com/documentation/bundleresources/information-property-list/cfbundlelocalizations)

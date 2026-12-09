# Wamedia native app

For everyday use, start with the **[complete user manual in Catalan](../docs/GUIA_USUARI.md)**. This file covers the native architecture, developer build and technical boundaries.

The AppKit app connects the existing confined Python extraction worker and the shared PhotoKit comparison engine. Normal use requires no Terminal or operator. A [standalone 0.17 candidate](../docs/PORTABLE_BUILD.md) can include its own Python runtime; it is not yet a signed/notarized public release.

## Primary Photos workflow

The sidebar preserves the library design while offering two primary steps: **1. Triar fotos** shows only confirmed exact nonmatches from the saved comparison; **2. Revisar selecció** shows all retained choices. The persistent bottom bar offers **3. Guardar a Fotos…** and an alternative folder destination. Bookmark controls remain visible on every thumbnail. With no choices, save actions are disabled but remain discoverable.

A saved comparison opens on confirmed nonmatches when available, otherwise unresolved items, otherwise exact matches. Without a comparison, the app explains how to start one. Unknowns remain in **Pendents de comprovar**; they are never silently promoted to absences. Choices persist across views and search; the selection view explicitly explains that saving covers the whole selection.

Saving still performs a fresh duplicate check with explicit optional iCloud downloads, then presents a separate import plan and confirmation. No library access, import or deletion is triggered by navigation. The installed bundle must be rebuilt and replaced to adopt source changes; version 0.7 distinguishes this workflow from the earlier local build.

## Using the app

1. Open Wamedia. Select an existing archive to resume, or **Nou arxiu** to create a separate archive. Saved comparison reports are available immediately without accessing Photos again.
2. In **Extraure de WhatsApp**, choose the completed encrypted Finder backup folder containing `Manifest.db`. Enter its password in the secure field and choose **Llegir còpia / reprendre**. Resumption requires the same unchanged backup. The password is cleared from the field immediately and never persisted.
3. Choose all pending references, failed/pending references, or a numbered batch. **Preparar exportació** shows the count and upper byte bound before deduplication. **Exportar i verificar** explicitly authorizes the writes. Verified files are preserved on pause or retry.
4. **Pausar** stops the worker and cleans decrypted scratch. Closing the app during work offers pause-and-quit. Reopening and selecting the same archive resumes through the same verification checks. No automatic retry or Terminal launcher is opened.
5. In **Revisar fotos i vídeos**, choose **Comparar amb Fotos**. The archive is reread and hash-verified before the app requests the system Photos permission. The optional checkbox can start this comparison after an explicitly confirmed export. Photos comparison uses only read APIs. A confirmation dialog offers **Incloure originals d’iCloud (permetre descàrregues)**, initially off. Enabling it permits cloud resource reads for this comparison only; it never imports or deletes.
6. Review local photo/video thumbnails using the gallery, filter and search. Cards use friendly names and **Ja són a Fotos**, **Sense còpia exacta a Fotos**, and **Pendent de comprovar** badges; hashes stay in the catalog and detailed report. Double-click or **Veure** opens an in-app Quick Look preview, including video playback. **Mostrar al Finder** reveals the archived file without importing it. **Informe detallat** opens the retained local HTML report. Each comparison creates a new private report.

An exact match requires the complete Photos resource's size and SHA-256. Unconfirmed does **not** mean absent. Unavailable iCloud resources, inaccessible assets, limited permission and resource-read failures limit coverage. Accessible hidden and burst assets are included. Edited or recompressed equivalents can differ byte-for-byte. Reports show their observation time, scan state and library-change flag. The separate preservation workflow below uses explicit, user-confirmed PhotoKit creation requests.

Missing or excluded references remain explicit. A successful export of all available files can still be a partial archive. Archive verification alone does not establish an independent second copy. No deletion or automatic relevance classifier is implemented.

## Runtime and boundaries

- Portable builds (`--portable-inputs`) include a pinned Python runtime and extraction dependencies, resolved relative to the app with no host fallback. The legacy `--reviewed-runtime` build still pins an external build-machine executable and is not portable. Both verify integrity and perform no automatic runtime upgrades. See [portable build and acceptance](../docs/PORTABLE_BUILD.md).
- The native app passes JSONL commands and the secret through a private stdin pipe to `preview/gui_bridge.py`. The broker validates worker sequence/run identifiers, limits message lengths and enforces inventory → plan → confirmation states.
- The existing extraction worker still runs under the deny-by-default macOS confinement profile, with source reads, writes only inside the selected output archive, network-denial canaries, per-file verification and an inherited exclusive archive lease. No backup/crypto dependency is imported into the GUI broker.
- On EOF, pause or termination, the broker terminates/reaps the confined worker before cleaning scratch and releasing the lease. An abrupt OS failure can still leave private scratch until resumption. Core dumps are disabled in the app, broker and worker.
- PhotoKit comparison runs natively without loading media into Python. It uses the same streamed whole-resource hash implementation as the standalone helper, adds cancellable progress, and saves partial coverage on cancellation. Network reads are disabled unless explicitly opted in for that comparison; it never requests library changes.
- The gallery resolves only allowed archive-relative regular media files and rejects redirected paths. Quick Look thumbnails/preview read local exports, never Photos resources or a network URL. Thumbnails are requested as cells appear, cancelled on reuse and kept in a bounded memory cache; macOS may maintain its own Quick Look cache. This is presentation, not a new verification result.
- Existing preview jobs remain in private Application Support storage. The app installation never copies personal archives, reports or credentials into its bundle.

## Offline developer build and tests

Use the reviewed Python executable and an existing installed runtime whose dependency hashes are intact:

```sh
python3 macos/build.py /private/tmp/Wamedia.app --reviewed-runtime /path/to/reviewed/runtime
python3 macos/smoke.py /private/tmp/Wamedia.app
python3 -m unittest discover -s tests -p 'test_gui_bridge.py' -v
python3 -m unittest discover -s tests -p 'test_photos_compare.py' -v
/private/tmp/Wamedia.app/Contents/MacOS/Wamedia --ui-smoke /private/tmp/wamedia-ui.png
```

The build refuses an existing destination, runs a disposable broker startup and verifies the ad-hoc signature afterwards. Python bytecode caching is disabled at interpreter startup with `-B`, before loading bundled modules so runtime use cannot add files to sealed resources. The broker integration fixture checks encrypted inventory/export, pause/EOF, protocol rejection, wrong passwords, resumption/deduplication, failed-reference retry, read-only comparison preparation, altered-output rejection and the signature after runtime use. The UI smoke mode exercises controls and review filters with invented PNG illustrations, validates real thumbnail rendering and safe path rejection, and produces local screenshots; it does not access backups or Photos. The optional `--check-saved-review /private/tmp/ui-state.json` diagnostic only loads saved archive/report metadata and records aggregate UI state, leaving the app open without starting extraction or a Photos scan.

Store build/test execution results and screenshots outside Git. Distribution still requires clean-machine qualification of the portable runtime, bundled dependency-license review for each release, supported-system testing, developer signing/notarization and an update policy. Apache-2.0 is adopted for the project. See the [distribution and localization milestones](../docs/DISTRIBUTION.md). Ad-hoc signing here is only for local execution.

## Select and preserve

Mark **Conservar** on gallery cards; choices persist in a separate private store and can be reviewed with **2. Revisar selecció**. The verified archive can be reviewed without first scanning Photos. Originals and extraction verification records remain read-only.

**Guardar en una carpeta…** first verifies selected source bytes and scans the chosen destination recursively for exact size/SHA-256 matches, regardless of filename. Confirmation displays new/existing counts, destination and required bytes. New copies go in an owned `Wamedia` subfolder; exclusive temporary files, independent read-back, atomic no-clobber linking and final-path read-back prevent silent overwrites and false verification. Per-file receipts persist across interruption; retry scans/reuses completed copies. Symlinks, redirected destinations, source overlap, missing promised reuse and conflicting target bytes stop the operation. A destination on the same device is never certified as independent storage.

**Guardar a Fotos…** prepares only the selected verified items. A fresh scan of accessible PhotoKit resources precedes a second confirmation. Exact matches are reread and reused. Missing resources, incomplete permission or an uncertain previous transaction block affected imports. The plan explicitly distinguishes verified existing copies, importable items within the checked scope, and unresolved items. Extraction remains offline; comparison network reads require their own explicit opt-in.

An optional, initially disabled checkbox permits original-resource downloads from iCloud **for this preservation check**. On macOS 27+, public `PHAssetResource.dataSize` excludes resources of a different known size without reading/downloading them. Unknown sizes are never treated as zero or excluded. Older systems fall back to bounded streamed reads. A network-disabled resource request identifies `networkAccessRequired`; only explicit opt-in retries with network access. Matching requires the complete resource hash and size, not its filename, thumbnail or cloud identifier. Unknown-size read failures block all unresolved candidates; known-size failures block candidates of that size. Downloads may consume time, network and Photos-managed local storage.

Photos saving stages one verified copy at a time in private storage, records a durable import intent before the PhotoKit transaction, then rereads the original resource from Photos and verifies hash/size before recording success. Unknown commit outcomes and failed verification never cause blind reimports or rollback deletion. A future scan can reconcile the recorded intent with an exact resource. Global app import and per-archive leases prevent concurrent Wamedia sessions from saving the same plan independently. **Pausar** waits for an active Photos transaction to return; receipts allow safe reconciliation. Private staging left by an abrupt crash is not an archive or a verified Photos copy.

**Comprovants** shows local folder/Photos receipt counts, including incomplete operations, and can reveal the private records. Receipts describe a prior verification time; destinations are checked again before reuse.

### Coverage and iCloud

PhotoKit exposes the synchronized library's assets, while resource bytes may exist only in iCloud. It does not expose a public content-checksum lookup for arbitrary WhatsApp files. Cloud identifiers identify library objects across devices; they are not content hashes. The import plan covers only resources the system exposes: inaccessible locked/hidden collections, other libraries and unsynchronized content are outside that proof. It never claims global absence from the entire account. Concurrent external Photos changes cannot be made atomic with a third-party scan; changes observed before execution invalidate the plan. Avoid editing/importing the library during a save. Recompressed/edited visual equivalents remain distinct bytes, requiring human review.

Official references:

- [Resource availability: Apple engineering answer](https://developer.apple.com/forums/thread/833066)
- [Explicit resource network access](https://developer.apple.com/documentation/photos/phassetresourcerequestoptions/isnetworkaccessallowed)
- [Public optional resource size, macOS 27+](https://developer.apple.com/documentation/photos/phassetresource/datasize-5lxva)
- [Cloud identifiers](https://developer.apple.com/documentation/photos/phcloudidentifier)
- [Hidden resource visibility](https://developer.apple.com/documentation/photos/phasset/ishidden)
- [PhotoKit creation requests](https://developer.apple.com/documentation/photos/phassetcreationrequest)

Preservation-specific invented checks:

```sh
python3 -B -m unittest discover -s tests -p 'test_preservation.py' -v
xcrun swiftc macos/Localization.swift -swift-version 5 -module-cache-path /private/tmp/wamedia-test-cache preview/photos/PhotosCore.swift macos/Gallery.swift macos/PhotoSaving.swift tests/PhotoSavingTests.swift -o /private/tmp/wamedia-photo-saving-tests
/private/tmp/wamedia-photo-saving-tests
```

The fake library adapter exercises existing/new copies, partial coverage, known/unknown sizes, cancellation, changed libraries, failed rereads and uncertain-commit reconciliation without accessing a real Photos library. Actual PhotoKit import, cloud downloads and supported media decoding need explicit user-selected validation; a fake adapter test does not establish those outcomes.

## Review files without a found exact Photos copy

In **Revisar fotos i vídeos**, choose **Comparar amb Fotos**, optionally enable iCloud originals and confirm **Comparar en només lectura**. **1. Triar fotos** is the primary view of confirmed exact nonmatches. **Sense coincidència trobada** is an additional view containing both proven nonmatches and unresolved items; it does not certify absence. **Pendents de comprovar** holds unresolved items. All filters include photos, videos and GIFs. A finished traversal with unresolved items is explicitly described as incomplete coverage, with the saved reasons and cloud-read count. This also works immediately with saved reports, without downloading or rescanning.

Coverage is per candidate byte size. On macOS 27+, resources with a different public known size are excluded without downloading them. A failed read with a known size blocks negative evidence for that size; an unknown-size failure blocks all unresolved candidates. Cancellation, partial authorization, observed library changes, unreadable unfamiliar resource types, or missing coverage metadata cannot produce negative evidence. Authorization is checked again while producing coverage. Historical reports retain their original unknown status and require a new comparison for this filter.

The scan covers the accessible synchronized library, not every item in the entire iCloud account, other libraries, or unsynchronized/locked collections. An edited or recompressed version can exist despite no exact copy. Avoid editing/importing Photos during the comparison; observed changes make negative evidence unavailable. These are dated comparison results, not deletion approval. A subsequent save always performs its own fresh duplicate and verification checks.

Coverage-only native checks (no Photos access):

```sh
xcrun swiftc -swift-version 5 -module-cache-path /private/tmp/wamedia-test-cache preview/photos/PhotosCore.swift tests/PhotosCoverageTests.swift -o /private/tmp/wamedia-coverage-tests
/private/tmp/wamedia-coverage-tests
```

### Aggregate coverage diagnostics

`Wamedia --coverage-metadata-check NEW_JSON_PATH` counts resource types and uncovered asset categories using metadata only. It requires existing full Photos authorization in that execution context and never prompts for permission, reads resource bytes, downloads originals or mutates Photos. It stores no asset IDs, filenames or images and refuses to overwrite the output. A blocked diagnostic context does not establish that the user denied the installed app permission. Check System Settings and the interactive comparison authorization flow before attributing the problem to user permissions. Diagnostic output is private, not a Git artifact. It does not retroactively explain the precise events of a previous scan.

The scanner records empty resource lists and missing supported visual resources, plus an aggregate resource-type histogram. Unfamiliar raw resource types are compared through the public resource-data API, with the same known-size prefilter, streaming bounds, complete size/hash match and failure coverage rules. Only explicit known audio, adjustment-data and photo-proxy types are excluded; an unfamiliar type cannot be silently skipped. Older reports may have blocked negative coverage solely because a type was absent from a hardcoded allowlist. They remain unchanged; a fresh successful scan is required. Library-change notifications still conservatively block negative conclusions; they are not assumed to mean edits, nor silently ignored as downloads.


### Inspector metadata regression

The inspector explicitly detaches old grid content views when replacing metadata. Removing an NSGridView row alone leaves its text views attached, which can accumulate and overlap after repeated selections. The regression runs off-screen without opening an app window or reading personal data:

```sh
xcrun swiftc -module-cache-path /private/tmp/wamedia-test-cache macos/InspectorMetadata.swift tests/InspectorMetadataTests.swift -o /private/tmp/wamedia-inspector-tests
/private/tmp/wamedia-inspector-tests
```

Keep an in-progress selection session open while preparing this fix. Building a separate bundle does not patch the running app; installation and restart must wait until the user is ready.

## Duplicate review

Since 0.12, an explicit user-selected variant takes priority over resolution ranking; see the 0.12 section below.

Version 0.10 adds **Buscar duplicats…** and **Veure grups**. Confirm visually equivalent static-photo groups before collapsing them. The gallery and fast review then show one image per group: the highest pixel resolution. Group decisions are reversible; preservation writes/verifies one representative. Prior choices remain stored and conflicts require review. See [the review contract](REVIEW.md#duplicate-groups-010) for coverage, migration, pause/resume and safety limits. This update must be installed only after the user authorizes closing their active review session.


### Continuous group review (0.11)

Confirmation and separation advance automatically after a successful save, including **Grup confirmat · Següent**; failure keeps the current group. The final group shows completion without wrapping. **Comparar amb un altre grup…** lets the user inspect two groups together and explicitly unite matching variants. The union retains the highest-resolution representative and existing decisions/receipts; conflicts stay visible and no file is deleted. This manual correction does not loosen automatic similarity thresholds. See the [user walkthrough](../docs/GUIA_USUARI.md#duplicats) and [technical contract](REVIEW.md#group-review-continuity-011). Build separately while a review session is active; installation still requires an appropriate pause and authorization.


### User-selected group variant (0.12)

Clicking a group thumbnail stages the starred representative; **Confirmar aquesta versió · Següent** persists it atomically with confirmation and queue-tail collapse. Pixel resolution remains the initial default, not an override of a human choice. Retention marks/conflicts remain separate. Existing groups can be changed; rescans preserve confirmed choices. Joining groups explicitly starts with the current group's chosen variant and allows another click in the combined preview. No selection, receipt, source file or installed app is changed by building this version. No schema migration is required. See the [user instructions](../docs/GUIA_USUARI.md#duplicats).


## Language selection (0.17)

The globe button and Wamedia → Idioma / Language… offer System/Català/Español/English. Selection persists; an idle main window is rebuilt using the same stored decisions and receipts. See [language documentation and tests](../docs/LOCALIZATION.md), [English guide](../docs/USER_GUIDE_EN.md) and [Spanish guide](../docs/GUIA_USUARIO_ES.md). No data migration is needed.

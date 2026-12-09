# Durable review and optional local labels

The manual workflow is review → keep/reject/doubt → save a confirmed batch → continue. Reject never deletes anything. A mark for retention, an AI suggestion and a dated destination receipt are separate facts.

## Review storage

The private preservation store uses versioned SQLite review decisions keyed by verified digest and size. Legacy true marks migrate to keep; false/absent marks remain pending. A SQLite backup is completed and synced before migration. Legacy choice-table writes are blocked after upgrade; do not run older binaries against the upgraded store. A rollback requires restoring the pre-upgrade store while all clients are closed, after separately preserving later decisions. Same-disk checkpoints are not independent backups.

A session freezes ordered asset IDs and its source filter. Decisions and the next cursor commit together with an idempotency key. A lost response can be replayed. Range marking only changes pending items in the explicit confirmed visible interval. Undo is durable, including the prior session. New filters and AI results never reorder an active fast-review session.

The fast viewer offers C (keep), N (reject), D (doubt), arrows (navigate without deciding), Command-Z (undo), Space (Quick Look playback), Escape (gallery). Decision keys ignore autorepeat, text editing and sheets. The next item appears after durable acknowledgement. Ordinary review starts with pending items; explicitly revisiting keep/doubt/reject/AI views includes those decisions.

## Preserve in sessions

Existing folder and Photos verification engines remain authoritative. Photos preparation can exclude selected items with a dated verified receipt; uncheck that option to revalidate earlier copies. Inconclusive imports go through the existing reconciliation path and are never blindly recreated. Folder evidence is distinct from Photos evidence. Frozen plans, exact duplicate checks and final explicit import confirmation remain required. Saving or undoing a review decision never deletes a destination copy or resets the review cursor.

## Experimental AI boundary

AI is off by default. The optional interface currently reuses an explicitly selected, reviewed Apple Silicon MLX environment containing `runtime/bin/python`; it is not a general runtime installer for arbitrary Macs. The model manifest, dependency versions, prompt and worker form the cache version. Weights can be downloaded only after explicit confirmation, from a pinned public revision, with resumable partial files and complete SHA-256 validation. Weights are not bundled. Review the upstream license before downloading or redistributing.

A batch contains at most twenty explicitly requested assets. Eligible static images are staged after hash verification, resized to metadata-free derivatives in an isolated worker, and inferred without network access. Video, animation, oversized inputs, invalid output and unsupported formats stay visible for manual review. The worker has bounded memory/time and a single global job lease. Partial completed results survive cancellation. Choices remain writable during inference. Pausing and application shutdown reap the worker; disabling does not clear choices.

The suggestions view shows possible memes, never personal relevance or presumed mass forwarding. Hiding suggestions is an explicit, reversible experimental filter. It cannot hide keep/doubt, uncertainty, errors or human-corrected labels. Hidden items do not become reviewed. Human rejection of a category is distinct from a retention decision.

No classifier is promoted to a reliable discard feature without fixed independent labels, adequate positive support, at least 95% observed suggestion precision, no keep decisions among hide candidates, and measured human time savings. The evaluator reports sample sizes, invalid responses and a Wilson interval. A small/absent evaluation is inconclusive. Visual labels do not authorize deletion.

## Checks and rollout

Run Python preservation/review/AI/broker tests, the native keyboard/filter/inspector/Photos-adapter tests, and the bundled synthetic integration smoke. Never run GUI window tests over an active personal review session. Compile into a separate bundle and wait until the user has finished selecting before replacing the installed app or migrating the live store. Then verify retained choices, cursor, keyboard media handling and a small user-confirmed save. Compilation and offscreen checks alone do not establish interactive usability or classification quality.

## Duplicate groups (0.10)

Since 0.12, an explicit user-selected variant takes priority over resolution ranking; see the 0.12 section below.

**Buscar duplicats…** scans verified static archive images locally. **Veure grups** opens possible/confirmed duplicates. Compare all variants, then choose **Són la mateixa imatge · Agrupar** only if the content is the same. Crops, edits, burst variations and uncertain matches should remain separate. The star marks the highest pixel area, then shorter edge, with stable asset-ID tie-breaking; byte size is not a resolution metric. The method does not detect artificial upscaling or promise best photographic quality.

The archive already deduplicates identical file bytes. This extra scan proposes rescaled/recompressed equivalents using oriented sRGB thumbnails, a 64-bit difference hash, colour distance and aspect ratio. Four hash bands limit candidate comparisons; complete-link matching prevents similarity chains. It is a heuristic requiring user confirmation, not evidence of exact identity. Static JPEG/PNG/HEIC/AVIF/WebP are eligible within 64 MiB/100 MP, at least 128 pixels per edge; animation, video, alpha, decode failures and comparison-overflow cases remain separate. The interface reports unsupported/errors/overflow. A zero group count does not prove there are no duplicates.

Confirmed groups show one representative in the gallery and fast review, with a copy count and **Veure còpies**. C/N/D applies to the whole confirmed group atomically, advances only after acknowledgement and supports durable undo. Confirming a group collapses only the unvisited session tail, preserving its cursor and visited prefix. Rescans never silently enlarge a confirmed group. **Mantindre separades** removes grouping, retaining individual decisions as they currently stand; it does not undo decisions taken after grouping. Previously dismissed members stay excluded from future proposals in this version.

Scanning and confirmation do not rewrite previous human decisions. A previous keep mark on a smaller member selects the highest-resolution representative for future preservation. Mixed non-pending decisions flag a conflict, appear as doubt, and block saving until resolved explicitly. Confirmed keep groups emit exactly one selected source to both folder and Photos preservation. A receipt for a smaller variant never proves the larger version was saved. No existing destination copy, export, backup or message is deleted.

Schema 2 adds private features/groups and a scan summary. Before upgrading, a consistent SQLite backup of schema 1 is synced. Old clients fail closed against schema 2; never install/migrate during an active older session. Review marks, action history, receipts and cursor survive migration. Fingerprints are private derived media data and must never be committed or uploaded. Scanning is explicit, synchronous with review, cancellable via the existing pause action and resumable from per-asset checkpoints. It uses no AI, Photos or iCloud. The signed ImageIO helper verifies the expected digest again, reads only the selected source and required system files, cannot write files or use the network, and is killed/reaped on cancellation/timeout.

Developer checks (invented inputs only): `tests/test_duplicates.py`, `tests/DuplicatePresentationTests.swift`, and `macos/duplicates_smoke.py BUILT_APP`. The smoke generates rescaled/edited JPEGs, exercises the real signed broker/helper, confirms a group, checks preserved choices/cursor/undo, verifies a single best-resolution destination copy and checks OS isolation. Offscreen presentation tests open no windows. Interactive acceptance and real-world detector recall remain separate rollout checks.


## Group review continuity (0.11)

Confirming a proposed/already-confirmed group or keeping its members separate advances to the next surviving group **only after the broker's successful completion**. Successor IDs are captured before the mutation so deleting a row cannot skip the following group. Failure (including broker startup failure) cancels pending movement. The last decision shows a completion state without wrapping to an earlier group; Previous remains available.

Conservative complete-link matching, the automatic group-size bound and reserved confirmed/dismissed members can leave visually equivalent variants in separate groups. **Comparar amb un altre grup…** presents a selector and combined labelled thumbnails. Only **Són la mateixa imatge · Unir grups** authorizes an explicit union; the heuristic thresholds are unchanged. This is a manual correction, not a claim that the detector finds every equivalent image.

The broker requires two distinct existing, non-dismissed groups and explicit confirmation. Under the preservation lease and a single SQLite transaction it replaces the two grouping records with one confirmed union, ranks its highest pixel resolution and collapses only the unvisited review tail. Raw decisions, action history, receipts and exports are untouched. Conflicting decisions remain conflicts. External group overlap, stale IDs, missing features, more than 100 members or an oversized response fail before mutation. A queue-write failure rolls back the group replacement too. Rescans preserve the union. Separating a union separates all its members; it does not restore the former two subgroup records or reverse later decisions. No schema migration is required from 0.10.

Regression coverage: `tests/test_duplicates.py`, offscreen `tests/DuplicatePresentationTests.swift`, and `macos/duplicates_smoke.py BUILT_APP` (four invented resolutions, two independently proposed groups, broker union, unchanged raw marks/receipts and one best-resolution copy reused). Never run window smoke tests over an active personal review.


## Explicit group representative (0.12)

The group gallery uses a draft representative distinct from retention choices. A click (including a double-click preview) moves the star. Navigation discards unconfirmed drafts. Confirmation sends an optional member asset ID; the broker rejects foreign/malformed representatives before mutation, then updates representative/state and unvisited queue in one transaction. Failure leaves stored state and navigation intact. Legacy calls without a representative retain their previous behavior. The version uses the existing schema 2 representative field, without migration.

A confirmed manual choice wins over pixel ranking after reopening/rescanning and feeds gallery collapse, fast review, folder plans and Photos input. Raw retention decisions, conflicts, historical receipts and already saved files remain unchanged. In a merge, the UI explicitly defaults to the current group's chosen representative and permits selection from either group; the broker validates membership in the union. Merge calls without a choice still rank by resolution. A user's draft is never saved by separation. Group confirmation does not itself mark pending/rejected groups for retention.

Invented regressions cover smaller-variant selection, invalid member rejection, transaction rollback, reopen/rescan, queue preservation, conflict blocking, separate Photos input and verified folder bytes, historical receipt preservation and explicit merge selection. Offscreen presentation tests cover star movement and draft reset; built-broker smoke covers the packaged path. Interactive acceptance in the installed app remains a separate check; never close an active review for tests.


## Reopening fast review (0.13)

Quick Look's `QLPreviewView.close()` is terminal; its default `shouldCloseWithWindow` closes it when the containing window closes. Fast review retains its controller/window across Gallery/Escape and subsequent resume. It now sets `shouldCloseWithWindow=false`, clears the item on each window close and closes the renderer only when the controller is released. Video auto-start is disabled. Returning after a save reuses a live renderer; no import, decision or receipt is changed by reopening.

The controller is separated from its app actions so `FastReviewLifecycleTests.swift` links the production view with real Quick Look and invented illustrations. The offscreen test simulates the close notification/automatic-close contract (never-shown windows do not emit it), repeats four reopen cycles, resumes after an empty queue and checks controller teardown. The optional `--legacy-auto-close` mode intentionally aborts on renderer reuse; use only in an isolated test process. Run the fixed case normally:

```sh
xcrun swiftc -swift-version 5 -module-cache-path /private/tmp/wamedia-test-cache preview/photos/PhotosCore.swift macos/Gallery.swift macos/ReviewKeys.swift macos/FastReview.swift tests/FastReviewLifecycleTests.swift -o /private/tmp/wamedia-review-lifecycle-tests
/private/tmp/wamedia-review-lifecycle-tests
```

This test does not access Photos, import content or prove the outcome of any personal import. Existing preservation journals remain the evidence for prior imports; do not repeat an import simply because its viewer closed unexpectedly.


## Keyboard focus (0.14)

Informational NSTextFields and read-only NSTextViews can be first responder in Quick Look review. Their class alone does not mean the user is typing. ReviewWindow now suppresses C/N/D only for editable text responders, while retaining sheet, autorepeat and modifier guards. Static labels no longer disable shortcuts. Routing stays scoped to the review window and the controller still rejects decisions while busy/not ready.

The offscreen lifecycle regression also routes real local NSEvents with label focus into a fake action callback, checks C/N/D, editable field editors, read-only text, modifier combinations and repeat suppression. It neither sends OS keyboard input nor writes retention decisions. In older builds, clicking the image moves focus away from the informational label; buttons remain available. No review data migration is needed.


## Comparison refresh (0.15)

Loading a comparison merges fresh Photos evidence with already loaded review decisions, duplicate representatives, AI suggestions and preservation receipts. Only the same archive, relative path, SHA-256 and size can retain personal state. Report data cannot supply decisions or receipts. Reopening/selecting another archive still reloads its store normally. This is a presentation correction with no database migration or import.

`tests/ComparisonReviewTests.swift` exercises kept/rejected items, receipts, confirmed groups, repeated loads, changed content and another archive using invented records. Compile it with `macos/ComparisonReview.swift`; no windows or Photos access are needed.

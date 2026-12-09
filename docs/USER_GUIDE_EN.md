# Wamedia: keep your WhatsApp memories

Wamedia extracts available photos, videos and GIFs from a completed encrypted Finder backup, helps you choose what matters, and saves verified copies to Apple Photos or a folder. **It does not delete anything from WhatsApp.** Version 0.17 is a local development candidate, not yet a signed/notarized public release.

## Choose your language

Use the globe button or **Wamedia → Idioma / Language…** and choose **English**. Apply when no operation or review viewer is active. The language is remembered. Decisions, groups, progress and receipts remain saved. macOS permission dialogs may use the system language.

## Extract or resume

Create a completed encrypted iPhone backup in Finder. In Wamedia, choose an archive or **New archive**, then **Extract from WhatsApp**. Select the individual backup folder containing `Manifest.db`, enter its password locally, and choose **Read backup / resume**. Passwords are not stored.

Choose a batch, all pending files, or failed/pending files. **Prepare export** shows a plan; **Export and verify** writes and rereads each file. **Pause** retains verified files. Resume with the same unchanged backup. Missing, unsupported and failed references remain explicit: exporting all available media does not mean every historical WhatsApp attachment exists in the backup.

## Compare with Apple Photos and iCloud

Choose **Compare with Photos** and grant full Photos access when macOS asks. This comparison is read-only. You may explicitly allow iCloud-original downloads; this can use bandwidth, time and Mac storage.

- **Already in Photos**: a complete resource matched by size and SHA-256.
- **1. Choose photos**: no exact copy found within the scope of the saved check.
- **Unresolved**: availability or coverage did not permit a conclusion. These items may still be in Photos.
- **No match found**: includes both checked nonmatches and unresolved items.

Edited or recompressed images may look identical but have different bytes. Other libraries, unsynchronized content and inaccessible collections are outside the check. Avoid changing Photos during a scan. **Detailed report** shows dated evidence and coverage, with its own language selector.

## Choose what to keep

Use the bookmark on a card or open **Quick review**. Keys are stable in every language: **C** Keep, **N** Do not keep, **D** Unsure, arrows navigate, **⌘Z** Undo and Esc returns to the gallery. “Do not keep” records a decision; it does not delete a file. Decisions and resume points are saved after each successful action. Use **Continue** to resume.

**Reviewed up to here…** shows the exact proposed range before marking pending items as Do not keep. Existing Keep and Unsure choices remain. You can undo the batch. Save your selection in sessions rather than waiting until every item is reviewed.

## Review duplicates and optional AI suggestions

**Find duplicates…** proposes similar still photos without changing selections. **View groups** lets you compare every variant. Click the version to keep (★), then confirm only if they really are the same image. The most pixels is the default, but your choice takes priority. Confirming or keeping separate advances to the next group. Conflicting decisions require review. Grouping does not delete originals.

Local AI is optional and experimental. It suggests possible memes, which you can review in **AI suggestions** or hide from the main gallery. It does not decide what matters or delete anything. Keep and Unsure items remain visible. Its reviewed MLX runtime/model is separate from the core app; do not rely on suggestions to discard memories automatically.

## Save and verify

Open **2. Review selection**, then **3. Save to Photos…** or **Save to a folder…**. Review the plan before confirming. Photos saving performs a fresh duplicate check, reuses exact copies and blocks unresolved cases. Each new copy is reread and verified. Folder saving checks exact duplicates and does not overwrite existing files.

**Saved copies** shows historical verification receipts. Previously verified items are excluded from the next Photos batch by default; deselect pending-only to check them again. If interrupted, resume instead of importing blindly. An uncertain Photos transaction is reconciled before another import.

Before any manual iPhone cleanup, resolve failed or unverified copies, open the important saved media, and establish an independent backup. A local export or old receipt alone is not proof of an independent second copy or completed iCloud synchronization. Wamedia provides no automatic WhatsApp deletion.

## If something is unclear

Pause and read the status or detailed report. For Photos permission, use **System Settings → Privacy & Security → Photos → Wamedia**. Keep error codes for diagnosis; never share backup passwords, personal paths or media publicly. For language behavior and technical boundaries see [Languages](LOCALIZATION.md); the expanded [Catalan manual](GUIA_USUARI.md) contains additional workflow explanations.

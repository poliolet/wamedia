# Wamedia local batch preview

A local macOS preview for **complete attachment-reference inventory and resumable export of photos, videos and GIFs** from one explicitly selected encrypted Finder backup. The catalog counts every reference in the supported WhatsApp schema, including missing and excluded entries. Processing stays on the Mac. This is a testable increment, not the complete v1 application.

## First batch and resume

1. Open `~/Library/Application Support/Wamedia Preview/Launch Wamedia.command` in Terminal. Select the completed backup folder containing `Manifest.db`, not its parent. Keep that backup unchanged for future resumes.
2. Type `NEW`, then `START`. Enter the backup password at the hidden local prompt. No password is stored or passed in command arguments/environment values.
3. Wait for the complete inventory and review the outcome counts and pending bytes. For the first trial, enter `10`, review the plan, then type `EXPORT`.
4. Each completed file is independently verified and committed to the local catalog before proceeding. The terminal prints the archive folder. Files are in `exports/unknown-date/`; the persistent catalog is `catalog.sqlite`.
5. To continue, reopen the launcher, select **the same backup**, type `RESUME`, select the same archive number, then `START` and enter the password again. Previously verified outputs are reread before continuing. Choose another number or `ALL`, then `EXPORT`.

Choices after inventory:

| Input | Result |
| --- | --- |
| `1`–`1000` | Export the next N pending references |
| `ALL` | Process all pending references in internal batches of 100 |
| `RETRY` | Retry failed references and process pending ones |
| `PAUSE` or empty input | Keep inventory and completed exports, then exit |
| Ctrl-C during processing | Stop the worker; keep committed files/catalog for resume |

The summary reports **verified, pending, failed and skipped** separately. `paused` means pending work remains; `partial` means failed or skipped references remain even after all available files have been copied (exit 6). A partial result is never presented as a complete archive. A batch can finish with exit 0 and still have pending references. Inspect the counts, not just the exit code. Missing originals, unsupported types, oversized files, unresolved message/chat relations and rejected media-path values remain explicit outcomes. An unsafe database path is recorded as `unsafe_path` and skipped without normalization, resolution or export; its raw value is not retained. RETRY never promotes these skipped entries. Filesystem escapes/symlinks and ambiguous manifest resolution still stop processing.

New archives use `batch-*` folders under the existing private Jobs directory. Earlier sample exports in `run-*` folders remain untouched and separate; they are not automatically imported into the new catalog. One archive may be open at a time. Do not move or alter its files while running. Keep originals on the iPhone: only one archive copy is verified.

## Verification and safety

- Inventory uses keyset pages of 500 rows, without the old 100-reference sample or 10,000-reference ceiling. It includes null paths. It inventories database references, not unreferenced backup blobs or deleted history.
- The source is read-only. The full manifest and WhatsApp database family are decrypted in private temporary storage; queries permit only attachment identifiers, relationships and paths. No message bodies, contact names, captions or media keys are exported. The persistent private catalog retains attachment paths for resume; decryption keys and decrypted working databases stay in disposable scratch.
- Source index/database-family fingerprints bind the archive to one backup. Each selected media payload is checked for changes during extraction. Resume rejects a different source and rereads all previously verified assets. This is not a full-backup integrity audit.
- Each file is decrypted to an exclusively created temporary file, checked for bounded size, strict padding and supported content signature, hashed, compared with a fresh streaming decryption pass, atomically linked to its generated final name, flushed and reread. Only then is its catalog transaction committed. Exact duplicate contents share an asset but keep their occurrences. A crash between final placement and catalog commit can adopt only an identical existing file; foreign output is never overwritten.
- Inventory and export checkpoints use SQLite transactions with full synchronization. An interrupted inventory resumes after the last committed page. Per-file failures remain recorded; unsafe filesystem paths, ambiguous manifest entries, source changes or resource failures stop processing while retaining verified work. Invalid media-path values in individual database rows are rejected and counted separately.
- The worker retains an inherited exclusive archive lease even if the launcher is killed. macOS Seatbelt denies network and writes outside the archive. Live disposable canaries check read/write/network denials before dependency imports, without attempting to modify the backup.
- Ordinary exit, Ctrl-C, SIGHUP and SIGTERM stop/reap the worker and remove working databases. SIGKILL, power loss or OS failure may leave private scratch until the next locked resume. No secure-erasure guarantee is made. Exports/catalog intentionally persist on cancellation or failure.
- Private directory ownership/permissions, symlink containment and installed runtime hashes are checked. Password entry requires a terminal; echo fallback is rejected. Diagnostics sent by the worker contain aggregate counts and fixed codes, not personal paths or data.

## Bounds and limitations

- Photos/videos/GIFs only: extension candidates `png`, `jpg/jpeg`, `gif`, `webp`, `heic/heif`, `avif`, `mp4`, `mov`, `m4v`, followed by recognized signature checks at export. Audio, documents, extensionless media and thumbnails are explicitly excluded. Signature checking does not prove successful decoding or playback.
- **8 GiB per media file**, **1 GiB manifest**, **512 MiB per chat-family file**. At least 4 GiB free space is needed to start, and each file requires its declared size plus 1 GiB reserve. Worker CPU time is capped at 24 hours. These are per-file/process limits, not a whole-archive disk quota or hard memory quota. The upstream manifest decryption still uses memory proportional to the manifest; media is streamed.
- ISO media detection reads at most 64 KiB and requires a complete initial `ftyp` box with a valid bounded length and aligned brand list, including extended-size headers. Explicit MP4 compatible brands can identify an unknown major brand. Generic `isom` compatibility alone is insufficient for that fallback; known audio-only brands, conflicting recognized media families, unbounded sizes and truncated lists are rejected. Brands are examined only inside the declared box. Existing non-ISO signatures remain unchanged. This classifies declared container compatibility, not codecs, video-track presence or successful playback. See [Apple's ftyp documentation](https://developer.apple.com/documentation/quicktime-file-format/file_type_compatibility_atom) and the [MP4 registration authority](https://mp4ra.org/registered-types/brands).
- Private DB/WAL/SHM derivatives are handled together; declared missing family members and unsupported rollback journals stop explicitly. Source databases are never checkpointed or repaired. The prior bounded, strict-padding/SQLite-integrity handling for stale ChatStorage size metadata remains in use.
- Dates and conversation labels are not reconstructed; generated content-hash filenames under `unknown-date` are intentional. There are no thumbnails/search UI, second-copy workflow, phone cleanup guidance, public package or release.
- CBC verification compares independently decrypted bytes and saved outputs; it does not authenticate the original backup cryptographically. The pinned PyCryptodome wheel has not been independently rebuilt/attested. Seatbelt shares the host kernel and is not a VM.

## Installation and development

### Read-only rejected MP4 diagnosis

`diagnose_mp4.py` is a single-run support tool for rejected MP4 content signatures. It never exports, changes the catalog, opens verified media or opens a terminal window. With an installed runtime, run its script in an existing terminal using the pinned Python interpreter. It asks for the selected backup/archive and local START confirmation, then checks catalog access inside the same read-only sandbox **before** password entry. An unsuccessful preflight exits without requesting a password; there is no automatic retry. Runtime hashes are checked first.

The sandbox permits archive reads and only metadata reads on its ancestor directories, which SQLite needs to resolve the database. Archive writes and sibling-directory contents remain denied. After preflight, one local password entry decrypts private working indexes and at most a 64 KiB prefix of each eligible rejected file, bounded to 1,000 references. The source signature must match the locked archive. Only fixed header classifications and aggregate counts are emitted to a uniquely named private temporary JSON report. Unknown bytes, paths, identifiers and passwords are excluded from the report. SQLite failures include a fixed stage and error class instead of raw exception text.

The diagnostic does not recover rejected files or establish playback validity. Review its local evidence before changing format recognition or using the exporter's RETRY operation. Reports must remain outside Git. To test this tool without personal sources:

```sh
python3 -I -m unittest discover -s tests -p test_diagnostic.py -v
python3 -I -S preview/diagnostic_smoke.py
```

### Offline installation

The offline installer requires validated `.tools/macos-deps` and the pinned Python runtime. It installs isolated runtime files and their hash manifest, without downloading or changing system Python. It refuses to overwrite an existing installation; updates must verify installed hashes and preserve Jobs.

```sh
python3 -I -m unittest discover -s tests -p test_preview.py -v
python3 -I -m unittest discover -s tests -p test_batch.py -v
python3 -I -m unittest discover -s tests -p test_media_detection.py -v
python3 -I -S preview/mp4_retry_smoke.py
python3 -I -S preview/batch_smoke.py
python3 -I -S preview/batch_smoke.py unsafe-paths
python3 -I -S preview/install_local.py
```

Smoke drivers use invented encrypted backups. Generated results are local ignored artifacts and must never be committed, including aggregate results from real sources. Fixture/test drivers are not installed in the user-facing app. Dependency versions and public package hashes are in `locks/macos-preview-dependencies.json`.

The MP4 retry smoke driver first preserves an invented verified PNG, reproduces a major-brand-only rejection in a disposable test worker, then retries with the corrected runtime and checks bytes, hashes, catalog integrity, original verification records and the PNG's inode/modification time. It accepts an optional installed runtime directory as its only argument; all source media and archives remain disposable invented fixtures. A source backup path is never accepted by this driver.

The earlier sample implementation remains in the source tree for regression coverage. The current launcher is `batch_launcher.py`. No claim of general backup compatibility, complete recovery or release readiness follows from the presence of a test harness.

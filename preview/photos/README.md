# Read-only Photos comparison increment

This comparison engine is shared by the [integrated macOS app](../../macos/README.md) and a separately built developer helper. The app provides archive selection, permission, cancellable progress and review. No personal paths or run results belong in this directory or in Git.

`report.py prepare ARCHIVE NEW_OUTPUT_DIRECTORY` locks a verified batch archive, opens its catalog read-only, rereads and verifies each export, and prepares a private hash/size manifest. It does not change exports or the catalog. The output directory must be new; use storage outside the repository.

`build.py NEW_APP_PATH` builds and locally ad-hoc signs the Swift helper using Xcode. It performs invented streaming-hash checks without requesting Photos access. This is local development packaging, not distribution, notarization or publication. No downloaded dependencies are used.

Open the resulting app with two arguments: the absolute private `input.json` path and its output directory. PhotoKit will request macOS Photos authorization. Apple exposes library read access through the `readWrite` authorization level; the helper itself contains no change requests, import, deletion or resource-write APIs. It uses fetches and `requestData` only. It does not require direct filesystem or Full Disk Access to the Photos library.

The helper streams selected complete image/video resources through SHA-256. Matching requires both byte size and digest. Original, alternate, full-size edited and paired resources are considered; audio, adjustment instructions and proxies are excluded. Accessible hidden and burst assets are included. Unfamiliar resource types are also compared via the public resource-data API; unreadable resources retain explicit coverage failures. The standalone helper keeps `isNetworkAccessAllowed` false: unavailable iCloud resources remain explicit outcomes. The integrated app can explicitly opt in to retry cloud-only resources with network access for that comparison; default is off. Known public resource sizes can exclude impossible matches without reading the bytes. Requests larger than the maximum archive size cannot match and are cancelled; requests have a timeout. Partial bytes or failed requests never produce matches. Library changes observed during scanning are recorded. Photos/iCloud background processes may maintain their own library metadata; this tool makes no library mutation request.

The helper writes atomic progress and final JSON into the private output directory. The final result retains only exact-match Photos identifiers/names, counts and coverage, not content or metadata for all nonmatching Photos assets. These results are personal and must never be committed. macOS authorization denial produces a blocked result; the helper never relaunches itself.

`report.py render OUTPUT_DIRECTORY` generates a local searchable/paginated HTML report and JSON. Exact matches are positive evidence of identical bytes in a read Photos resource. **no_exact_match** requires versioned, complete, fully authorized, unchanged-library coverage for that candidate size. Unknown-size read failures block all negative conclusions; known-size failures block their size. Every other unmatched item remains **not_confirmed**. Historical reports without coverage evidence are never promoted to absence. The negative result covers accessible resources at scan time, not the entire iCloud account, inaccessible collections, other libraries or unsynchronized content. Edited/recompressed equivalents can have different bytes. Byte comparison is not perceptual similarity and does not authorize deletion or prove a second independently verified archive copy.

## Development checks

```sh
python3 -I -m unittest discover -s tests -p test_photos_compare.py -v
python3 -I preview/photos/build.py '/private/tmp/Photos Compare Development.app'
```

The Python tests use invented files/catalogs and verify matching, read-only preservation, corruption rejection and HTML/JavaScript safety. The native self-test covers streaming SHA-256, oversize cancellation state, unavailable-resource errors, timeout and explicit cancellation without matching partial bytes; it does not request Photos authorization.

## Primary API references

- [PhotoKit resource manager](https://developer.apple.com/documentation/photos/phassetresourcemanager)
- [Network access option](https://developer.apple.com/documentation/photos/phassetresourcerequestoptions/isnetworkaccessallowed)
- [Authorization access levels](https://developer.apple.com/documentation/photos/phaccesslevel)

Import, deletion and similarity matching remain outside this increment.

The report defaults to **Per revisar (sense coincidència)**: all archive items without a found exact match, including unknowns. The verified-negative subset remains distinct. Completed traversal is not complete coverage; report warnings expose unknown resources and observed library changes without promoting unresolved files to absence.

# Wamedia Archiver

A local-first WhatsApp media archiver for macOS, in development, with a native interface over a Python extraction engine. The product goal is to free iPhone space after users preserve their important WhatsApp media in Photos or another destination without duplicates. Wamedia is open-source software licensed under [Apache-2.0](LICENSE), permitting commercial use and distribution under its terms. See [project licensing](docs/LICENSING.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## Languages and user guides

Wamedia 0.18 supports **Català, Español and English**, with a persistent language selector in Settings. [Language behavior](docs/LOCALIZATION.md) · [English guide](docs/USER_GUIDE_EN.md) · [Guía en español](docs/GUIA_USUARIO_ES.md). The localized standalone candidate remains a local development build, not a notarized public release.

## Com usar Wamedia

**[Obri el manual d’ús complet en català →](docs/GUIA_USUARI.md)**

El recorregut és **extraure → comparar amb Fotos → triar → guardar i verificar**. Pots revisar amb el teclat, reprendre el progrés i guardar per sessions. Wamedia encara no esborra res de WhatsApp.

![Recorregut de conservació de Wamedia](docs/images/recorregut.svg)

- [Començar o reprendre](docs/GUIA_USUARI.md#inici)
- [Quins fitxers no tenen còpia exacta a Fotos / iCloud?](docs/GUIA_USUARI.md#comparacio)
- [Revisió ràpida, tecles i progrés](docs/GUIA_USUARI.md#revisio-rapida)
- [Duplicats i versió de més resolució](docs/GUIA_USUARI.md#duplicats)
- [Guardar a Fotos](docs/GUIA_USUARI.md#guardar-fotos) o [en una carpeta](docs/GUIA_USUARI.md#guardar-carpeta)
- [Comprovants i preparació de la neteja de l’iPhone](docs/GUIA_USUARI.md#espai)
- [Problemes habituals](docs/GUIA_USUARI.md#problemes)

La guia correspon a la versió local de desenvolupament 0.18. No hi ha un instal·lador públic universal; [compilar per a desenvolupament](macos/README.md#offline-developer-build-and-tests) requereix un entorn revisat.

## Current implementation

The [native macOS app](macos/README.md) reads one explicitly selected, completed encrypted Finder backup. It inventories attachment references and exports supported photos, videos and GIFs in resumable batches, retaining a local catalog and per-file verification. It preserves source bytes, deduplicates identical contents and keeps missing, unsupported, unsafe and failed references explicit.

Choose an archive, a backup and an export plan in the app; confirm writes with **Exportar i verificar**. Pause and resume use the same unchanged backup and recheck prior verified outputs. A partial archive is never reported as complete. The older [Terminal launcher](preview/README.md) remains available for development.

The source remains read-only, extraction is offline, passwords are entered locally, and private outputs stay on the Mac. The app never deletes from WhatsApp. Users can mark what to keep and explicitly confirm verified copies into a chosen folder or Photos. The read-only comparison offers an explicit iCloud-originals option and separate filters for files without an exact Photos copy versus unresolved coverage. Automatic relevance decisions remain future work.

The integrated [read-only PhotoKit comparison](preview/photos/README.md) compares a verified archive with locally available Photos resources by complete SHA-256 and size. The app handles permission, cancellable progress and a local thumbnail gallery with filters/search and in-app photo/video preview; it also retains private HTML/JSON reports with explicit coverage limits. The separate selection/preservation flow adds confirmed Photos imports, optional iCloud-original checks, durable receipts and no-clobber folder copies. Deletion remains outside this increment. Local visual duplicate candidates can now be reviewed and explicitly grouped; confirmed groups use the highest pixel resolution by default, or the variant explicitly chosen by the user, for review and preservation. Similarity never silently establishes identity. See the native app guide for coverage limits and confirmation boundaries.

## Repository contents

- `preview/`: macOS launcher, confined extraction worker, offline installer and invented-fixture smoke drivers.
- `macos/`: unified native app, offline local packager and broker integration fixture.
- `src/wamedia_spike/`: shared catalog schema, protocol, redaction and earlier experimental contracts.
- `tests/` and `fixtures/`: executable tests and invented recipes/expectations.
- `locks/macos-preview-dependencies.json`: pinned public runtime artifacts.
- `tools/`: retained synthetic experiment and disabled build-contract helpers.

For the next installable beta and complete Catalan/Spanish/English support, see the [distribution and localization milestones](docs/DISTRIBUTION.md).

The [0.16 standalone candidate build](docs/PORTABLE_BUILD.md) packages its own pinned Python and extraction dependencies. It can be tested locally without a host Python/Homebrew runtime; Developer ID signing, notarization and clean-machine qualification remain pending.

## Development boundary

Git contains reusable code, invented test inputs, dependency declarations and technical documentation. **Do not commit execution results (including aggregate or synthetic reports), personal data, backups, catalogs, credentials, media, screenshots, private operational notes or machine inventories.** Authored documentation diagrams in `docs/images/` are allowed when they contain only generic explanations, no media or execution results, and are labelled as illustrations. Generated reports stay in ignored local storage; personal project evidence belongs outside this repository.

The preview reuses `iphone-backup-decrypt` and PyCryptodome from validated offline artifacts. Cloning alone does not provision them. Run the focused tests described in the preview guide after provisioning; historical Linux helpers may require separate platform artifacts and confinement.

The product is under development. The source is available under Apache-2.0. Distributing an application bundle requires review of the exact bundled dependencies and packaging/update process. Local builds are ad-hoc signed; no universal installer, Developer ID signing, notarization or automated binary release is configured by this repository.

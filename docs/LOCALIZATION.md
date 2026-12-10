# Languages in Wamedia 0.18

Use the **gear button** in the toolbar or **Wamedia → Settings…** (⌘,) to choose **System language**, **Català**, **Español** or **English**. The choice is remembered across launches. System language uses the first supported language in the macOS preference list, with English as fallback.

Settings has a General section containing the language preference. **Apply** commits the selection; **Cancel**, Escape or closing the window leaves it unchanged. The gear button opens the same settings window as the menu.

Applying a language refreshes the main window immediately. Finish or pause active operations and close quick-review, duplicate-review and preview windows first. The selector does not interrupt work, restart extraction, change a decision, import media or delete anything. The current archive, saved comparison, filter and search are restored; saved review queues and receipts retain their original identities. Resume quick review with **Continue**.

The native interface includes translated navigation, extraction, comparison, preservation, duplicate review, quick-review keys, experimental AI controls, accessibility labels, safety explanations and error messages. Number/date formatting follows the selected language. **C**, **N**, **D**, arrows and ⌘Z keep the same actions in every language; translations never become protocol or decision identifiers.

Detailed reports open as a new private temporary presentation in the selected language and have their own language picker. Historical comparison evidence and report files are not rewritten. Their coverage and exact-match conclusions do not change with language. Report technical JSON, filenames, error codes, original model explanations and user content stay in their original form. AI category names are translated; the model explanation is explicitly labeled as original-language content.

macOS-owned panels and permission prompts can follow the system/per-app macOS language rather than the live Wamedia selector. The bundle supplies Catalan, Spanish and English Photos permission descriptions via `InfoPlist.strings`. Changing language grants no permission and starts no Photos scan.

## Maintaining translations

`macos/Localization/catalog.json` is the shared source of UI and report strings. `L(key, arguments...)` performs one-pass substitution of numbered placeholders. Runtime values are not interpreted as further placeholders. Catalog entries have `ca`, `es`, `en`; `.one` variants are supported for first-argument singular counts. Unknown system languages fall back to English.

Keep technical values outside `L()`: operation names, decision IDs, database keys, relative paths and verification states must remain stable. Localize presentation at its boundary. Add a catalog entry and tests whenever a new user-facing message is introduced. Built resources include the catalog, report template and localized permission descriptions, covered by the existing app signature/runtime manifest.

```sh
python3 -B -m unittest discover -s tests -p test_localization.py -v
xcrun swiftc -module-cache-path /private/tmp/wamedia-test-cache macos/Localization.swift tests/LocalizationTests.swift -o /private/tmp/wamedia-localization-tests
/private/tmp/wamedia-localization-tests "$PWD"
```

A built candidate supports invented-data checks (no personal archive or Photos access):

```sh
/path/to/Wamedia.app/Contents/MacOS/Wamedia --language-window-smoke /private/tmp/wamedia-language
/path/to/Wamedia.app/Contents/MacOS/Wamedia --ui-smoke /private/tmp/wamedia-english.png --test-language en
```

The first exercises the real window replacement in ca → es → en → ca, persistence and busy guards, with invented decisions/receipts. The second runs the existing gallery/extraction/preview smoke in the selected language; use ca/es/en separately. Test output and execution results belong outside the public repository. These checks do not claim independent linguistic proofreading, every supported macOS version, a real Photos import, or notarization.

# Runtime dependencies

`macos-preview-dependencies.json` records pinned package versions, public distribution URLs and package hashes for the offline macOS preview. These are build inputs, not user data or execution results.

Provision and validate these artifacts outside the app before offline installation. Native wheel hashes identify artifacts; they do not prove independent source-to-binary reproducibility. No runtime downloads are permitted during backup processing.

Private acquisition observations, execution logs, historical authorizations and machine-specific build reports are local operational records and must not be committed here.

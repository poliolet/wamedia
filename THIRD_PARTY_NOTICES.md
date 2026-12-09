# Third-party components and distribution boundaries

Wamedia project materials are licensed under [Apache-2.0](LICENSE), except where separate terms are identified. External components retain their own licenses. The project license does not relicense dependencies, system frameworks or model weights.

## Extraction dependencies

The public dependency lock pins these versions; the source repository does not contain their wheels or installed runtimes.

| Component | Pinned version | Terms in the pinned distribution | Notice handling |
| --- | --- | --- | --- |
| iphone_backup_decrypt | 0.9.0 | MIT, with BSD-3-Clause code in google_iphone_dataprotection.py | Preserve the complete upstream license, including both notices. |
| PyCryptodome | 3.23.0 | BSD-2-Clause and public-domain code | Preserve applicable license and copyright/author notices. |

Unmodified upstream notice files from these pinned distributions are retained in `third_party/licenses/`. They describe the external components, not the licensing of the whole application. These terms permit commercial use subject to their conditions and do not themselves require Wamedia to use a copyleft project license.

- [iphone_backup_decrypt upstream license](https://github.com/jsharkey13/iphone_backup_decrypt/blob/master/LICENSE.txt)
- [PyCryptodome license](https://www.pycryptodome.org/src/license)

## Python and platform frameworks

The legacy development packager uses an already reviewed local Python runtime and Apple system frameworks. The portable candidate packages the pinned python-build-standalone distribution declared in `locks/macos-portable-python.json`, preserving its runtime notices from the matching full distribution in the generated app. Python and the libraries linked into that exact runtime retain their upstream terms; Apache-2.0 does not replace them. The source repository contains no interpreter archive. Neither build supplies a standalone universal Python installer. If a release bundles Python or native dependencies, include the notices and satisfy the terms of that exact distribution. Apple SDK/system framework permissions, signing and App Store distribution are separate from the project source license.

## Optional AI experiments

The repository contains optional code and public download manifests for Qwen and Gemma experiments. It contains no model weights, user labels, personal images or inference results. Models are downloaded separately and are not relicensed by the project.

- Qwen: review the upstream and conversion license/model card for the exact revision in `experiments/local_labels/model-manifest.json` before enabling redistribution. This document does not certify every model artifact or transitive runtime license.
- Gemma: [Gemma terms](https://ai.google.dev/gemma/terms) and associated use restrictions apply to the model. Do not describe Gemma weights as Apache-licensed merely because the application uses Apache-2.0.
- The experimental Python lock contains additional packages. Their exact licenses and native/transitive notices require a separate release inventory if shipped. They are not vendored here.

The core dependency review above is not a full legal clearance of a future commercial binary or optional model bundle.

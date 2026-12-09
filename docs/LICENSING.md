# Project licensing proposal

**Status: proposal only, not adopted.** This repository remains private. There is no project LICENSE grant yet. Third-party components retain their own licenses.

## Recommended: Apache License 2.0

Apache-2.0 allows commercial use, modification, redistribution and selling copies. It includes an explicit contributor patent license (subject to its terms), requires preservation of applicable notices and identification of modified files, and does not grant trademark rights. A paid application, support and separately licensed extensions can coexist with Apache-licensed source.

The trade-off is that other people can also redistribute and sell forks, including proprietary modifications, subject to the license conditions. Apache-2.0 does not require downstream changes to be published. Selling an open-source app is allowed; exclusive commercial use cannot be reserved while giving others ordinary open-source rights.

The official app can compete through its trusted distribution, signing/notarization, updates, usability and support. This proposal is not permission to use third-party trademarks and does not select a trademark policy for the project.

## Alternative: Mozilla Public License 2.0

MPL-2.0 also permits commercial distribution, but distributed changes to covered files must remain available under MPL. It permits combination with separate proprietary files. Choose this if preserving openness of modifications to the existing code is more important than a fully permissive license. It does not prevent competitors from selling compliant forks.

## Before adopting and publishing

1. Select the license and confirm authority to license the project contributions and brand assets.
2. Add the unmodified official license text and accurate applicable notices; update this document and README to state the adopted license.
3. Keep third-party notices and terms separate from the project license. Do not apply a blanket project license to external dependencies or model weights.
4. Review the exact release package, including Python, native libraries and optional AI dependencies, before distributing a signed binary. A source publication does not certify binary distribution readiness.
5. Publish only after explicit approval. This proposal does not change repository visibility.

## Primary sources

- [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- [Apache: applying the license](https://www.apache.org/legal/apply-license)
- [Mozilla MPL 2.0 FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/)
- [GitHub: licensing a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

# Synthetic fixture provenance

Every byte is invented locally by `src/wamedia_spike/fixtures.py`. No downloaded
media, backup, message, device identifier or personal hash is used. Hashes computed
in tests identify synthetic bytes only and are excluded from shareable reports.

PNG: 1×1 RGB black pixel, PNG chunks with CRC32 and zlib scanline. JPEG: 1×1
baseline grayscale neutral pixel with unit quantization, single-symbol DC/AC
Huffman tables and zero DC/EOB entropy. GIF: 1×1 two-color palette and LZW
clear/index/end codes. Structure is tested; independent JPEG/GIF decoding is
`not_run`. The video-like payload has an ftyp prefix and explicit synthetic
copy-only marker: it is not a decodable video and never proves video support.

Two byte-identical PNG files have three occurrences. Another same-basename file
contains distinct JPEG bytes. Additional references cover missing originals,
thumbnail-only data, extensionless GIF, unsupported bytes, traversal and a symlink
outside the synthetic source but still inside job-owned workspace storage.
Absolute paths, NUL and collisions are supplied directly by negative tests.

SQLite and plist structures are invented adapter contracts, not a representation
of a supported WhatsApp/iOS schema. Privacy trap columns exist only to prove that
allowlisted attachment queries do not read them. Supported-empty and unsupported
schemas are separate databases. All database content is deterministic; tests
compare two independent generated trees. Generation refuses existing roots.

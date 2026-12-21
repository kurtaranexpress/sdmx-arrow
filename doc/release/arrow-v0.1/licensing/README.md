# Overlay-only third-party license inventory

[Project license](../../../../ARROW-LICENSING.md) — EUPL-1.1 for original
Arrow contributions. The full text is in the root LICENSE and here.

| Dependency | License and notices |
| --- | --- |
| Apache.Arrow, Apache.Arrow.Compression, Apache.Arrow.Scalars 23.0.0 | [Apache-2.0](Apache-Arrow-LICENSE.txt), [ASF NOTICE](Apache-Arrow-NOTICE.txt) |
| K4os.Compression.LZ4, K4os.Compression.LZ4.Streams 1.3.8 | [MIT](K4os-Compression-LZ4-MIT.txt), [original LZ4 BSD-2-Clause](LZ4-BSD-2-Clause.txt) |
| K4os.Hash.xxHash 1.0.8 | [MIT](K4os-Hash-xxHash-MIT.txt), [original xxHash BSD-2-Clause header](xxHash-original-header.txt) |
| ZstdSharp.Port 0.8.8 | [MIT](ZstdSharp-MIT.txt), [original Zstandard BSD-3-Clause](Zstandard-BSD-3-Clause.txt) |

The earlier integration artifact's seven managed dependency DLLs were
compared to the actual NuGet cache. The three Arrow package license texts
matched their recorded package-member SHA-256. K4os metadata lacks a source
commit; the release-tag source licenses are used, not claimed as evidence
of reproducible binaries. Additional source/port notices are retained.
See [catalog.json](catalog.json) for pinned provenance and notice digests.

Before distribution, test the final exact overlay:

```sh
python3 doc/release/arrow-v0.1/licensing/verify.py PATH_TO_TESTED_OVERLAY.zip
```

Include the license texts in the outer distribution with the matching
installer, overlay and complete corresponding source/build instructions.
Do not modify the strict inner overlay. This inventory does not cover the
stock NSIWS runtime, SQL Server, .NET, container bases or any browser demo.
This is an inventory, not a legal clearance or publication approval.

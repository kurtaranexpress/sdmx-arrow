# Contributing

Thank you for your interest. SDMX Arrow is independent experimental work;
please read the scope and safety notes in the [README](README.md) first.

> **Open before publication:** how contributions are licensed (for example a
> Developer Certificate of Origin sign-off) has not been decided by the owner.
> Until it is, please open an issue before sending a pull request.

## What is in scope

- **v0.1 is frozen** apart from fixes. It targets exact stock NSIWS 10.16.0
  on .NET 10 and the public-data-only deployment mode.
- New capabilities (for example wider dictionaries, SDMX 3.0 multiple measures, more query
  shapes) go to a later version and need a change to the
  [wire specification](doc/spec/SDMX-ARROW-FLAT-V1.md) first.
- Changes that weaken a safety rule are not accepted: fail closed on any
  unsupported shape, never round a value, write the end-of-stream marker only
  after a fully successful response, and offer no Arrow on hosts with access
  control.

## Build and test

Requires the .NET 10 SDK and Python 3.10 or newer; no NSIWS checkout,
database or credentials. The commands are in the README under
[Build and test](README.md#build-and-test-source-only). Every change must keep
all `ARROW_CORE_TEST` and `ARROW_WRITER_TEST` lines passing.

## Code style

- Conventional .NET formatting, defined in `.editorconfig`. Check with:

  ```sh
  dotnet format whitespace --folder extensions/arrow --verify-no-changes
  ```

- English comments that explain why, not what. Public and contract-relevant
  members carry XML documentation.
- The core (`extensions/arrow/core`) must not reference NSIWS, DataRetriever,
  the Mapping Store or SDMXSource runtime assemblies.

## Comment-only and formatting changes

The `Non-behavioral change check` workflow builds the base and the changed
branch without debug symbols and compares the assemblies byte for byte.
Identical assemblies prove that behaviour and output did not change. A
change that alters an assembly is a behavioural change and needs the full
review and acceptance path.

## Data and privacy

Use only synthetic, invented data in tests, examples, issues and benchmarks.
Never include real or unpublished statistics, personal data, credentials,
connection strings or internal host names. Report a security problem
privately to the owner, not in a public issue.

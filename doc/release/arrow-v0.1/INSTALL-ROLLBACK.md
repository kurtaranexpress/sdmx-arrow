# Experimental v0.1 installation and rollback

This is a separate, opt-in plug-in for exact stock NSIWebServiceCore 10.16.0
(.NET 10), not an official Eurostat release. Never deploy on a production,
protected, embargoed or preview system. The release evidence identifies
the exact platform and baseline binary inventory; a matching version
number alone does not qualify an installation. The stock host's known
dependency advisories are not fixed by Arrow.

## Preconditions

* Use an isolated, already-public example deployment. All mapped data,
  attributes, structures and unused codes in eligible codelists must be
  public and already published. Verify this independently.
* Keep the existing working host, configuration and database backed up.
  Never disable existing authorization, embargo or access controls in order
  to make Arrow available. A private .NET load context is not a sandbox.
* Use the overlay package with its matching SHA-256 and the installer of the
  same release; do not unpack and modify the inner overlay.

## Side-by-side installation

Stop the stock service; make an independent local copy with the installer:

```sh
python3 overlay.py install /path/to/stock overlay.zip /path/to/arrow-candidate
```

The target must not exist, and must not be inside the stock directory.
The copy belongs to the account that runs the installer, and on Windows it takes
the access rights of its new folder. Set the owner and the rights as on the
stock host before use, because it holds the same configuration files. Links in
the stock directory are refused.
The installer verifies the entire required binary inventory and payload
hashes and refuses nonmatching stock. NuGet libraries must be the exact
files. The 22 libraries that are compiled from the NSIWS source may come from
another build of the same source: their names, references, constants and code
must be equal, only traces of the build (folder, commit, time, module id) may
differ. The message then says how many files were accepted this way.

A refusal names the first files that differ. Usual reasons: another NSIWS
version, an added or removed plug-in, a source change, or a .NET SDK that
compiles the same source to other code. In the last case build the package
beside your own host (`overlay.py build`). Packages of 0.1.0 and 0.1.1 carry
no such description and fit only the build they were made on.

The installer does not start the service or
configure the network. Keep config files private and ensure the candidate's
absolute paths and service identity refer to the intended public data
store, as appropriate for the operating system.

Only if the existing host already serves exclusively published public data
and has rule authorization and policy disabled, explicitly confirm this
scope in its JSON configuration. For example, a separate
`config/arrow-public-data.json` can contain:

```json
{
  "arrowExtension": { "publicDataOnly": true }
}
```

The effective `authorization:enabled` value must explicitly be false in
`config/*.json` or the environment (not in `appsettings.json`, which the host
reloads while it runs); `estat.sri.ws.policymodule` in effective appSettings
must explicitly be false. Do not change an enabled control to satisfy the gate.
Unclear or missing flags mean the installation is not qualified. There is
no override. Restart after configuration changes.

Start only the candidate service, ask for any data once, and check the decision
in its log:
`ARROW_EXTENSION access_policy=offered reason=confirmed-public-data-only`.
Check the normal formats and then request
`Accept: application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd`.
Use only a query known to fit the flat SDMX 2.1 scope. Validate the content
type, exact values, successful HTTP completion and explicit Arrow EOS marker.
A rejected host offers no Arrow format; an otherwise permitted Arrow-only
request normally receives 406. Do not treat HTTP 200 alone as a successful stream.

## Rollback

Stop the candidate. Switch the service/site/container back to the untouched
stock runtime with its original configuration and settings; restart and
verify ordinary SDMX queries. Leave the stock service's data and configuration
intact. The installer does not migrate the database. Retain the separate
candidate copy for diagnosis or remove it after stopping it. Use the platform's
normal service management, not production automation in this repository.

The exact accepted artifact and scope must be recorded before sharing.
The source and the license notices are in the repository at the tag of the
release. Neither packaging nor these steps constitute
publication, production or legal approval.

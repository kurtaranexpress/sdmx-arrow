# Security

SDMX Arrow is independent experimental work with no production support.
Version 0.1 is meant only for installations that serve published, public data.

## Supported versions

| Version | Status |
|---|---|
| 0.1.x | Experimental; fixes on a best-effort basis |

## Reporting a problem

Please do not open a public issue for a security problem. Use GitHub's
private vulnerability reporting instead: the **Security** tab of this
repository, then **Report a vulnerability**. Describe the affected version,
platform (Linux, Windows IIS or Kubernetes) and the steps to reproduce,
using fictional data only.

You will get an answer on a best-effort basis; there is no guaranteed
response time.

## What is in scope

- The Arrow plug-in, its bootstrap and the encoder in `extensions/arrow`
- The installer and rollback tooling (`overlay.py`)
- The start-up access gate (`HostAccessPolicy`)

Problems in the NSI Web Service itself, its dependencies or its
configuration belong to the host's maintainers. The stock NSIWS 10.16.0
baseline has known upstream dependency advisories (10 packages, two with
High findings); SDMX Arrow does not fix them.

## What the plug-in does and does not protect

- It offers Arrow only when the operator confirms that all mapped data and
  structures are public, and only when rule authorization and the policy
  module are explicitly off. Otherwise no Arrow format is offered.
- That confirmation is an assertion by the operator, not a classifier.
  Never point the plug-in at protected, embargoed, preview or unreleased data.
- Never switch off an existing access control to make Arrow available.
- Role, embargo, structural-confidentiality and cache isolation are not
  supported in version 0.1.

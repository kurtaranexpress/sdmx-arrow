#!/usr/bin/env python3
"""Offline licensing inventory check; doesn't assert legal clearance."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(overlay, root):
    catalog = json.loads((root / "catalog.json").read_bytes())
    with zipfile.ZipFile(overlay) as z:
        manifest = json.loads(z.read("manifest.json"))
        require(manifest["schema"] == 3 and manifest["host"] == "NSIWebServiceCore/10.16.0",
                "Unexpected overlay schema or host")
        require(len(manifest["packages"]) == len(set(manifest["packages"])),
                "Duplicate package identity")
        require(set(manifest["packages"]) == set(catalog["package_notices"]),
                "Package closure changed: review licensing inventory")
    notices = {catalog["project_notice"]}
    for entries in catalog["package_notices"].values():
        require(bool(entries), "Package without notices")
        notices.update(entries)
    require(notices == set(catalog["notices"]), "Notice coverage mismatch")
    require(catalog["project_license"] == "EUPL-1.1", "Unexpected license decision")
    for name in sorted(notices):
        path = root / name
        require(path.is_file() and not path.is_symlink(), f"Missing notice: {name}")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == catalog["notices"][name]["sha256"],
                f"Changed notice: {name}")
    return len(manifest["packages"]), len(notices)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2, "Usage: verify.py OVERLAY.zip")
        packages, notices = verify(Path(sys.argv[1]), Path(__file__).resolve().parent)
        print(f"License inventory OK: {packages} third-party packages, {notices} notice texts; not legal clearance")
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        sys.exit(f"License inventory refused: {exc}")

#!/usr/bin/env python3
"""Experimental, exact-baseline, side-by-side Arrow runtime overlay.
Build from trusted publish outputs; install only a trusted CI artifact.
No original application files or database objects are modified.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import zipfile

DEPS = "NSIWebServiceCore.deps.json"
PLUGIN = "Plugins/Nsiws.Arrow.Bootstrap.dll"
PRIVATE = "Plugins/Nsiws.Arrow.Private"
IMPLEMENTATION = "Nsiws.Arrow.dll"
CORE = "Nsiws.Arrow.Core.dll"
HOST = "NSIWebServiceCore/10.16.0"
ROOTS = {"Apache.Arrow": "23.0.0", "Apache.Arrow.Compression": "23.0.0"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files(root):
    result = {}
    for p in root.rglob("*"):
        require(not p.is_symlink(), "Symlinks are unsupported")
        if p.is_file():
            result[p.relative_to(root).as_posix()] = p
        else:
            require(p.is_dir(), "Special files are unsupported")
    return result


def safe_path(name):
    p = PurePosixPath(name)
    require(not p.is_absolute() and str(p) == name and
            all(x not in ("", ".", "..") and ":" not in x and "\\" not in x for x in p.parts),
            "Unsafe archive path")
    return p


def private_assets(deps):
    """Select only the managed runtime closure of Arrow packages.
    
    No shared SDMX assemblies or native/runtime-specific assets are packaged.
    Reject unsupported layouts instead of changing the stock host graph.
    """
    require(len(deps["targets"]) == 1, "Expected a framework-dependent publish")
    target = next(iter(deps["targets"].values()))
    pending = [f"{k}/{v}" for k, v in ROOTS.items()]
    reached, names = set(), set()
    while pending:
        key = pending.pop()
        if key in reached:
            continue
        reached.add(key)
        require(key in target and deps["libraries"][key]["type"] == "package",
                "Missing or non-package Arrow dependency: " + key)
        require(not key.lower().startswith(("estat.", "org.sdmxsource", "sdmx")),
                "SDMX assemblies must be shared with the host")
        entry = target[key]
        require(not any(entry.get(kind) for kind in ("native", "runtimeTargets", "resources")),
                "Unsupported native or runtime-specific dependency: " + key)
        for asset in entry.get("runtime", {}):
            path = safe_path(asset)
            if path.name == "_._":
                continue
            require(path.suffix.lower() == ".dll", "Non-managed runtime asset")
            require(path.name.lower() not in {n.lower() for n in names}, "Private asset collision")
            names.add(path.name)
        pending.extend(f"{k}/{v}" for k, v in entry.get("dependencies", {}).items())
    require({"Apache.Arrow.dll", "Apache.Arrow.Compression.dll"} <= names,
            "Missing Arrow assemblies")
    return sorted(names), sorted(reached)


def validate_payload(names):
    require(PLUGIN in names and f"{PRIVATE}/{IMPLEMENTATION}" in names and
            f"{PRIVATE}/{CORE}" in names and
            f"{PRIVATE}/Apache.Arrow.dll" in names and
            f"{PRIVATE}/Apache.Arrow.Compression.dll" in names, "Incomplete payload")
    for name in names:
        p = safe_path(name)
        require(name == PLUGIN or
                (str(p.parent) == PRIVATE and p.suffix.lower() == ".dll" and
                 not p.name.lower().startswith(("estat.", "org.sdmxsource", "sdmx", "nsiwebservicecore"))),
                "Unexpected payload file: " + name)


def baseline_files(base):
    """Inventory the binary files and host dependency manifest covered by schema 3.

    Application configuration and logs remain local and are not identity pins.
    """
    return {name: p for name, p in base.items()
            if name == DEPS or p.suffix.lower() in (".dll", ".so", ".dylib")}


def build(stock, published, bootstrap, archive):
    base, extra = files(stock), files(published)
    original = json.loads(base[DEPS].read_bytes())
    require(any(HOST in target for target in original["targets"].values()), "Wrong NSIWS version")
    deps = json.loads(extra["Nsiws.Arrow.deps.json"].read_bytes())
    paths, packages = private_assets(deps)
    require(set(paths) <= extra.keys(),
            "Missing published assets: " + ", ".join(sorted(set(paths) - extra.keys())))
    payload = {f"{PRIVATE}/{name}": extra[name].read_bytes() for name in paths}
    require({IMPLEMENTATION, CORE} <= extra.keys(), "Missing implementation or core assembly")
    payload[f"{PRIVATE}/{IMPLEMENTATION}"] = extra[IMPLEMENTATION].read_bytes()
    payload[f"{PRIVATE}/{CORE}"] = extra[CORE].read_bytes()
    payload[PLUGIN] = bootstrap.read_bytes()
    validate_payload(payload)
    require(not payload.keys() & base.keys(), "Asset collision with stock")
    require(not (stock / PRIVATE).exists(), "Private directory already exists")
    baseline = {name: digest(p.read_bytes()) for name, p in baseline_files(base).items()}
    manifest = {"schema": 3, "host": HOST, "stock": baseline, "packages": packages,
                "payload": {name: digest(data) for name, data in payload.items()}}
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
        for name, data in sorted(payload.items()):
            z.writestr("files/" + name, data)
    print(f"Isolated overlay built: {len(payload)} files; {len(baseline)} exact-baseline hashes")
    print("Arrow private package closure: " + ", ".join(packages))


def install(stock, archive, target):
    stock, target = stock.resolve(), target.resolve()
    require(stock != target and stock not in target.parents and target not in stock.parents,
            "Target must be a separate directory")
    require(not target.exists(), "Target already exists")
    base = files(stock)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "Duplicate ZIP entry")
        manifest = json.loads(z.read("manifest.json"))
        require(manifest["schema"] == 3 and manifest["host"] == HOST, "Incompatible package")
        hashes = manifest["stock"]
        require(DEPS in hashes and "NSIWebServiceCore.dll" in hashes, "Missing baseline identity")
        actual = baseline_files(base)
        require(set(actual) == set(hashes),
                "Baseline mismatch: runtime binary inventory differs; refusing installation")
        require(all(digest(actual[name].read_bytes()) == h for name, h in hashes.items()),
                "Baseline mismatch; refusing installation")
        payload = manifest["payload"]
        require(set(names) == {"manifest.json"} | {"files/" + name for name in payload},
                "Unexpected archive entries")
        validate_payload(payload)
        contents = {}
        for name, hash_value in payload.items():
            safe_path(name)
            data = z.read("files/" + name)
            require(digest(data) == hash_value, "Invalid payload digest")
            contents[name] = data
        require(not contents.keys() & base.keys(), "File collision")
        require(not (stock / PRIVATE).exists(), "Private directory already exists")
    # Atomic rename from a private staging directory; preserve source and all
    # existing config locally. Never deploy automatically or expose the copy.
    with tempfile.TemporaryDirectory(prefix=".arrow-install-", dir=target.parent) as tmp:
        staged = Path(tmp) / "runtime"
        shutil.copytree(stock, staged)
        for name, data in contents.items():
            p = staged / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        require(not target.exists(), "Target appeared during installation")
        staged.rename(target)
    print(f"Installed {len(contents)} overlay files into separate runtime; stock untouched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command, arguments in (("build", ("stock", "published", "bootstrap", "archive")),
                               ("install", ("stock", "archive", "target"))):
        sub = subs.add_parser(command)
        for arg in arguments:
            sub.add_argument(arg, type=Path)
    a = parser.parse_args()
    try:
        if a.command == "build":
            build(a.stock, a.published, a.bootstrap, a.archive)
        else:
            install(a.stock, a.archive, a.target)
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as e:
        parser.exit(1, f"Overlay refused: {e}\n")

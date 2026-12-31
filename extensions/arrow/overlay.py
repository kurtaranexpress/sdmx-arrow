#!/usr/bin/env python3
"""Experimental, side-by-side Arrow runtime overlay for one stock host version.
Build from trusted publish outputs; install only a trusted CI artifact.
No original application files or database objects are modified.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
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


def is_link(p):
    """Also a Windows junction, which is_symlink does not report: any name that stands for another."""
    return p.is_symlink() or bool(getattr(p.lstat(), "st_reparse_tag", 0) & 0x20000000)


def files(root):
    result = {}
    for p in root.rglob("*"):
        require(not is_link(p), "Symlinks and other links are unsupported")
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
    """Inventory the binary files and host dependency manifest that identify the host.

    Application configuration and logs remain local and are not identity pins.
    """
    return {name: p for name, p in base.items()
            if name == DEPS or p.suffix.lower() in (".dll", ".so", ".dylib")}


# ---- A rebuilt .NET assembly or a changed one? ----
# Two builds of the same source are never the same file: the compiler writes the
# folder of the sources, the commit, a new module id and a time stamp into it.
# `fingerprint` hashes everything else: names, signatures, references, attributes,
# the code of every method, constants, initial data and embedded resources.
#
# Left out, and nothing more:
#   - headers, checksum, strong-name signature, debug directory, module id;
#   - the part after "+" of AssemblyInformationalVersion (the commit);
#   - in text constants, the folder in front of "src" in a source path, and the
#     digits a Razor view gets from the length of that path.
#
# The layout is ECMA-335, partitions II and III. What it does not know is an
# error, never a match. This compares builds; it is no proof of origin.

class Unsupported(ValueError):
    """Not a plain managed assembly, or not one this module can compare."""


# Columns: 2 and 4 are fixed sizes; S, G, B are the string, guid and blob heaps;
# a number after T is an index into that table; a name is a coded index.
CODED = {
    "TypeDefOrRef": (2, [2, 1, 27]), "HasConstant": (2, [4, 8, 23]),
    "HasCustomAttribute": (5, [6, 4, 1, 2, 8, 9, 10, 0, 14, 23, 20, 17, 26, 27, 32, 35, 38, 39, 40, 42, 44, 43]),
    "HasFieldMarshal": (1, [4, 8]), "HasDeclSecurity": (2, [2, 6, 32]), "MemberRefParent": (3, [2, 1, 26, 6, 27]),
    "HasSemantics": (1, [20, 23]), "MethodDefOrRef": (1, [6, 10]), "MemberForwarded": (1, [4, 6]),
    "Implementation": (2, [38, 35, 39]), "CustomAttributeType": (3, [6, 10]),
    "ResolutionScope": (2, [0, 26, 35, 1]), "TypeOrMethodDef": (1, [2, 6]),
}
MODULE, TYPE_REF, TYPE_DEF, METHOD, MEMBER_REF, CUSTOM_ATTRIBUTE = 0, 1, 2, 6, 10, 12
CLASS_LAYOUT, FIELD, FIELD_RVA, RESOURCE = 15, 4, 29, 40
TABLES = {
    0: "2 S G G G", 1: "ResolutionScope S S", 2: "4 S S TypeDefOrRef T4 T6", 4: "2 S B", 6: "4 2 2 S B T8",
    8: "2 2 S", 9: "T2 TypeDefOrRef", 10: "MemberRefParent S B", 11: "2 HasConstant B",
    12: "HasCustomAttribute CustomAttributeType B", 13: "HasFieldMarshal B", 14: "2 HasDeclSecurity B",
    15: "2 4 T2", 16: "4 T4", 17: "B", 18: "T2 T20", 20: "2 S TypeDefOrRef", 21: "T2 T23", 23: "2 S B",
    24: "2 T6 HasSemantics", 25: "T2 MethodDefOrRef MethodDefOrRef", 26: "S", 27: "B",
    28: "2 MemberForwarded S T26", 29: "4 T4", 32: "4 2 2 2 2 4 B S S", 35: "2 2 2 2 4 B S S B",
    38: "4 S B", 39: "4 4 S S Implementation", 40: "4 4 S Implementation", 41: "T2 T2",
    42: "2 2 TypeOrMethodDef S", 43: "MethodDefOrRef B", 44: "T42 TypeDefOrRef",
}

# Operand sizes of the IL instructions that have one; every other has none.
OPERANDS = {**{op: 1 for op in (*range(0x0E, 0x14), 0x1F, *range(0x2B, 0x38), 0xDE)},
            **{op: 4 for op in (0x20, 0x22, 0x27, 0x28, 0x29, *range(0x38, 0x45), *range(0x6F, 0x76), 0x79,
                                *range(0x7B, 0x82), 0x8C, 0x8D, 0x8F, 0xA3, 0xA4, 0xA5, 0xC2, 0xC6, 0xD0, 0xDD)},
            0x21: 8, 0x23: 8}
WIDE_OPERANDS = {**{op: 4 for op in (0x06, 0x07, 0x15, 0x16, 0x1C)}, **{op: 2 for op in range(0x09, 0x0F)}, 0x12: 1, 0x19: 1}
UNUSED = {0x24, 0x77, 0x78, *range(0xA6, 0xB3), *range(0xBB, 0xC2), 0xC4, 0xC5, *range(0xC7, 0xD0), *range(0xE1, 0x100)} - {0xFE}
LDSTR, SWITCH, WIDE = 0x72, 0x45, 0xFE
PRIMITIVES = {0x02: 1, 0x03: 2, 0x04: 1, 0x05: 1, 0x06: 2, 0x07: 2, 0x08: 4, 0x09: 4, 0x0A: 8, 0x0B: 8, 0x0C: 4, 0x0D: 8}

SOURCE_PATH = re.compile(r"^(?:[A-Za-z]:|/).*?[\\/]src[\\/](.+\.(?:cs|cshtml|razor))$", re.DOTALL)
RAZOR_ID = re.compile(r"^([0-9a-f]{64})\d+$")


def _text(value):
    path = SOURCE_PATH.match(value)
    if path:
        return "source:" + path[1].replace("\\", "/")
    razor = RAZOR_ID.match(value)
    return "razor:" + razor[1] if razor else "text:" + value


class _Assembly:
    def __init__(self, data):
        self.data = data
        if data[:2] != b"MZ":
            raise Unsupported("not a PE file")
        pe = self.u4(0x3C)
        if data[pe:pe + 4] != b"PE\0\0":
            raise Unsupported("not a PE file")
        optional = pe + 24
        directories = optional + {0x10B: 96, 0x20B: 112}.get(self.u2(optional), 0)
        if directories == optional:
            raise Unsupported("unknown PE header")
        first = optional + self.u2(pe + 20)
        self.sections = [struct.unpack_from("<4I", data, first + 40 * i + 8) for i in range(self.u2(pe + 6))]
        # The section table says where the hashed bytes lie in memory. It is build
        # layout and not hashed, so it must leave a loader no choice: whole pages
        # and blocks, in rising order, nothing shared, nothing outside the file.
        page, block = self.u4(optional + 32), self.u4(optional + 36)
        if not page or not block:
            raise Unsupported("unknown section layout")
        memory = file = 0
        for size, start, raw_size, raw in self.sections:
            if start % page or start < memory or (raw_size and (raw % block or raw < file or raw + raw_size > len(data))):
                raise Unsupported("unusual section layout")
            memory = start + max(size, raw_size, 1)
            file = raw + raw_size if raw_size else file
        header = self.u4(directories + 14 * 8)
        if not header:
            raise Unsupported("not a managed assembly")
        cli = self.at(header)
        # Precompiled or mixed files hold native code that is not compared here.
        if not self.u4(cli + 16) & 1 or self.u4(cli + 64):
            raise Unsupported("contains native code")
        self.start = self.data[cli + 16:cli + 24]  # flags and entry point
        self.resources = self.at(self.u4(cli + 24)) if self.u4(cli + 24) else None
        self.read_metadata(self.at(self.u4(cli + 8)))

    def u2(self, at):
        return struct.unpack_from("<H", self.data, at)[0]

    def u4(self, at):
        return struct.unpack_from("<I", self.data, at)[0]

    def at(self, rva):
        for size, start, raw_size, raw in self.sections:
            if start <= rva < start + min(max(size, 1), raw_size):
                return raw + rva - start
        raise Unsupported("address outside the file")

    def read_metadata(self, root):
        if self.u4(root) != 0x424A5342:
            raise Unsupported("no metadata")
        at = root + 16 + self.u4(root + 12)
        streams, count = {}, self.u2(at + 2)
        at += 4
        for _ in range(count):
            offset, size = self.u4(at), self.u4(at + 4)
            end = self.data.index(b"\0", at + 8)
            streams[self.data[at + 8:end].decode()] = (root + offset, size)
            at += 8 + (end - at - 8 + 4) // 4 * 4
        if not set(streams) <= {"#~", "#Strings", "#US", "#GUID", "#Blob"} or "#~" not in streams:
            raise Unsupported("unknown metadata stream")
        self.heaps = streams
        at = streams["#~"][0]
        sizes, valid = self.data[at + 6], struct.unpack_from("<Q", self.data, at + 8)[0]
        present = [i for i in range(64) if valid >> i & 1]
        if not set(present) <= TABLES.keys() or sizes & ~7:
            raise Unsupported("unknown metadata table")
        rows = {t: self.u4(at + 24 + 4 * i) for i, t in enumerate(present)}
        at += 24 + 4 * len(present)
        heap = {"S": 4 if sizes & 1 else 2, "G": 4 if sizes & 2 else 2, "B": 4 if sizes & 4 else 2}
        self.tables = {}
        for t in present:
            columns = TABLES[t].split()
            widths = []
            for c in columns:
                if c in ("2", "4"):
                    widths.append(int(c))
                elif c in heap:
                    widths.append(heap[c])
                elif c in CODED:
                    bits, targets = CODED[c]
                    widths.append(2 if max(rows.get(x, 0) for x in targets) < 1 << 16 - bits else 4)
                else:
                    widths.append(2 if rows.get(int(c[1:]), 0) < 1 << 16 else 4)
            table = []
            for _ in range(rows[t]):
                row = []
                for width in widths:
                    row.append(self.u2(at) if width == 2 else self.u4(at))
                    at += width
                table.append(row)
            self.tables[t] = table

    def string(self, index):
        start = self.heaps["#Strings"][0] + index
        return self.data[start:self.data.index(b"\0", start)]

    def blob(self, index, heap="#Blob"):
        at = self.heaps[heap][0] + index
        first = self.data[at]
        if first < 0x80:
            size, at = first, at + 1
        elif first < 0xC0:
            size, at = (first & 0x3F) << 8 | self.data[at + 1], at + 2
        else:
            size, at = int.from_bytes(self.data[at:at + 4], "big") & 0x1FFFFFFF, at + 4
        return self.data[at:at + size]

    def code(self, rva):
        """The body of a method, with its text constants instead of their addresses."""
        start = at = self.at(rva)
        first = self.data[at]
        more = False
        if first & 3 == 2:
            size, at = first >> 2, at + 1
            yield b"tiny"
        elif first & 3 == 3:
            flags = self.u2(at)
            size, more = self.u4(at + 4), bool(flags & 8)
            yield self.data[at:at + 12]
            at += flags >> 12 << 2
        else:
            raise Unsupported("unknown method header")
        end = at + size
        while at < end:
            op, begin = self.data[at], at
            at += 1
            if op == WIDE:
                op = self.data[at]
                if op > 0x1E or op in (0x08, 0x10, 0x1B):
                    raise Unsupported("unknown instruction")
                at += 1 + WIDE_OPERANDS.get(op, 0)
            elif op == LDSTR:
                if self.data[at + 3] != 0x70:
                    raise Unsupported("unknown instruction")
                value = self.blob(self.u4(at) & 0xFFFFFF, "#US")
                yield b"ldstr" + _text(value[:-1].decode("utf-16-le", "surrogatepass")).encode("utf-8", "surrogatepass")
                at += 4
                continue
            elif op == SWITCH:
                at += 4 + 4 * self.u4(at)
            elif op in UNUSED:
                raise Unsupported("unknown instruction")
            else:
                at += OPERANDS.get(op, 0)
            yield self.data[begin:at]
        if at != end:
            raise Unsupported("method does not end where it should")
        while more:
            at += -at % 4 if start % 4 == 0 else -(at - start) % 4
            kind = self.data[at]
            size = self.u4(at) >> 8 if kind & 0x40 else self.data[at + 1]
            if not kind & 1 or size < 4:
                raise Unsupported("unknown method section")
            yield self.data[at:at + size]
            at, more = at + size, bool(kind & 0x80)

    def initial_data(self, rva, field):
        """The bytes behind a static field; the size follows from its type."""
        signature = self.blob(self.tables[FIELD][field - 1][2])
        if signature[1] in PRIMITIVES:
            size = PRIMITIVES[signature[1]]
        elif signature[1] == 0x11:
            coded = signature[2] if signature[2] < 0x80 else (signature[2] & 0x3F) << 8 | signature[3]
            sizes = [row[1] for row in self.tables.get(CLASS_LAYOUT, []) if row[2] == coded >> 2]
            if coded & 3 or signature[2] >= 0xC0 or len(sizes) != 1:
                raise Unsupported("initial data of unknown size")
            size = sizes[0]
        else:
            raise Unsupported("initial data of unknown type")
        at = self.at(rva)
        return self.data[at:at + size]

    def attribute(self, row):
        """The value of a custom attribute; of the informational version only the version."""
        value = self.blob(row[2])
        if row[1] & 7 == 3:
            parent = self.tables[MEMBER_REF][(row[1] >> 3) - 1][0]
            if parent & 7 == 1 and self.string(self.tables[TYPE_REF][(parent >> 3) - 1][1]) == b"AssemblyInformationalVersionAttribute":
                return b"informational:" + value[3:].split(b"+")[0].rstrip(b"\0")
        return value

    def parts(self):
        yield self.start
        for number, table in self.tables.items():
            columns = TABLES[number].split()
            yield b"table %d %d" % (number, len(table))
            for row in table:
                for i, (column, value) in enumerate(zip(columns, row)):
                    if number == CUSTOM_ATTRIBUTE and i == 2:
                        yield self.attribute(row)
                    elif number == MODULE and column == "G":
                        yield b"module id"
                    elif number == METHOD and i == 0:
                        yield b"code"
                        if value:
                            yield from self.code(value)
                    elif number == FIELD_RVA and i == 0:
                        yield self.initial_data(value, row[1])
                    elif number == RESOURCE and i == 0:
                        if row[3]:
                            raise Unsupported("resource in another file")
                        at = self.resources + value
                        yield self.data[at + 4:at + 4 + self.u4(at)]
                    elif column == "S":
                        yield self.string(value)
                    elif column == "B":
                        yield self.blob(value) if value else b""
                    else:
                        yield b"%d" % value


def fingerprint(data):
    """A SHA-256 that is equal for two builds of the same source by the same compiler."""
    result = hashlib.sha256(b"assembly-identity-1")
    try:
        for part in _Assembly(data).parts():
            result.update(struct.pack("<Q", len(part)))
            result.update(part)
    except (struct.error, IndexError, KeyError, UnicodeDecodeError) as e:
        raise Unsupported("damaged assembly") from e
    except ValueError as e:
        raise e if isinstance(e, Unsupported) else Unsupported("damaged assembly") from e
    return result.hexdigest()


# ---- Build and install ----

def source_built(names, deps):
    """Host assemblies that no NuGet package brought: compiled from the host's source.

    Every build writes them anew, so a file hash fits one build only.
    """
    packaged = set()
    for target in deps["targets"].values():
        for key, entry in target.items():
            if deps["libraries"].get(key, {}).get("type") == "package":
                for kind in ("runtime", "runtimeTargets", "resources", "native"):
                    packaged.update(PurePosixPath(asset).name.lower() for asset in entry.get(kind, {}))
    return [name for name in names
            if name.lower().endswith(".dll") and PurePosixPath(name).name.lower() not in packaged]


def fingerprints(base, names):
    result = {}
    for name in names:
        try:
            result[name] = [fingerprint(base[name].read_bytes())]
        except Unsupported:
            pass  # stays bound to its exact hash
    return result


def check_stock(base, manifest):
    """Refuse every host but the one the package was built for, or a rebuild of it."""
    hashes, rebuildable = manifest["stock"], manifest.get("source_built", {})
    require(DEPS in hashes and "NSIWebServiceCore.dll" in hashes, "Missing baseline identity")
    require(rebuildable.keys() <= hashes.keys(), "Invalid baseline identity")
    actual = baseline_files(base)
    missing, extra = sorted(hashes.keys() - actual.keys()), sorted(actual.keys() - hashes.keys())
    require(not missing and not extra,
            "Baseline mismatch: runtime binary inventory differs; refusing installation"
            + (f"; missing: {', '.join(missing[:5])}" if missing else "")
            + (f"; not in stock: {', '.join(extra[:5])}" if extra else ""))
    rebuilt, different = [], []
    for name, expected in sorted(hashes.items()):
        data = actual[name].read_bytes()
        if digest(data) == expected:
            continue
        try:
            same = name in rebuildable and fingerprint(data) in rebuildable[name]
        except Unsupported:
            same = False
        (rebuilt if same else different).append(name)
    require(not different, f"Baseline mismatch; refusing installation; {len(different)} different: " + ", ".join(different[:5]))
    return rebuilt


def add_rebuild(rebuild, baseline, rebuildable):
    """Also accept what another compiler made of the same source. The caller vouches for the source."""
    base = files(rebuild)
    actual = baseline_files(base)
    require(actual.keys() == baseline.keys(), "Rebuild has another runtime binary inventory")
    require(all(name in rebuildable or digest(p.read_bytes()) == baseline[name] for name, p in actual.items()),
            "Rebuild differs in more than its own source")
    for name, values in fingerprints(base, rebuildable).items():
        values += [v for v in rebuildable[name] if v not in values]
        rebuildable[name] = sorted(values)


def build(stock, published, bootstrap, archive, rebuilds=()):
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
    rebuildable = fingerprints(base, source_built(baseline, original))
    for rebuild in rebuilds:
        add_rebuild(rebuild, baseline, rebuildable)
    manifest = {"schema": 4, "host": HOST, "stock": baseline, "source_built": rebuildable, "packages": packages,
                "payload": {name: digest(data) for name, data in payload.items()}}
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
        for name, data in sorted(payload.items()):
            z.writestr("files/" + name, data)
    print(f"Isolated overlay built: {len(payload)} files; {len(baseline)} exact-baseline hashes, "
          f"{len(rebuildable)} of them may be a rebuild of the same source")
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
        # Schema 3 (0.1.0 and 0.1.1) has hashes only and fits one build.
        require(manifest["schema"] in (3, 4) and manifest["host"] == HOST, "Incompatible package")
        check_stock(base, manifest)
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
        shutil.copytree(stock, staged, symlinks=True)
        # What is installed is this copy, not what was read before it.
        copied = files(staged)
        rebuilt = check_stock(copied, manifest)
        for p in copied.values():
            mode = p.stat().st_mode
            if mode & 0o7000:   # the copy belongs to whoever installs: its files must not run with that account's rights
                p.chmod(mode & 0o777)
        for name, data in contents.items():
            p = staged / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        require(not target.exists(), "Target appeared during installation")
        staged.rename(target)
    if rebuilt:
        print(f"Stock host accepted as a rebuild of the same source: {len(rebuilt)} files differ only in build traces")
    print(f"Installed {len(contents)} overlay files into separate runtime; stock untouched")
    print("Before use, set the owner and the access rights of the copy as on the stock host: it holds the same configuration")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command, arguments in (("build", ("stock", "published", "bootstrap", "archive")),
                               ("install", ("stock", "archive", "target"))):
        sub = subs.add_parser(command)
        for arg in arguments:
            sub.add_argument(arg, type=Path)
        if command == "build":
            sub.add_argument("--rebuild", type=Path, action="append", default=[], metavar="STOCK",
                             help="the same stock source built by another .NET SDK; may be repeated")
    a = parser.parse_args()
    try:
        if a.command == "build":
            build(a.stock, a.published, a.bootstrap, a.archive, a.rebuild)
        else:
            install(a.stock, a.archive, a.target)
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as e:
        parser.exit(1, f"Overlay refused: {e}\n")

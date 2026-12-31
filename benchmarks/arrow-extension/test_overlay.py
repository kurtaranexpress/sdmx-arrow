"""Offline synthetic checks, not runtime compatibility."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest import mock
import zipfile

spec = importlib.util.spec_from_file_location("overlay", Path(__file__).resolve().parents[2] / "extensions/arrow/overlay.py")
o = importlib.util.module_from_spec(spec)
spec.loader.exec_module(o)
fingerprint, Unsupported = o.fingerprint, o.Unsupported


FIXTURE = Path(__file__).resolve().parent / "identity-fixture"
BUILD_1, BUILD_2, CHANGED = ((FIXTURE / f"{name}.dll.bin").read_bytes() for name in ("build-1", "build-2", "changed"))


class IdentityTests(unittest.TestCase):
    def test_rebuild_is_the_same_and_a_change_is_not(self):
        self.assertNotEqual(BUILD_1, BUILD_2)
        self.assertEqual(fingerprint(BUILD_1), fingerprint(BUILD_2))
        self.assertNotEqual(fingerprint(BUILD_1), fingerprint(CHANGED))

    def test_every_byte_of_names_and_code_counts(self):
        expected = fingerprint(BUILD_1)

        def kept(at):
            data = bytearray(BUILD_1)
            data[at] ^= 0x15
            try:
                return fingerprint(bytes(data)) == expected
            except Unsupported:
                return False

        for text in (b"Sample", b"System.Runtime", b"OverflowException", b"1.2.3+", b"CallerFilePathAttribute"):
            start = BUILD_1.index(text)
            self.assertEqual([i for i in range(len(text)) if kept(start + i)], [], text)
        # The numbers of the array, and "return -1" (ldc.i4.m1, stloc).
        table = BUILD_1.index(bytes([3, 0, 0, 0, 1, 0, 0, 0, 4, 0, 0, 0]))
        self.assertFalse(any(kept(table + i) for i in range(32)))
        # The commit is a trace of the build.
        self.assertTrue(kept(BUILD_1.index(b"1.2.3+") + 10))

    def test_sections_that_a_loader_could_map_otherwise_are_refused(self):
        pe = struct.unpack_from("<I", BUILD_1, 0x3C)[0]
        first = pe + 24 + struct.unpack_from("<H", BUILD_1, pe + 20)[0]
        size, start, raw_size, raw = struct.unpack_from("<4I", BUILD_1, first + 8)
        for name, at, value in (("raw offset between two blocks", first + 20, raw + 1),
                                ("address between two pages", first + 12, start + 1),
                                ("second section over the first", first + 40 + 12, start),
                                ("data beyond the file", first + 16, len(BUILD_1))):
            changed = bytearray(BUILD_1)
            struct.pack_into("<I", changed, at, value)
            with self.subTest(name), self.assertRaises(Unsupported):
                fingerprint(bytes(changed))

    def test_what_is_not_a_plain_assembly_is_refused(self):
        for data in (b"", b"stock", b"MZ" + bytes(200), BUILD_1[:2000], BUILD_1[:512] + bytes(4096)):
            with self.assertRaises(Unsupported):
                fingerprint(data)


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stock = self.root / "stock"
        self.publish = self.root / "publish"
        for d in (self.stock, self.publish):
            d.mkdir()
            (d / "secret.config").write_bytes(b"not for packaging")
        (self.stock / "NSIWebServiceCore.dll").write_bytes(b"stock")
        old = {"targets": {"net10": {o.HOST: {"runtime": {"NSIWebServiceCore.dll": {}}, "dependencies": {}}}}, "libraries": {}}
        deps = {"targets": {"net10": {}}, "libraries": {}}
        for name, version in o.ROOTS.items():
            key = f"{name}/{version}"
            deps["targets"]["net10"][key] = {"runtime": {"lib/net8.0/" + name + ".dll": {}}}
            deps["libraries"][key] = {"type": "package"}
            (self.publish / (name + ".dll")).write_bytes(name.encode())
        # A shared contract present in the publish tree MUST NOT be copied.
        (self.publish / "Estat.SdmxSource.Extension.dll").write_bytes(b"not private")
        (self.publish / o.IMPLEMENTATION).write_bytes(b"implementation")
        (self.publish / o.CORE).write_bytes(b"core")
        (self.stock / o.DEPS).write_text(json.dumps(old))
        self.old_deps = (self.stock / o.DEPS).read_bytes()
        (self.publish / "Nsiws.Arrow.deps.json").write_text(json.dumps(deps))
        self.bootstrap = self.root / "bootstrap.dll"
        self.bootstrap.write_bytes(b"proxy")
        self.archive = self.root / "overlay.zip"
        self.target = self.root / "installed"

    def build(self):
        o.build(self.stock, self.publish, self.bootstrap, self.archive)

    def test_side_by_side_and_no_config_or_shared_contract_in_zip(self):
        self.build()
        with zipfile.ZipFile(self.archive) as z:
            self.assertNotIn("files/secret.config", z.namelist())
            self.assertNotIn("files/" + o.DEPS, z.namelist())
            self.assertFalse(any("Estat.SdmxSource.Extension.dll" in n for n in z.namelist()))
        o.install(self.stock, self.archive, self.target)
        self.assertEqual((self.target / "NSIWebServiceCore.dll").read_bytes(), b"stock")
        self.assertEqual((self.target / o.DEPS).read_bytes(), self.old_deps)
        self.assertEqual((self.target / "secret.config").read_bytes(), b"not for packaging")
        self.assertEqual((self.target / o.PLUGIN).read_bytes(), b"proxy")
        self.assertEqual((self.target / o.PRIVATE / o.IMPLEMENTATION).read_bytes(), b"implementation")
        self.assertEqual((self.target / o.PRIVATE / o.CORE).read_bytes(), b"core")
        self.assertFalse((self.stock / o.PLUGIN).exists())

    def test_missing_core_refused(self):
        (self.publish / o.CORE).unlink()
        with self.assertRaisesRegex(ValueError, "Missing implementation or core assembly"):
            self.build()
        self.assertFalse(self.archive.exists())

    def test_wrong_baseline(self):
        self.build()
        (self.stock / "NSIWebServiceCore.dll").write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "Baseline mismatch"):
            o.install(self.stock, self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_rebuilt_host_accepted_changed_host_refused(self):
        host = self.stock / "NSIWebServiceCore.dll"
        host.write_bytes(BUILD_1)
        self.build()
        host.write_bytes(CHANGED)
        with self.assertRaisesRegex(ValueError, "Baseline mismatch.*1 different: NSIWebServiceCore.dll"):
            o.install(self.stock, self.archive, self.target)
        self.assertFalse(self.target.exists())
        host.write_bytes(BUILD_2)
        o.install(self.stock, self.archive, self.target)
        self.assertEqual((self.target / "NSIWebServiceCore.dll").read_bytes(), BUILD_2)

    def test_rebuild_by_another_compiler_can_be_added(self):
        host = self.stock / "NSIWebServiceCore.dll"
        host.write_bytes(BUILD_1)
        other = self.root / "other"
        other.mkdir()
        (other / o.DEPS).write_bytes((self.stock / o.DEPS).read_bytes())
        (other / host.name).write_bytes(CHANGED)
        o.build(self.stock, self.publish, self.bootstrap, self.archive, [other])
        host.write_bytes(CHANGED)
        o.install(self.stock, self.archive, self.target)
        (other / "More.dll").write_bytes(BUILD_1)
        with self.assertRaisesRegex(ValueError, "another runtime binary inventory"):
            o.build(self.stock, self.publish, self.bootstrap, self.root / "second.zip", [other])

    def test_packaged_binary_must_be_exact(self):
        # A rebuild counts only for what is compiled with the host, not for a NuGet package.
        old = json.loads((self.stock / o.DEPS).read_text())
        old["targets"]["net10"]["Some.Package/1.0"] = {"runtime": {"lib/net8.0/Some.Package.dll": {}}}
        old["libraries"] = {"Some.Package/1.0": {"type": "package"}}
        (self.stock / o.DEPS).write_text(json.dumps(old))
        packaged = self.stock / "Some.Package.dll"
        packaged.write_bytes(BUILD_1)
        self.build()
        packaged.write_bytes(BUILD_2)
        with self.assertRaisesRegex(ValueError, "Baseline mismatch"):
            o.install(self.stock, self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_package_of_an_earlier_release_still_needs_the_exact_files(self):
        host = self.stock / "NSIWebServiceCore.dll"
        host.write_bytes(BUILD_1)
        self.build()
        with zipfile.ZipFile(self.archive) as z:
            contents = {name: z.read(name) for name in z.namelist()}
        manifest = json.loads(contents["manifest.json"])
        manifest["schema"] = 3
        del manifest["source_built"]
        contents["manifest.json"] = json.dumps(manifest).encode()
        with zipfile.ZipFile(self.archive, "w") as z:
            for name, data in contents.items():
                z.writestr(name, data)
        host.write_bytes(BUILD_2)
        with self.assertRaisesRegex(ValueError, "Baseline mismatch"):
            o.install(self.stock, self.archive, self.target)
        host.write_bytes(BUILD_1)
        o.install(self.stock, self.archive, self.target)

    def test_extra_stock_binary_refused(self):
        self.build()
        unexpected = self.stock / "Plugins" / "UnexpectedFixture.dll"
        unexpected.parent.mkdir()
        unexpected.write_bytes(b"synthetic unexpected plugin")
        with self.assertRaisesRegex(ValueError, "Baseline mismatch: runtime binary inventory differs"):
            o.install(self.stock, self.archive, self.target)
        self.assertFalse(self.target.exists())
        self.assertEqual(unexpected.read_bytes(), b"synthetic unexpected plugin")
        self.assertEqual((self.stock / o.DEPS).read_bytes(), self.old_deps)

    def test_missing_stock_binary_refused(self):
        original = self.stock / "ExistingFixture.dll"
        original.write_bytes(b"synthetic original")
        self.build()
        original.unlink()
        with self.assertRaisesRegex(ValueError, "Baseline mismatch: runtime binary inventory differs"):
            o.install(self.stock, self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_local_config_not_identity_pin(self):
        self.build()
        config = self.stock / "secret.config"
        config.write_bytes(b"changed local configuration")
        o.install(self.stock, self.archive, self.target)
        self.assertEqual((self.target / config.name).read_bytes(), config.read_bytes())

    def test_refuse_native_dependencies(self):
        p = self.publish / "Nsiws.Arrow.deps.json"
        new = json.loads(p.read_text())
        new["targets"]["net10"]["Apache.Arrow/23.0.0"]["native"] = {"lib.so": {}}
        p.write_text(json.dumps(new))
        with self.assertRaisesRegex(ValueError, "Unsupported native"):
            self.build()

    def test_transitive_closure_does_not_include_unrelated_assemblies(self):
        p = self.publish / "Nsiws.Arrow.deps.json"
        new = json.loads(p.read_text())
        for package in ("Test.Codec", "Unrelated"):
            new["targets"]["net10"][package + "/1.0"] = {"runtime": {"lib/" + package + ".dll": {}}}
            new["libraries"][package + "/1.0"] = {"type": "package"}
            (self.publish / (package + ".dll")).write_bytes(b"synthetic")
        new["targets"]["net10"]["Apache.Arrow.Compression/23.0.0"]["dependencies"] = {"Test.Codec": "1.0"}
        p.write_text(json.dumps(new))
        self.build()
        with zipfile.ZipFile(self.archive) as z:
            self.assertIn(f"files/{o.PRIVATE}/Test.Codec.dll", z.namelist())
            self.assertFalse(any("Unrelated.dll" in n for n in z.namelist()))

    def test_existing_target(self):
        self.build()
        self.target.mkdir()
        with self.assertRaisesRegex(ValueError, "Target already exists"):
            o.install(self.stock, self.archive, self.target)

    @unittest.skipIf(os.name == "nt", "POSIX mode bits")
    def test_setuid_file_does_not_become_the_installers(self):
        self.build()
        (self.stock / "logs").mkdir()
        for name, mode in (("a", 0o4755), ("b", 0o2755), ("c", 0o640)):
            (self.stock / "logs" / name).write_bytes(b"x")
            (self.stock / "logs" / name).chmod(mode)
        o.install(self.stock, self.archive, self.target)
        self.assertEqual([(self.target / "logs" / n).stat().st_mode & 0o7777 for n in "abc"], [0o755, 0o755, 0o640])

    def changed_during_the_copy(self, change, message):
        self.build()
        copy = shutil.copytree
        def late(source, target, **options):
            change()
            return copy(source, target, **options)
        with mock.patch.object(o.shutil, "copytree", late), self.assertRaisesRegex(ValueError, message):
            o.install(self.stock, self.archive, self.target)
        self.assertFalse(self.target.exists())

    def test_binary_changed_during_the_copy(self):
        self.changed_during_the_copy(lambda: (self.stock / "NSIWebServiceCore.dll").write_bytes(b"changed"), "Baseline mismatch")

    @unittest.skipIf(os.name == "nt", "needs a right on Windows")
    def test_link_made_during_the_copy(self):
        self.changed_during_the_copy(lambda: (self.stock / "x").symlink_to(self.bootstrap), "links are unsupported")

    def test_windows_junction_refused(self):
        class Junction:   # a directory for is_symlink and is_dir, a link for the file system
            st_reparse_tag = 0xA0000003
        self.assertTrue(o.is_link(mock.Mock(lstat=lambda: Junction, is_symlink=lambda: False)))
        self.assertFalse(o.is_link(self.stock))

    def test_archive_extra_file(self):
        self.build()
        with zipfile.ZipFile(self.archive, "a") as z:
            z.writestr("files/../../unwanted", "invalid")
        with self.assertRaisesRegex(ValueError, "Unexpected archive"):
            o.install(self.stock, self.archive, self.target)

if __name__ == "__main__":
    unittest.main()

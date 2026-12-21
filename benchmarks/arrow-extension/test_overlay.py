"""Offline synthetic checks, not runtime compatibility."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("overlay", Path(__file__).resolve().parents[2] / "extensions/arrow/overlay.py")
o = importlib.util.module_from_spec(spec)
spec.loader.exec_module(o)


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
        old = {"targets": {"net10": {o.HOST: {"runtime": {"NSIWebServiceCore.dll": {}}, "dependencies": {}}}}}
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

    def test_archive_extra_file(self):
        self.build()
        with zipfile.ZipFile(self.archive, "a") as z:
            z.writestr("files/../../unwanted", "invalid")
        with self.assertRaisesRegex(ValueError, "Unexpected archive"):
            o.install(self.stock, self.archive, self.target)

if __name__ == "__main__":
    unittest.main()

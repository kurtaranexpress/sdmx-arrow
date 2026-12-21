"""Filesystem-only rollback regression against fake fixture files.

Run from any directory: python3 doc/release/arrow-v0.1/verify_offline.py
No actual DLLs are executed, no database, services, credentials or network.
All changes take place under TemporaryDirectory supplied by the existing test.
"""
from hashlib import sha256
import importlib.util
from pathlib import Path
import shutil
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "existing_overlay_tests", ROOT / "benchmarks/arrow-extension/test_overlay.py")
existing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(existing)
overlay = existing.o


def snapshot(path):
    """Hash all regular files; include relative directory names."""
    return {
        p.relative_to(path).as_posix(): None if p.is_dir() else sha256(p.read_bytes()).hexdigest()
        for p in path.rglob("*")
    }


class OfflineRollbackTests(existing.OverlayTests):
    """The inherited seven installer tests plus three rollback/integrity cases."""

    def test_offline_install_discard_reinstall(self):
        (self.stock / "settings").mkdir()
        (self.stock / "settings" / "fixture.json").write_text('{"fixture":true}')
        (self.stock / "subdir").mkdir()
        (self.stock / "subdir" / "fixture.dll").write_bytes(b"fake assembly")
        (self.stock / "empty").mkdir()
        before = snapshot(self.stock)
        self.build()
        overlay.install(self.stock, self.archive, self.target)
        after_install = snapshot(self.target)
        self.assertEqual(snapshot(self.stock), before)
        for key, value in before.items():
            self.assertEqual(after_install[key], value)
        # Simulate only a candidate-local runtime/config/log change.
        (self.target / "settings" / "fixture.json").write_text('{"candidate":true}')
        (self.target / "candidate.log").write_text("fake candidate")
        self.assertEqual(snapshot(self.stock), before)
        # Discard only the temporary candidate; the original is selected unchanged.
        shutil.rmtree(self.target)
        self.assertFalse(self.target.exists())
        self.assertEqual(snapshot(self.stock), before)
        self.assertFalse((self.stock / overlay.PLUGIN).exists())
        overlay.install(self.stock, self.archive, self.target)
        self.assertEqual(snapshot(self.target), after_install)
        self.assertEqual(snapshot(self.stock), before)

    def test_tampered_payload_preserves_stock_and_leaves_no_target(self):
        self.build()
        before = snapshot(self.stock)
        modified = self.root / "tampered.zip"
        with zipfile.ZipFile(self.archive) as src, zipfile.ZipFile(modified, "x") as dst:
            for name in src.namelist():
                data = src.read(name)
                if name == "files/" + overlay.PLUGIN:
                    data += b"tampered"
                dst.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "Invalid payload digest"):
            overlay.install(self.stock, modified, self.target)
        self.assertFalse(self.target.exists())
        self.assertEqual(snapshot(self.stock), before)

    def test_existing_target_not_overwritten(self):
        self.build()
        before = snapshot(self.stock)
        self.target.mkdir()
        (self.target / "sentinel.txt").write_bytes(b"existing target data")
        target_before = snapshot(self.target)
        with self.assertRaisesRegex(ValueError, "Target already exists"):
            overlay.install(self.stock, self.archive, self.target)
        self.assertEqual(snapshot(self.stock), before)
        self.assertEqual(snapshot(self.target), target_before)


if __name__ == "__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(OfflineRollbackTests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())

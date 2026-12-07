#!/usr/bin/env python3
"""Small fixtures for rejecting unsafe or incompatible release inputs; no SDK build."""

import importlib.util
import io
from pathlib import Path
import tarfile
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify = load("framework_fixture", SCRIPTS / "verify-frameworks.py")
package = load("package_fixture", SCRIPTS / "package.py")
rebuild = load("rebuild_fixture", SCRIPTS / "rebuild-from-source.py")


class PackageInputTests(unittest.TestCase):
    def test_real_otool_build_version_formats(self):
        for platform, expected in (("2", "ios"), ("7", "simulator"), ("IOS", "ios"), ("IOSSIMULATOR", "simulator")):
            text = f"Load command 9\n      cmd LC_BUILD_VERSION\n  cmdsize 32\n platform {platform}\n    minos 15.0\n      sdk 26.6\n   ntools 1\nLoad command 10\n cmd LC_SOURCE_VERSION\n"
            self.assertEqual(verify.parse_build_version(text), {"platform": expected, "minimum_os": "15.0", "sdk": "26.6"})

    def test_rejects_macos_or_legacy_without_platform(self):
        for text in ("cmd LC_BUILD_VERSION\n platform MACOS\n minos 15.0\n sdk 26.6", "cmd LC_VERSION_MIN_IPHONEOS\n version 15.0"):
            with self.assertRaises(ValueError):
                verify.parse_build_version(text)

    def test_missing_framework_is_not_a_system_dependency(self):
        verify.validate_dependency("/usr/lib/libSystem.B.dylib", {"libavcodec"})
        verify.validate_dependency("@rpath/libavcodec.framework/libavcodec", {"libavcodec"})
        for dependency in ("@rpath/libavutil.framework/libavutil", "/opt/homebrew/lib/libx264.dylib", "@rpath/libavcodec.framework/other"):
            with self.assertRaises(ValueError):
                verify.validate_dependency(dependency, {"libavcodec"})

    def test_otool_dependency_parse_drops_compatibility_numbers(self):
        output = "library (architecture arm64):\n\t@rpath/libavcodec.framework/libavcodec (compatibility version 62.0.0, current version 62.0.0)\n\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1351.0.0)\n"
        self.assertEqual(verify.parse_dependencies(output), ["@rpath/libavcodec.framework/libavcodec", "/usr/lib/libSystem.B.dylib"])

    def test_git_archive_rejects_traversal_and_binaries(self):
        for name in ("../outside.c", "/absolute.c", ".git/config", "lib/libx264.a", "Frameworks/test.xcframework/Info.plist"):
            with self.assertRaises(ValueError):
                package.safe_source_name(name)

    def test_source_archive_preserves_safe_content(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:") as archive:
            item = tarfile.TarInfo("src/example.c")
            item.size = 14
            item.mode = 0o644
            archive.addfile(item, io.BytesIO(b"int value = 1;"))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "source"
            package.extract_git_archive(data.getvalue(), target)
            self.assertEqual((target / "src/example.c").read_text(), "int value = 1;")

    def test_source_archive_rejects_external_symlink(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:") as archive:
            item = tarfile.TarInfo("link")
            item.type = tarfile.SYMTYPE
            item.linkname = "../../outside"
            archive.addfile(item)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                package.extract_git_archive(data.getvalue(), Path(directory) / "source")

    def test_podspec_keeps_actual_digest_and_dynamic_linkage(self):
        result = package.podspec("9.0.2.1", "v9.0.2.1", "actual.zip", "a" * 64)
        self.assertIn(":sha256 => '" + "a" * 64 + "'", result)
        self.assertIn("v9.0.2.1/actual.zip", result)
        self.assertNotIn("static_framework", result)

    def test_offline_metadata_recovers_base_without_repatching_worktree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "original"
            original.mkdir()
            rebuild.git(original, "init", "--initial-branch=source-fixture")
            (original / "main.c").write_text("int answer = 1;\n")
            (original / "removed.c").write_text("int removed = 0;\n")
            (original / ".gitignore").write_text("ignored.h\n*.o\n")
            (original / "ignored.h").write_text("#define FIXTURE 1\n")
            rebuild.git(original, "add", "--force", "--all")
            rebuild.git(original, "commit", "-m", "Source fixture")
            commit = rebuild.git(original, "rev-parse", "HEAD")
            (original / "main.c").write_text("int answer = 2;\n")
            (original / "removed.c").unlink()
            (original / "added.c").write_text("int added = 3;\n")
            (original / "private.o").write_bytes(b"not a distributable source")
            destination = root / "snapshot"
            patch = root / "fixture.patch"
            source = package.source_snapshot(original, commit, destination, patch)
            entries = source.pop("tracked_entries")
            synthetic = rebuild.initialize_metadata(destination, source, entries, patch, "v1-fixture")
            self.assertNotEqual(synthetic, commit)
            self.assertEqual(rebuild.git(destination, "rev-parse", "HEAD^{tree}"), source["base_tree_sha"])
            self.assertEqual((destination / "main.c").read_text(), "int answer = 2;\n")
            self.assertFalse((destination / "removed.c").exists())
            self.assertEqual((destination / "added.c").read_text(), "int added = 3;\n")
            self.assertFalse((destination / "private.o").exists())
            self.assertEqual(rebuild.initialize_metadata(destination, source, entries, patch, "v1-fixture"), synthetic)


if __name__ == "__main__":
    unittest.main()

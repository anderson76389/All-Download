"""Unit regressions for the published-release auditor (no network or binary downloads)."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".github" / "scripts" / "audit_release_assets.py"
SPEC = importlib.util.spec_from_file_location("all_download_release_audit", SCRIPT)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


class ReachedChecksum(Exception):
    """Means Android release tag validation was passed."""


class PublishedReleaseAuditRegressionTests(unittest.TestCase):
    def test_android_stable_and_beta_tags_are_accepted(self):
        for tag in ("android-v1.0.0", "android-v1.3.27", "android-v0.6.22-beta"):
            with self.subTest(tag=tag):
                with mock.patch.object(audit, "verify_checksum",
                                       side_effect=ReachedChecksum):
                    with self.assertRaises(ReachedChecksum):
                        audit.check_android(Path("/not-used"), tag)

    def test_android_malformed_tags_are_rejected(self):
        for tag in ("", "android-v1.0", "android-v1.0.0-rc1",
                    "android-v1.0.0-beta-extra", "linux-v1.0.0",
                    "android-v1.0.0/../../other"):
            with self.subTest(tag=tag):
                with self.assertRaisesRegex(AssertionError, "Invalid Android release tag"):
                    audit.check_android(Path("/not-used"), tag)

    def _linux_archive(self, folder, ext, logo, include_deno=True, mode=0o755):
        path = folder / f"All-Download-Linux-x86_64.tar.{ext}"
        with tarfile.open(path, "w:" + ext) as archive:
            files = ["All-Download-Linux", "Donnees/bin/yt-dlp", "Donnees/bin/ffmpeg",
                     "Donnees/bin/ffprobe", "logo.jpg"]
            if include_deno:
                files.append("Donnees/bin/deno")
            for name in files:
                data = logo if name == "logo.jpg" else b"\x7fELF" + bytes(range(256)) * 4
                info = tarfile.TarInfo("All-Download/" + name)
                info.mode = mode if name.endswith("/deno") else 0o755
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        Path(str(path) + ".sha256").write_text(
            hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n", "ascii")
        return path

    def test_linux_compares_contents_even_when_member_sizes_and_sidecars_match(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            logo = bytes(range(256)) * 12 + hashlib.shake_256(b"test").digest(2048)
            self._linux_archive(folder, "gz", logo)
            self._linux_archive(folder, "xz", logo)
            audit.check_linux(folder)
            self._linux_archive(folder, "xz", logo[:-1] + bytes([logo[-1] ^ 1]))
            with self.assertRaisesRegex(AssertionError, "archives differ.*logo.jpg"):
                audit.check_linux(folder)
            self._linux_archive(folder, "xz", logo, mode=0o700)
            with self.assertRaisesRegex(AssertionError, "archives differ.*deno"):
                audit.check_linux(folder)

    def test_linux_requires_executable_deno(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for include in (True, False):
                path = self._linux_archive(folder, "gz", b"logo", include, mode=0o644)
                with self.assertRaisesRegex(AssertionError, "deno"):
                    audit.linux_manifest(path)

    def test_windows_release_rejects_missing_checksum(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "All-Download-Portable-Windows.zip"
            archive.write_bytes(b"x" * 2048)
            with self.assertRaisesRegex(AssertionError, "sidecar missing"):
                audit.check_windows(Path(temp))

    def test_windows_release_rejects_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "All-Download-Portable-Windows.zip"
            archive.write_bytes(b"x" * 2048)
            Path(str(archive) + ".sha256").write_text(
                "0" * 64 + "  " + archive.name + "\n", encoding="ascii")
            with self.assertRaisesRegex(AssertionError, "SHA-256 mismatch"):
                audit.check_windows(Path(temp))

    def test_valid_checksum_is_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "All-Download-Portable-Windows.zip"
            data = b"release-integrity" * 150
            archive.write_bytes(data)
            Path(str(archive) + ".sha256").write_text(
                hashlib.sha256(data).hexdigest() + "  " + archive.name + "\n",
                encoding="ascii")
            audit.verify_checksum(archive)


class PublicationPolicyTests(unittest.TestCase):
    def workflow(self, name):
        return (ROOT / ".github" / "workflows" / (name + ".yml")).read_text("utf-8")

    def test_builds_are_read_only_and_publication_requires_audit(self):
        for workflow, platform in (("build-windows", "windows"), ("build-linux", "linux"),
                                   ("publish-android-release", "android")):
            with self.subTest(platform=platform):
                source = self.workflow(workflow)
                build, publish = source.split("\n  publish-" + platform + ":\n")
                self.assertIn("\npermissions:\n  contents: read", build)
                self.assertNotIn("contents: write", build)
                self.assertNotIn("gh release create", build)
                self.assertIn("contents: write", publish)
                self.assertIn("needs:", publish)
                check = "audit_release_assets.py " + platform + " "
                self.assertLess(publish.index(check), publish.index("gh release create"))
                for line in source.splitlines():
                    if "uses: " in line:
                        self.assertRegex(line, r"uses: [\w./-]+@[0-9a-f]{40}(?: |$)")
                self.assertEqual(source.count("uses: actions/checkout@"),
                                 source.count("persist-credentials: false"))

    def test_android_signing_is_separate_from_gradle_and_publication(self):
        source = self.workflow("publish-android-release")
        build, rest = source.split("\n  sign-android:\n")
        signing, publish = rest.split("\n  publish-android:\n")
        self.assertIn("permissions: {}", signing)
        self.assertNotIn("actions/checkout", signing)
        self.assertNotIn("gradle", signing)
        self.assertIn("secrets.ANDROID_KEYSTORE_BASE64", signing)
        self.assertNotIn("secrets.ANDROID_", build + publish)
        self.assertIn("needs: [release-android, sign-android]", publish)

    def test_linux_checks_both_downloads_before_unpacking(self):
        source = self.workflow("build-linux")
        before_extract = source.split('tar -xf "$RUNNER_TEMP/ffmpeg.tar.xz"')[0]
        self.assertIn("sha256sum --check -", before_extract)
        self.assertIn("fetch_verified yt-dlp latest yt-dlp_linux", before_extract)
        self.assertIn("fetch_verified FFmpeg-Builds tags/latest", before_extract)


if __name__ == "__main__":
    unittest.main()

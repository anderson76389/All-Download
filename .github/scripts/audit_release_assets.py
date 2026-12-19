"""Audit the actual published All-Download archives; no files are modified.

Runs separately for Windows, Android and Linux in GitHub Actions.
This checks *release assets*, not only the files produced by CI builds.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import posixpath
import re
import struct
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = "All-Download"
CATEGORIES = ("AUDIOS", "AUTRES", "CHAÎNES", "GIFS", "PLAYLIST", "VIDÉOS", "TWITCH")
ANDROID_CERT_SHA256 = "e1f42dda1c8a3c3282080e38ad4006e0f2a023ff3b8c9861976fe8a065fd448f"
ANDROID_PACKAGE = "com.alldownload.android"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def verify_checksum(path: Path) -> None:
    checksum = path.with_name(path.name + ".sha256")
    require(path.is_file() and path.stat().st_size > 1000, f"Asset missing: {path}")
    require(checksum.is_file(), f"SHA-256 sidecar missing: {checksum}")
    data = checksum.read_text("utf-8").strip().split()
    require(len(data) == 2 and data[1].lstrip("*") == path.name,
            f"Incorrect SHA-256 sidecar filename: {checksum}")
    require(bool(re.fullmatch(r"[a-fA-F0-9]{64}", data[0])),
            f"Bad SHA-256 sidecar: {checksum}")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    require(digest.lower() == data[0].lower(), f"SHA-256 mismatch: {path.name}")
    print(f"  SHA-256 verified: {path.name} ({path.stat().st_size:,} bytes)")


def safe_name(name: str) -> bool:
    if not name or name.startswith("/") or "\\" in name or "\x00" in name:
        return False
    norm = posixpath.normpath(name)
    return norm not in ("", ".", "..") and not norm.startswith("../")


def check_pe(data: bytes, filename: str, allow_setup_stub: bool = False) -> None:
    require(data[:2] == b"MZ" and len(data) > 0x40,
            f"Windows executable missing DOS header: {filename}")
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    require(offset + 6 <= len(data), f"Malformed PE offset: {filename}")
    require(data[offset:offset + 4] == b"PE\x00\x00",
            f"Invalid PE header: {filename}")
    machine = struct.unpack_from("<H", data, offset + 4)[0]
    # Inno Setup may use a 32-bit bootstrapper while installing an x64 app.
    # The portable application itself must always be PE x64.
    allowed = (0x8664, 0x014C) if allow_setup_stub else (0x8664,)
    require(machine in allowed, f"Unexpected Windows PE machine {machine:#x}: {filename}")


def check_windows(folder: Path) -> None:
    for name, executable, prefix in (
        ("All-Download-Portable-Windows.zip", "All-Download/All_Media_Download.exe", "All-Download/"),
        ("All-Download-Classique-Windows.zip", "All-Download-Setup.exe", ""),
    ):
        archive = folder / name
        require(archive.is_file(), f"Windows ZIP missing: {name}")
        verify_checksum(archive)
        with zipfile.ZipFile(archive) as zf:
            names = zf.namelist()
            require(len(names) == len(set(names)), f"Duplicate archive names: {name}")
            require(all(safe_name(n) for n in names), f"Unsafe ZIP path: {name}")
            require(executable in names, f"Windows EXE absent: {name}")
            require(f"{prefix}logo.jpg" in names and f"{prefix}logo.ico" in names,
                    f"Windows branding absent: {name}")
            require(f"{prefix}Code-source/yt_app.py" in names,
                    f"Source code absent: {name}")
            if prefix:
                require(all(n.startswith(prefix) for n in names),
                        "Portable ZIP extracts outside its own directory")
                for cat in CATEGORIES:
                    require(prefix + cat + "/" in names, f"Missing category {cat}")
                require(prefix + "Donnees/bin/" in names, "Missing local tools directory")
                require(not any(n.startswith(prefix + "Donnees/bin/") and
                                n != prefix + "Donnees/bin/" for n in names),
                        "Bundled temporary files found in portable tools folder")
                require(not any(n.startswith(prefix + "Donnees/") and
                                n not in {prefix + "Donnees/", prefix + "Donnees/bin/"}
                                for n in names),
                        "User configuration or run data leaked into portable release")
            else:
                require("INSTALLATION-WINDOWS.txt" in names, "Installer instructions absent")
            require(zf.testzip() is None, f"Corrupt ZIP member in {name}")
            with zf.open(executable) as exe:
                check_pe(exe.read(8192), executable, allow_setup_stub=not bool(prefix))
            print(f"  Windows ZIP verified: {name} ({len(names)} entries)")


def check_android(folder: Path, tag: str) -> None:
    require(bool(re.fullmatch(r"android-v\d+\.\d+\.\d+(?:-beta)?", tag)),
            f"Invalid Android release tag: {tag}")
    apk = folder / f"All-Download-Android-{tag.removeprefix('android-v')}.apk"
    verify_checksum(apk)
    with zipfile.ZipFile(apk) as zf:
        names = set(zf.namelist())
        require("AndroidManifest.xml" in names, "APK has no Android manifest")
        require("classes.dex" in names, "APK has no Dalvik bytecode")
        require(any(n.startswith("lib/arm64-v8a/") for n in names),
                "APK lacks 64-bit ARM support")
        require(any(n.startswith("lib/x86_64/") for n in names),
                "APK lacks 64-bit x86 emulator support")
    tools = Path(os.environ.get("ANDROID_HOME", "")) / "build-tools" / "35.0.0"
    signer = tools / "apksigner"
    aapt = tools / "aapt"
    require(signer.exists() and aapt.exists(), "Android SDK signing tools unavailable")
    verify = subprocess.run([str(signer), "verify", "--verbose", "--print-certs", str(apk)],
                            capture_output=True, text=True, timeout=180)
    require(verify.returncode == 0, f"Invalid APK signature: {verify.stderr[:500]}")
    require(re.search(r"Verified using v2 scheme.*:\s*true", verify.stdout, re.I),
            "Android 7+ v2 signature not verified")
    match = re.search(r"Signer #1 certificate SHA-256 digest:\s*([a-f0-9]{64})",
                      verify.stdout, re.I)
    require(match and match.group(1).lower() == ANDROID_CERT_SHA256,
            "Android release signing certificate changed unexpectedly")
    badging = subprocess.run([str(aapt), "dump", "badging", str(apk)],
                            capture_output=True, text=True, timeout=120)
    require(badging.returncode == 0, f"aapt cannot parse APK: {badging.stderr[:500]}")
    require(f"name='{ANDROID_PACKAGE}'" in badging.stdout, "Wrong Android package")
    require(f"versionName='{tag.removeprefix('android-v')}'" in badging.stdout,
            "Published APK version differs from its release tag")
    require("sdkVersion:'24'" in badging.stdout, "Unexpected Android minimum SDK")
    print("  Android APK verified: checksum, v2 signing, stable certificate, package, version, ABIs")


def linux_manifest(archive: Path) -> dict:
    """Compare uncompressed files in one sequential pass per archive."""
    tools = ROOT + "/Donnees/bin/"
    executables = {ROOT + "/All-Download-Linux", tools + "yt-dlp", tools + "ffmpeg",
                   tools + "ffprobe", tools + "deno"}
    required = executables | {ROOT + "/logo.jpg"}
    manifest = {}
    with tarfile.open(archive, mode="r|*") as tf:
        for member in tf:
            name = member.name
            require(name not in manifest, f"Duplicate TAR path: {name}")
            require(safe_name(name) and posixpath.normpath(name) == name and
                    (name == ROOT or name.startswith(ROOT + "/")),
                    f"Unsafe Linux TAR path: {name}")
            require(member.isfile() or member.isdir() or member.issym() or member.islnk(),
                    f"Unsupported TAR entry: {name}")
            if member.issym() or member.islnk():
                base = posixpath.dirname(name) if member.issym() else ""
                target = posixpath.normpath(posixpath.join(base, member.linkname))
                require(target.startswith(ROOT + "/"), f"Link escapes portable folder: {name}")
            if name in required:
                require(member.isfile(), f"Not a regular Linux file: {name}")
            digest = None
            if member.isfile():
                require(not name.startswith(ROOT + "/Donnees/") or name.startswith(tools),
                        f"Runtime file accidentally packaged: {name}")
                with tf.extractfile(member) as stream:
                    header = stream.read(4)
                    if name in executables:
                        require(member.mode & 0o111, f"Linux executable missing execute bit: {name}")
                        require(header == b"\x7fELF", f"Non-Linux executable included: {name}")
                    sha = hashlib.sha256(header)
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        sha.update(chunk)
                    digest = sha.digest()
            manifest[name] = (member.size, member.type, member.mode, member.linkname, digest)
    missing = required.difference(manifest)
    require(not missing, f"Missing Linux files: {sorted(missing)}")
    return manifest


def check_linux(folder: Path) -> None:
    manifests = []
    for extension in ("tar.gz", "tar.xz"):
        archive = folder / f"All-Download-Linux-x86_64.{extension}"
        verify_checksum(archive)
        manifests.append(linux_manifest(archive))
        print(f"  Linux {extension} verified: {len(manifests[-1])} paths, portable layout, ELF binaries")
    first, second = manifests
    differences = sorted(name for name in first.keys() | second.keys()
                         if first.get(name) != second.get(name))
    require(not differences, f"Linux archives differ: {differences[:10]}")
    print("  Linux portable archives have identical file contents, modes and links")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", choices=("windows", "android", "linux"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--tag", default="")
    args = parser.parse_args()
    require(args.folder.is_dir(), f"Missing asset directory: {args.folder}")
    {"windows": check_windows, "linux": check_linux}.get(args.platform, lambda _: None)(
        args.folder)
    if args.platform == "android":
        check_android(args.folder, args.tag)
    print(f"SUCCESS: published {args.platform} release assets verified")


if __name__ == "__main__":
    main()

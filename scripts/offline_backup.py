#!/usr/bin/env python3
"""Offline Git history and optional portable-data backup. Archives are NOT encrypted."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import zipfile

BUNDLE = "sources/all-download.bundle"
MANIFEST = "manifest.json"
CATEGORIES = frozenset(("Donnees", "AUTRES", "AUDIOS", "VIDÉOS", "GIFS",
                        "CHAÎNES", "PLAYLIST", "TWITCH"))
UNNEEDED = frozenset(("cache", "temporaires", "__pycache__", "webview",
                      "webview-recuperation", "webview-classique",
                      "webview-classique-recuperation"))
KEY_SUFFIXES = (".p12", ".pfx", ".jks", ".keystore", ".pem", ".key")
CHUNK = 1024 * 1024
MAX_FILES = 100_000
MAX_MANIFEST = 64 * 1024 * 1024

class BackupError(ValueError):
    pass

def digest_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()

def digest_zip_member(archive: zipfile.ZipFile, member: str) -> str:
    h = hashlib.sha256()
    with archive.open(member) as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()

def git(repo: Path, *args: str) -> bytes:
    p = subprocess.run(("git", "-C", str(repo), *args),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       check=False, timeout=120)
    if p.returncode:
        raise BackupError("Git : " + p.stderr.decode("utf-8", "replace")[-600:])
    return p.stdout.strip()

def fail_walk(error: OSError) -> None:
    # os.walk silently skips unreadable directories by default.
    raise error

def portable_files(root: Path):
    if not root.is_dir() or root.is_symlink():
        raise BackupError("Le dossier portable est absent ou symbolique.")
    for top in sorted(CATEGORIES):
        folder = root / top
        if not folder.exists():
            continue
        if folder.is_symlink():
            raise BackupError("Dossier symbolique non autorisé : " + top)
        if not folder.is_dir():
            continue
        for base, directories, names in os.walk(folder, followlinks=False, onerror=fail_walk):
            current = Path(base)
            for name in list(directories):
                child = current / name
                rel = child.relative_to(root)
                if child.is_symlink():
                    raise BackupError("Lien symbolique non autorisé : " + str(rel))
                if top == "Donnees" and len(rel.parts) == 2 and name.lower() in UNNEEDED:
                    directories.remove(name)
            for name in names:
                file = current / name
                rel = file.relative_to(root)
                if file.is_symlink():
                    raise BackupError("Lien symbolique non autorisé : " + str(rel))
                if not file.is_file() or name.lower().endswith(KEY_SUFFIXES):
                    continue
                yield file, "user-data/" + rel.as_posix()

def add_file(archive: zipfile.ZipFile, source: Path, name: str) -> dict:
    """Hash the exact bytes being archived, including large media, in one pass."""
    if not _safe_name(name):
        raise BackupError("Nom de fichier incompatible avec la restauration : " + name)
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as stream:
        before = os.fstat(stream.fileno())
        info = zipfile.ZipInfo.from_file(source, name, strict_timestamps=False)
        info.compress_type = zipfile.ZIP_DEFLATED
        with archive.open(info, "w") as target:
            for chunk in iter(lambda: stream.read(CHUNK), b""):
                target.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        after = os.fstat(stream.fileno())
    if size != before.st_size or before.st_mtime_ns != after.st_mtime_ns or size != after.st_size:
        raise BackupError("Fichier modifié pendant la sauvegarde : " + name)
    return {"path": name, "size": size, "sha256": digest.hexdigest()}

def make_backup(repo: Path, output: Path, data_root: Path | None = None,
                allow_sensitive: bool = False) -> None:
    repo = repo.resolve()
    output = output.parent.resolve() / output.name
    sidecar = Path(str(output) + ".sha256")
    if any(p.exists() or p.is_symlink() for p in (output, sidecar)):
        raise BackupError("Cette sauvegarde existe déjà : aucun écrasement autorisé.")
    if data_root is not None and not allow_sensitive:
        raise BackupError("Les données peuvent contenir des cookies : ajoutez --accept-unencrypted.")
    if not (repo / ".git").exists():
        raise BackupError("Cloner le dépôt avec Git : archive ZIP GitHub insuffisante.")
    if output.is_relative_to(repo):
        raise BackupError("Placer la sauvegarde hors du dépôt Git.")
    if data_root is not None and any(output.is_relative_to((data_root / top).resolve())
                                     for top in CATEGORIES):
        raise BackupError("Placer la sauvegarde hors des dossiers à sauvegarder.")
    output.parent.mkdir(parents=True, exist_ok=True)
    git(repo, "rev-parse", "--verify", "HEAD")
    if git(repo, "rev-parse", "--is-shallow-repository") == b"true":
        raise BackupError("Historique Git incomplet. Exécuter git fetch --unshallow --tags.")
    with tempfile.TemporaryDirectory(prefix="all-download-backup-", dir=output.parent) as scratch:
        scratch = Path(scratch)
        bundle = scratch / "sources.bundle"
        git(repo, "bundle", "create", str(bundle), "--all")
        members = [(bundle, BUNDLE)]
        if data_root is not None:
            members.extend(portable_files(data_root))
        if len(members) > MAX_FILES:
            raise BackupError("Trop de fichiers pour une seule sauvegarde.")
        manifest = {"format": 1, "product": "All-Download", "encrypted": False, "files": []}
        candidate = scratch / "backup.zip"
        with zipfile.ZipFile(candidate, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=4, allowZip64=True) as archive:
            for source, name in members:
                manifest["files"].append(add_file(archive, source, name))
            payload = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")
            if len(payload) > MAX_MANIFEST:
                raise BackupError("Manifeste trop volumineux.")
            archive.writestr(MANIFEST, payload)
        checksum = digest_file(candidate)
        # Reserve both names exclusively, even if another backup finished meanwhile.
        with output.open("xb"):
            pass
        try:
            stream = sidecar.open("x", encoding="utf-8")
            try:
                with stream:
                    stream.write(checksum + "  " + output.name + "\n")
                os.replace(candidate, output)
            except BaseException:
                sidecar.unlink(missing_ok=True)
                raise
        except BaseException:
            output.unlink(missing_ok=True)
            raise

def _safe_name(name: str) -> bool:
    p = PurePosixPath(name)
    return (p.as_posix() == name and not name.startswith("/") and "\\" not in name and
            ":" not in name and "\x00" not in name and
            all(part not in ("", ".", "..") for part in p.parts) and
            (name == BUNDLE or
             (len(p.parts) >= 3 and p.parts[0] == "user-data" and
              p.parts[1] in CATEGORIES)))

def verify_backup(backup: Path) -> dict:
    sidecar = Path(str(backup) + ".sha256")
    if sidecar.is_file():
        expected = sidecar.read_text("utf-8").removesuffix("\n")
        if expected != digest_file(backup) + "  " + backup.name:
            raise BackupError("Empreinte SHA-256 de l'archive incorrecte.")
    with zipfile.ZipFile(backup) as archive:
        entries = archive.infolist()
        names = [item.filename for item in entries]
        if names.count(MANIFEST) != 1 or len(names) != len(set(names)):
            raise BackupError("Manifeste absent ou noms dupliqués.")
        if archive.getinfo(MANIFEST).file_size > MAX_MANIFEST:
            raise BackupError("Manifeste trop volumineux.")
        manifest = json.loads(archive.read(MANIFEST))
        if (not isinstance(manifest, dict) or manifest.get("format") != 1 or
                manifest.get("product") != "All-Download"):
            raise BackupError("Format de sauvegarde inconnu.")
        records = manifest.get("files")
        if not isinstance(records, list) or len(records) > MAX_FILES or not all(
                isinstance(r, dict) and isinstance(r.get("path"), str) for r in records):
            raise BackupError("Liste de fichiers invalide.")
        expected_names = {record["path"] for record in records}
        if not expected_names or BUNDLE not in expected_names or len(expected_names) != len(records):
            raise BackupError("Fichiers du bundle manquants ou dupliqués.")
        if set(names) != expected_names | {MANIFEST}:
            raise BackupError("Fichier inattendu dans l'archive.")
        for record in records:
            name = record["path"]
            if not _safe_name(name):
                raise BackupError("Chemin d'archive dangereux.")
            info = archive.getinfo(name)
            if info.is_dir() or ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise BackupError("Lien symbolique ou répertoire interdit.")
            if not isinstance(record.get("size"), int) or info.file_size != record["size"]:
                raise BackupError("Taille de fichier incorrecte : " + name)
            if digest_zip_member(archive, name) != record.get("sha256"):
                raise BackupError("SHA-256 invalide : " + name)
    return manifest

def restore_backup(backup: Path, destination: Path) -> None:
    verify_backup(backup)
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise BackupError("Destination déjà présente : récupération sans écrasement uniquement.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="all-download-restore-", dir=destination.parent) as temp:
        bundle = Path(temp) / "source.bundle"
        staged = Path(temp).resolve() / "restored"
        with zipfile.ZipFile(backup) as archive:
            with archive.open(BUNDLE) as source, bundle.open("wb") as output:
                shutil.copyfileobj(source, output, length=CHUNK)
            # A regular clone would skip remote-only refs and point origin at
            # the temporary bundle. Keep every bundled ref and work offline.
            staged.mkdir()
            git(staged, "clone", "--mirror", "--quiet", str(bundle), ".git")
            git(staged, "config", "core.bare", "false")
            git(staged, "config", "--remove-section", "remote.origin")
            git(staged, "read-tree", "--reset", "-u", "HEAD")
            for item in archive.namelist():
                if not item.startswith("user-data/"):
                    continue
                target = staged / item.removeprefix("user-data/")
                if target.parent.resolve() != target.parent:
                    raise BackupError("Dossier de restauration redirigé : " + item)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=CHUNK)
                if (item.startswith("user-data/Donnees/bin/") and
                        (archive.getinfo(item).external_attr >> 16) & 0o100):
                    target.chmod(target.stat().st_mode | 0o100)
        if destination.exists() or destination.is_symlink():
            raise BackupError("Destination déjà présente.")
        staged.rename(destination)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create")
    create.add_argument("--repository", type=Path, default=Path.cwd())
    create.add_argument("--output", required=True, type=Path)
    create.add_argument("--data-root", type=Path)
    create.add_argument("--accept-unencrypted", action="store_true")
    check = sub.add_parser("verify")
    check.add_argument("backup", type=Path)
    restore = sub.add_parser("restore")
    restore.add_argument("backup", type=Path)
    restore.add_argument("--destination", type=Path, required=True)
    a = parser.parse_args()
    try:
        if a.action == "create":
            make_backup(a.repository, a.output, a.data_root, a.accept_unencrypted)
            print("Sauvegarde et SHA-256 créés (non chiffrés) :", a.output)
        elif a.action == "verify":
            print("Sauvegarde vérifiée :", len(verify_backup(a.backup)["files"]), "fichiers")
        else:
            restore_backup(a.backup, a.destination)
            print("Restauration hors ligne réussie :", a.destination)
        return 0
    except (BackupError, OSError, ValueError, subprocess.TimeoutExpired,
            zipfile.BadZipFile) as error:
        parser.exit(1, "Erreur : " + str(error) + "\n")

if __name__ == "__main__":
    raise SystemExit(main())

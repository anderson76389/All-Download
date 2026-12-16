#!/usr/bin/env python3
"""Read-only, low-cost weekly GitHub metadata check: no video/API scraping or builds."""
from __future__ import annotations
import json
import os
import re
from urllib.request import Request, urlopen

UPSTREAMS = (
    ("yt-dlp", "yt-dlp/yt-dlp"),
    ("FFmpeg-Builds", "yt-dlp/FFmpeg-Builds"),
    ("TwitchDownloader", "lay295/TwitchDownloader"),
    ("Deno", "denoland/deno"),
)
MAX_RESPONSE = 2_000_000
VERSION = re.compile(r"^[A-Za-z0-9._+/-]{1,100}$")

REQUIRED_FILES = {
    "yt-dlp/yt-dlp": ("yt-dlp.exe", "yt-dlp_linux"),
    "yt-dlp/FFmpeg-Builds": ("ffmpeg-master-latest-win64-gpl.zip",
                             "ffmpeg-master-latest-linux64-gpl.tar.xz"),
    "denoland/deno": ("deno-x86_64-pc-windows-msvc.zip",),
}


def check_assets(slug: str, assets: list) -> None:
    if not isinstance(assets, list):
        raise ValueError("Liste de fichiers invalide.")
    names = set()
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("state") != "uploaded":
            continue
        name = asset.get("name")
        size = asset.get("size")
        if not isinstance(name, str) or type(size) is not int or size <= 0:
            continue
        if slug == "denoland/deno":
            digest = asset.get("digest")
            if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest):
                continue
        names.add(name)
    if slug == "lay295/TwitchDownloader":
        if not any(re.fullmatch(r"TwitchDownloaderCLI-.+-Windows-x64\.zip", name)
                   for name in names):
            raise ValueError("Archive TwitchDownloaderCLI Windows x64 indisponible.")
        return
    missing = [name for name in REQUIRED_FILES[slug] if name not in names]
    if missing:
        raise ValueError("Fichiers absents ou incomplets : " + ", ".join(missing))


def fetch_latest(slug: str) -> dict:
    if slug not in {item[1] for item in UPSTREAMS}:
        raise ValueError("Upstream not explicitly allowed.")
    # Both desktop editions use the fixed FFmpeg tag in their download URLs.
    endpoint = "tags/latest" if slug == "yt-dlp/FFmpeg-Builds" else "latest"
    request = Request("https://api.github.com/repos/" + slug + "/releases/" + endpoint,
                      headers={"User-Agent": "All-Download-maintenance-check",
                               "Accept": "application/vnd.github+json"})
    # Limit authentication to the initial request to the allowlisted GitHub API.
    token = os.environ.get("UPSTREAM_GITHUB_TOKEN")
    if token:
        request.add_unredirected_header("Authorization", "Bearer " + token)
    with urlopen(request, timeout=9) as response:
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Upstream response oversized.")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("Réponse GitHub invalide.")
    tag = obj.get("tag_name", "")
    page = obj.get("html_url", "")
    if not isinstance(tag, str) or not VERSION.fullmatch(tag):
        raise ValueError("Unexpected upstream version.")
    if not isinstance(page, str) or not page.startswith(
            "https://github.com/" + slug + "/releases/tag/"):
        raise ValueError("Unexpected upstream release URL.")
    check_assets(slug, obj.get("assets"))
    return {"tag": tag, "url": page}

def main() -> int:
    lines = ["### Sources externes All-Download (vérification hebdomadaire)",
             "",
             "| Dépendance | Release actuelle amont |",
             "|:--|:--|"]
    failures = []
    for name, repo in UPSTREAMS:
        try:
            release = fetch_latest(repo)
            lines.append("| " + name + " | " + release["tag"] + " |")
            print(name + ": " + release["tag"] + " -> " + release["url"])
        except (OSError, TimeoutError, ValueError, TypeError, KeyError) as error:
            failures.append(name)
            lines.append("| " + name + " | " + str(error)[:180].replace("|", "/") + " |")
            print("::warning::" + name + " : " + str(error)[:180])
    lines.extend(["", "Lecture seule : aucune mise à jour automatique, aucun téléchargement "
                  "de média, aucun test de compatibilité prétendu réussi."])
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as output:
            output.write("\n".join(lines) + "\n")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())

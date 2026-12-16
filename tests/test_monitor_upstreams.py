"""Upstream maintenance must make at most one bounded request per known project."""
import io
import json
from unittest import mock
import unittest

from scripts.monitor_upstreams import check_assets, fetch_latest, MAX_RESPONSE

class FakeReply(io.BytesIO):
    def __enter__(self):
        return self
    def __exit__(self, *_):
        self.close()

class UpstreamMonitorTests(unittest.TestCase):
    def test_only_fixed_official_repos_and_read_only_api(self):
        data = {"tag_name": "2026.11.12",
                "assets": [{"name": name, "size": 20, "state": "uploaded"}
                           for name in ("yt-dlp.exe", "yt-dlp_linux")],
                "html_url": "https://github.com/yt-dlp/yt-dlp/releases/tag/2026.11.12"}
        with mock.patch("scripts.monitor_upstreams.urlopen",
                        return_value=FakeReply(json.dumps(data).encode())) as call:
            self.assertEqual("2026.11.12", fetch_latest("yt-dlp/yt-dlp")["tag"])
            request = call.call_args.args[0]
            self.assertEqual("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
                             request.full_url)
            self.assertEqual(9, call.call_args.kwargs["timeout"])
        with self.assertRaises(ValueError):
            fetch_latest("attacker/repo")

    def test_auth_is_optional_and_not_forwarded_on_redirect(self):
        from urllib.request import HTTPRedirectHandler
        for token in ("", "test-token"):
            with self.subTest(authenticated=bool(token)), mock.patch.dict(
                    "os.environ", {"UPSTREAM_GITHUB_TOKEN": token}), mock.patch(
                    "scripts.monitor_upstreams.urlopen", side_effect=TimeoutError) as call:
                with self.assertRaises(TimeoutError):
                    fetch_latest("denoland/deno")
                call.assert_called_once()
                req = call.call_args.args[0]
                self.assertEqual(req.get_header("Authorization"), "Bearer " + token if token else None)
                redirected = HTTPRedirectHandler().redirect_request(
                    req, None, 302, "Found", {}, "https://example.invalid/elsewhere")
                self.assertFalse(redirected.has_header("Authorization"))

    def test_missing_empty_or_unfinished_download_fails(self):
        windows = {"name": "yt-dlp.exe", "size": 100, "state": "uploaded"}
        linux = dict(windows, name="yt-dlp_linux")
        for files in ([windows], [linux], [windows, dict(linux, size=0)],
                      [windows, dict(linux, state="starter")], None):
            with self.subTest(files=files), self.assertRaises(ValueError):
                check_assets("yt-dlp/yt-dlp", files)

    def test_deno_requires_digest_and_twitch_requires_cli(self):
        deno = {"name": "deno-x86_64-pc-windows-msvc.zip", "size": 50, "state": "uploaded"}
        with self.assertRaises(ValueError):
            check_assets("denoland/deno", [deno])
        check_assets("denoland/deno", [dict(deno, digest="sha256:" + "a" * 64)])
        with self.assertRaises(ValueError):
            check_assets("lay295/TwitchDownloader", [dict(deno, name="TwitchDownloaderGUI-1-Windows-x64.zip")])
        check_assets("lay295/TwitchDownloader", [dict(deno, name="TwitchDownloaderCLI-1-Windows-x64.zip")])

    def test_rejects_untrusted_release_urls_and_oversize(self):
        data = {"tag_name": "2026.11.12",
                "html_url": "https://github.com/attacker/repo/releases/tag/2026.11.12"}
        with mock.patch("scripts.monitor_upstreams.urlopen",
                        return_value=FakeReply(json.dumps(data).encode())):
            with self.assertRaises(ValueError):
                fetch_latest("yt-dlp/yt-dlp")
        with mock.patch("scripts.monitor_upstreams.urlopen",
                        return_value=FakeReply(b"x" * (MAX_RESPONSE + 1))):
            with self.assertRaises(ValueError):
                fetch_latest("yt-dlp/yt-dlp")

if __name__ == "__main__":
    unittest.main()

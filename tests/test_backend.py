import asyncio
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import main


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.plugin = main.Plugin()

    def test_track_conversion_handles_flat_youtube_entry(self):
        track = self.plugin._track_from_info({
            "id": "abcdefghijk",
            "title": "Track",
            "channel": "Composer - Topic",
            "duration": 12,
            "extractor_key": "Youtube",
        })
        self.assertEqual(track["webpage_url"], "https://www.youtube.com/watch?v=abcdefghijk")
        self.assertEqual(track["cache_key"], "abcdefghijk")
        self.assertEqual(track["source"], "youtube")

    def test_track_conversion_uses_safe_key_for_non_youtube_url(self):
        url = "https://composer.bandcamp.com/track/a-song"
        track = self.plugin._track_from_info({
            "id": "artist/unsafe*id",
            "title": "A Song",
            "webpage_url": url,
            "extractor_key": "Bandcamp",
        })
        self.assertEqual(track["webpage_url"], url)
        self.assertNotIn("/", track["cache_key"])
        self.assertNotIn("*", track["cache_key"])
        self.assertEqual(len(track["cache_key"]), 32)

    def test_detect_game_trusts_app_registry_without_proc_scan(self):
        with mock.patch.object(self.plugin, "_resolve_steam_name_from_appid", return_value="Celeste"), mock.patch.object(
            self.plugin, "_sniff_processes"
        ) as sniff:
            result = asyncio.run(self.plugin.detect_game("Celeste", 504230, ""))
        self.assertEqual(result["name"], "Celeste")
        self.assertEqual(result["appid"], 504230)
        self.assertEqual(result["source"], "steam")
        sniff.assert_not_called()

    def test_generic_emulator_is_not_reported_as_the_game_without_rom_evidence(self):
        with mock.patch.object(self.plugin, "_resolve_steam_name_from_appid", return_value="Dolphin Emulator"), mock.patch.object(
            self.plugin, "_sniff_processes", return_value=None
        ):
            result = asyncio.run(self.plugin.detect_game("Dolphin Emulator", 123, ""))
        self.assertEqual(result["name"], "")
        self.assertEqual(result["source"], "none")

    def test_detect_game_replaces_generic_emulator_with_rom(self):
        evidence = {
            "name": "Super Mario Galaxy",
            "process": "dolphin-emu",
            "source": "emulator",
            "pid": 42,
            "confidence": 0.85,
        }
        with mock.patch.object(self.plugin, "_resolve_steam_name_from_appid", return_value="Dolphin Emulator"), mock.patch.object(
            self.plugin, "_sniff_processes", return_value=evidence
        ):
            result = asyncio.run(self.plugin.detect_game("Dolphin Emulator", 123, "dolphin-emu"))
        self.assertEqual(result["name"], "Super Mario Galaxy")
        self.assertEqual(result["source"], "both")
        self.assertEqual(result["detector_source"], "emulator")

    def test_ytdlp_commands_enable_bundled_quickjs(self):
        self.plugin._working_ytdlp_supports_js = True
        completed = SimpleNamespace(returncode=0, stdout=b"{}", stderr=b"")
        with mock.patch.object(self.plugin, "_find_ytdlp", return_value=["yt-dlp"]), mock.patch.object(
            self.plugin, "_find_js_runtime", return_value="quickjs:/plugin/bin/qjs"
        ), mock.patch("subprocess.run", return_value=completed) as run:
            code, _output = self.plugin._run_ytdlp(["--dump-single-json", "URL"], 30)
        self.assertEqual(code, 0)
        command = run.call_args.args[0]
        self.assertIn("--ignore-config", command)
        self.assertEqual(command[command.index("--js-runtimes") + 1], "quickjs:/plugin/bin/qjs")

    def test_lastfm_request_is_signed_and_does_not_send_secret(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return b'{"nowplaying": {}}'
        settings = {"lastfm": {"api_key": "public", "api_secret": "private"}}
        with mock.patch.object(self.plugin, "_read_settings", return_value=settings), mock.patch(
            "urllib.request.urlopen", return_value=Response()
        ) as urlopen:
            self.plugin._lastfm_call("track.updateNowPlaying", {"artist": "Artist", "track": "Song"})
        posted = urlopen.call_args.args[0].data.decode("utf-8")
        self.assertIn("api_sig=", posted)
        self.assertNotIn("private", posted)
        self.assertIn("artist=Artist", posted)

    def test_lastfm_short_tracks_are_not_scrobbled(self):
        with mock.patch.object(self.plugin, "_lastfm_settings", return_value={"session_key": "session"}), mock.patch.object(
            self.plugin, "_lastfm_call"
        ) as call:
            result = asyncio.run(self.plugin.lastfm_scrobble({"title": "Jingle", "uploader": "Artist", "duration": 30}, 1))
        self.assertEqual(result["skipped"], "track is too short for Last.fm")
        call.assert_not_called()

    def test_prepare_track_never_uses_untrusted_id_as_output_path(self):
        with tempfile.TemporaryDirectory() as music_dir, mock.patch.object(main, "MUSIC_DIR", music_dir), mock.patch.object(
            self.plugin, "_run_ytdlp", return_value=(0, "")
        ) as run:
            result = asyncio.run(self.plugin.prepare_track({
                "id": "../../bad*id",
                "title": "Bad",
                "webpage_url": "https://example.test/audio",
            }))
        self.assertIn("error", result)
        output_template = run.call_args.args[0][run.call_args.args[0].index("-o") + 1]
        self.assertTrue(os.path.abspath(output_template).startswith(os.path.abspath(music_dir) + os.sep))
        self.assertNotIn("..", os.path.basename(output_template))
        self.assertNotIn("*", os.path.basename(output_template))

    def test_resolve_music_dir_prefers_shm_when_available(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
                resolved = main._resolve_music_dir("shm")
                self.assertEqual(resolved, "/dev/shm/decktune-music")
            resolved_tmp = main._resolve_music_dir("tmp")
            self.assertEqual(resolved_tmp, os.path.join(tempfile.gettempdir(), "decktune-music"))

    def test_set_cache_storage_switches_directory(self):
        settings = {}
        with tempfile.TemporaryDirectory() as root_dir:
            old_dir = os.path.join(root_dir, "old")
            new_dir = os.path.join(root_dir, "new")
            os.makedirs(old_dir, exist_ok=True)
            test_file = os.path.join(old_dir, "track.opus")
            with open(test_file, "w") as f:
                f.write("audio")
            with mock.patch.object(self.plugin, "_read_settings", return_value=settings), mock.patch.object(
                self.plugin, "_write_settings", side_effect=lambda d: settings.update(d)
            ), mock.patch.object(
                main, "_resolve_music_dir", side_effect=lambda pref: new_dir if pref == "tmp" else old_dir
            ), mock.patch.object(main, "MUSIC_DIR", old_dir):
                res = asyncio.run(self.plugin.set_cache_storage("tmp"))
                self.assertEqual(settings["cache_storage"], "tmp")
                self.assertTrue(os.path.exists(os.path.join(new_dir, "track.opus")))
                self.assertFalse(os.path.exists(test_file))
                self.assertEqual(res["dir"], new_dir)


if __name__ == "__main__":
    unittest.main()

import json
import os
import tempfile
import unittest
from urllib.parse import unquote

from soundtrack import (
    SoundtrackResolver,
    canonical_game_name,
    extract_track_position,
    fallback_track_sort_key,
    parse_json_documents,
    score_collection,
)


def make_track(entry):
    item_id = str(entry.get("id") or "")
    return {
        "id": item_id,
        "title": entry.get("title") or "Unknown",
        "uploader": entry.get("uploader") or "Artist",
        "duration": entry.get("duration") or 0,
        "thumbnail": "",
        "webpage_url": f"https://www.youtube.com/watch?v={item_id}",
        "url": f"https://www.youtube.com/watch?v={item_id}",
        "source": "youtube",
        "type": "song",
    }


class FakeRunner:
    def __init__(self, discovery_entries, collections, fallback=None):
        self.discovery_entries = discovery_entries
        self.collections = collections
        self.fallback = fallback or {"entries": []}
        self.calls = []

    def __call__(self, args, timeout):
        self.calls.append((list(args), timeout))
        target = args[-1]
        if isinstance(target, str) and (
            "youtube.com/results" in target or "music.youtube.com/search" in target
        ):
            return 0, json.dumps({"entries": self.discovery_entries}) + "\nwarning after json"
        if target in self.collections:
            return 0, json.dumps(self.collections[target])
        if isinstance(target, str) and target.startswith("ytsearch200:"):
            return 0, json.dumps(self.fallback)
        return 1, "not found"


class SoundtrackHelpersTests(unittest.TestCase):
    def test_json_parser_ignores_trailing_diagnostics_and_reads_multiple_docs(self):
        text = 'noise\n{"a": 1}\n{"entries": [{"id": "x"}]}\nERROR: tail'
        self.assertEqual(parse_json_documents(text), [{"a": 1}, {"entries": [{"id": "x"}]}])

    def test_canonical_name_keeps_sequel_but_removes_store_edition(self):
        self.assertEqual(canonical_game_name("/games/Hades II.exe"), "Hades II")
        self.assertEqual(canonical_game_name("Celeste - Deluxe Edition"), "Celeste")
        self.assertEqual(canonical_game_name(".hack//G.U. Last Recode"), ".hack//G.U. Last Recode")

    def test_track_number_parser_does_not_use_game_sequel_or_year(self):
        self.assertEqual(extract_track_position("Persona 5 OST 01 - Wake Up", "Persona 5"), (1, 1))
        self.assertEqual(extract_track_position("Disc 2 Track 07 - Finale"), (2, 7))
        self.assertEqual(
            extract_track_position("[Official] Celeste Original Soundtrack - 05 - Postcard", "Celeste"),
            (1, 5),
        )
        self.assertIsNone(extract_track_position("Hades (2020) Official Soundtrack", "Hades"))

    def test_official_album_scores_above_remix(self):
        official = score_collection(
            "Celeste",
            "Celeste: Original Soundtrack",
            "https://music.youtube.com/playlist?list=OLAK5uy_example",
            "Lena Raine - Topic",
            21,
            21,
        )
        remix = score_collection(
            "Celeste",
            "Celeste Piano Covers and Remixes",
            "https://youtube.com/playlist?list=PLfan",
            "Fan",
            40,
            21,
        )
        self.assertGreater(official, remix + 60)

    def test_fallback_sort_places_numbered_tracks_numerically(self):
        tracks = [{"title": "10 - Ten"}, {"title": "2 - Two"}, {"title": "No number"}]
        tracks.sort(key=lambda track: fallback_track_sort_key(track, "Game"))
        self.assertEqual([track["title"] for track in tracks], ["2 - Two", "10 - Ten", "No number"])


class SoundtrackResolverTests(unittest.TestCase):
    def test_extracts_entire_playlist_and_uses_playlist_index_not_title_number(self):
        playlist_url = "https://www.youtube.com/playlist?list=PLofficial"
        discovery = [{
            "id": "PLofficial",
            "title": "Test Game Original Soundtrack",
            "url": playlist_url,
            "playlist_count": 3,
        }]
        # Deliberately scrambled extraction order and misleading title numbers.
        collection = {
            "id": "PLofficial",
            "title": "Test Game Original Soundtrack",
            "webpage_url": playlist_url,
            "playlist_count": 3,
            "entries": [
                {"id": "c", "title": "01 - Third", "playlist_index": 3},
                {"id": "a", "title": "99 - First", "playlist_index": 1},
                {"id": "b", "title": "50 - Second", "playlist_index": 2},
            ],
        }
        runner = FakeRunner(discovery, {playlist_url: collection})

        def no_musicbrainz(_url):
            raise OSError("offline")

        with tempfile.TemporaryDirectory() as directory:
            resolver = SoundtrackResolver(
                runner,
                make_track,
                cache_file=os.path.join(directory, "cache.json"),
                http_json=no_musicbrainz,
            )
            result = resolver.resolve("Test Game")

        self.assertEqual([track["id"] for track in result["tracks"]], ["a", "b", "c"])
        self.assertEqual([track["track_number"] for track in result["tracks"]], [1, 2, 3])
        self.assertTrue(result["complete"])
        self.assertEqual(result["ordering"], "playlist")
        self.assertEqual(result["expected_tracks"], 3)
        self.assertFalse(result["truncated"])

    def test_musicbrainz_reorders_a_non_official_playlist(self):
        playlist_url = "https://www.youtube.com/playlist?list=PLfan"
        discovery = [{
            "id": "PLfan",
            "title": "Order Game Complete OST",
            "url": playlist_url,
            "playlist_count": 3,
        }]
        collection = {
            "id": "PLfan",
            "title": "Order Game Complete OST",
            "webpage_url": playlist_url,
            "playlist_count": 3,
            "entries": [
                {"id": "two", "title": "Second", "playlist_index": 1, "duration": 20},
                {"id": "three", "title": "Third", "playlist_index": 2, "duration": 30},
                {"id": "one", "title": "First", "playlist_index": 3, "duration": 10},
            ],
        }
        runner = FakeRunner(discovery, {playlist_url: collection})

        search = {
            "releases": [{
                "id": "release-id",
                "score": 100,
                "title": "Order Game: Original Soundtrack",
                "status": "Official",
                "country": "XW",
                "track-count": 3,
                "text-representation": {"language": "eng"},
                "release-group": {
                    "primary-type": "Album",
                    "secondary-types": ["Soundtrack"],
                },
            }]
        }
        details = {
            "id": "release-id",
            "title": "Order Game: Original Soundtrack",
            "artist-credit": [{"name": "Composer"}],
            "media": [{
                "position": 1,
                "track-count": 3,
                "tracks": [
                    {"position": 1, "title": "First", "length": 10_000},
                    {"position": 2, "title": "Second", "length": 20_000},
                    {"position": 3, "title": "Third", "length": 30_000},
                ],
            }],
            "relations": [],
        }

        def musicbrainz(url):
            return details if "/release/release-id?" in unquote(url) else search

        resolver = SoundtrackResolver(runner, make_track, http_json=musicbrainz)
        result = resolver.resolve("Order Game")

        self.assertEqual([track["title"] for track in result["tracks"]], ["First", "Second", "Third"])
        self.assertEqual(result["ordering"], "musicbrainz")
        self.assertEqual(result["verified_by"], "musicbrainz")
        self.assertTrue(result["complete"])

    def test_limit_is_only_an_explicit_compatibility_view(self):
        playlist_url = "https://www.youtube.com/playlist?list=PLall"
        discovery = [{"id": "PLall", "title": "Long Game Original Soundtrack", "url": playlist_url}]
        collection = {
            "id": "PLall",
            "title": "Long Game Original Soundtrack",
            "webpage_url": playlist_url,
            "playlist_count": 5,
            "entries": [
                {"id": str(index), "title": f"Track {index}", "playlist_index": index}
                for index in range(1, 6)
            ],
        }
        runner = FakeRunner(discovery, {playlist_url: collection})
        resolver = SoundtrackResolver(runner, make_track, http_json=lambda _url: (_ for _ in ()).throw(OSError()))
        result = resolver.resolve("Long Game", limit=2)
        self.assertEqual(len(result["tracks"]), 2)
        self.assertEqual(result["expected_tracks"], 5)
        self.assertTrue(result["truncated"])


if __name__ == "__main__":
    unittest.main()

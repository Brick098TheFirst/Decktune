import os
import struct
import tempfile
import unittest
import zlib

from game_detection import (
    clean_game_name,
    emulator_rom_name,
    emulator_window_name,
    normalize_steam_appid,
    parse_binary_vdf,
    process_candidate_score,
    process_is_skipped,
    shortcut_appid,
    shortcut_name_for_appid,
    shortcut_records,
)


def cstring(value):
    return value.encode("utf-8") + b"\0"


def string_field(key, value):
    return b"\x01" + cstring(key) + cstring(value)


def int_field(key, value):
    return b"\x02" + cstring(key) + struct.pack("<I", value & 0xFFFFFFFF)


def shortcut_file(name, exe, appid=None):
    fields = b""
    if appid is not None:
        fields += int_field("appid", appid)
    fields += string_field("AppName", name)
    fields += string_field("Exe", exe)
    fields += int_field("LastPlayTime", 123)
    record = b"\x00" + cstring("0") + fields + b"\x08"
    return b"\x00" + cstring("shortcuts") + record + b"\x08\x08"


class ProcessDetectionHelperTests(unittest.TestCase):
    def test_skip_filter_is_not_substring_based(self):
        self.assertTrue(process_is_skipped("steamwebhelper"))
        self.assertTrue(process_is_skipped("sh"))
        # These were false negatives under the old `s in name` implementation.
        self.assertFalse(process_is_skipped("ShovelKnight.exe"))
        self.assertFalse(process_is_skipped("CivilizationVI.exe"))
        self.assertFalse(process_is_skipped("Obscure.exe"))
        self.assertFalse(process_is_skipped("SteamWorldDig2.exe"))

    def test_emulator_rom_is_extracted_and_region_tags_removed(self):
        dolphin = [
            "flatpak", "run", "org.DolphinEmu.dolphin-emu", "-b", "-e",
            "/home/deck/Emulation/roms/wii/Super Mario Galaxy (USA) (Rev 1).rvz",
        ]
        retroarch = [
            "retroarch", "-L", "/cores/snes9x_libretro.so",
            "/roms/SNES/Chrono Trigger (USA) [!].sfc",
        ]
        self.assertEqual(emulator_rom_name(dolphin), "Super Mario Galaxy")
        self.assertEqual(emulator_rom_name(retroarch), "Chrono Trigger")
        self.assertIsNone(emulator_rom_name(["wine", "game.exe"]))

    def test_emulator_window_title_is_a_fallback_when_no_rom_argument_exists(self):
        self.assertEqual(
            emulator_window_name("The Legend of Zelda: Twilight Princess | Dolphin 5.0"),
            "The Legend Of Zelda: Twilight Princess",
        )
        self.assertEqual(emulator_window_name("Chrono Trigger - RetroArch"), "Chrono Trigger")
        self.assertIsNone(emulator_window_name("A normal desktop window"))

    def test_clean_name_keeps_alphanumeric_sequel(self):
        self.assertEqual(clean_game_name("/Games/XCOM2/XCOM2.exe"), "XCOM2")
        self.assertEqual(clean_game_name("UndertaleYellow.exe"), "Undertale Yellow")

    def test_confidence_prioritizes_registry_and_known_games(self):
        self.assertGreater(
            process_candidate_score(steam_name=True),
            process_candidate_score(windows_exe=True, game_path=True),
        )
        self.assertGreater(
            process_candidate_score(known=True),
            process_candidate_score(emulator_rom=True),
        )
        self.assertGreater(
            process_candidate_score(steam_name=True),
            process_candidate_score(known=True),
        )


class ShortcutVdfTests(unittest.TestCase):
    def test_parses_modern_stored_shortcut_appid(self):
        data = shortcut_file("Undertale Yellow", '"/games/UndertaleYellow.exe"', 0xF1234567)
        parsed = parse_binary_vdf(data)
        self.assertIn("shortcuts", parsed)
        records = shortcut_records(data)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["AppName"], "Undertale Yellow")
        self.assertEqual(shortcut_appid(records[0]), 0xF1234567)

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "shortcuts.vdf")
            with open(path, "wb") as handle:
                handle.write(data)
            self.assertEqual(shortcut_name_for_appid([path], 0xF1234567), "Undertale Yellow")
            long_id = (0xF1234567 << 32) | 0x02000000
            self.assertEqual(shortcut_name_for_appid([path], long_id), "Undertale Yellow")

    def test_legacy_shortcut_crc_is_supported(self):
        name = "Legacy Game"
        exe = '"/games/Legacy Game/game.exe"'
        data = shortcut_file(name, exe)
        expected = (zlib.crc32((exe + name).encode("utf-8")) | 0x80000000) & 0xFFFFFFFF
        record = shortcut_records(data)[0]
        self.assertEqual(shortcut_appid(record), expected)

    def test_normalizes_64_bit_rungameid(self):
        appid = 0xE1234567
        self.assertEqual(normalize_steam_appid((appid << 32) | 0x02000000), appid)
        self.assertEqual(normalize_steam_appid(str(appid)), appid)


if __name__ == "__main__":
    unittest.main()

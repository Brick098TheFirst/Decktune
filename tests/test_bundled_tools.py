import hashlib
import os
import subprocess
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class BundledToolsTests(unittest.TestCase):
    def test_portable_ytdlp_version_and_checksum(self):
        path = os.path.join(ROOT, "bin", "yt-dlp-py")
        with open(path, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        self.assertEqual(digest, "f1de0e9762763d0251b3f2423c8758bf3ef91645ccee8921bab302ab11ea7e70")
        result = subprocess.run(
            [sys.executable, path, "--ignore-config", "--version"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), "2026.07.04")

    def test_quickjs_runtime_and_checksum(self):
        path = os.path.join(ROOT, "bin", "qjs")
        with open(path, "rb") as handle:
            digest = hashlib.sha256(handle.read()).hexdigest()
        self.assertEqual(digest, "a3a27652ab0159683431ad388eec7d1ba9df802c0cc475f0f1d98e7820805051")
        result = subprocess.run(
            [path, "-e", 'console.log("DeckTune-EJS-ok")'],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), "DeckTune-EJS-ok")


if __name__ == "__main__":
    unittest.main()

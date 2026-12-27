"""The runner and website share a versioned, publicly readable icon."""
import hashlib
import struct
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ops")]
import app


class RunnerIcon(unittest.TestCase):
    def test_runner_images(self):
        vector = (ROOT / "web/cogniva.svg").read_bytes()
        key = hashlib.sha256(vector).hexdigest()[:12]
        preload = (ROOT / "ops/site.mjs").read_text("utf8")
        self.assertIn("/cogniva.svg?v=" + key, preload)
        png = "/cogniva-" + key + ".png"
        self.assertIn(png, preload)

        def start(status, headers):
            self.assertEqual(status, "200 OK")
            self.assertEqual(dict(headers)["Content-Type"].split(";")[0], "image/png")

        env = {"PATH_INFO": png, "HTTP_HOST": "localhost", "REQUEST_METHOD": "GET"}
        with patch.object(app, "ORIGIN", ""):
            image = b"".join(app.app(env, start))
        self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack_from(">II", image, 16), (256, 256))

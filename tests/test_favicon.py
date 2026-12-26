"""The public web app owns both favicon URLs, even before sign-in."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops"))
import app
import increment


class FaviconTest(unittest.TestCase):
    def get(self, path, mime):
        def start(status, headers):
            self.assertEqual(status, "200 OK")
            self.assertEqual(dict(headers)["Content-Type"].split(";")[0], mime)

        env = {"PATH_INFO": path, "HTTP_HOST": "localhost", "REQUEST_METHOD": "GET"}
        with patch.object(app, "ORIGIN", ""):
            return b"".join(app.app(env, start))

    def test_workspace_icons(self):
        html = self.get("/", "text/html")
        for name in ("cogniva.svg", "favicon.ico"):
            self.assertIn(f'rel="icon" href="/{name}"'.encode(), html)
            self.assertEqual(increment.targets("web/" + name), set())
            self.assertNotIn("/" + name, (ROOT / "Caddyfile").read_text())
        svg = self.get("/cogniva.svg", "image/svg+xml")
        self.assertTrue(svg.startswith(b"<svg "))
        ico = self.get("/favicon.ico", "image/x-icon")
        self.assertEqual(struct.unpack_from("<HHH", ico), (0, 1, 3))
        for i, size in enumerate((16, 32, 48)):
            w, h, length, offset = struct.unpack_from("<BB6xII", ico, 6 + i * 16)
            self.assertEqual((w, h), (size, size))
            self.assertLessEqual(offset + length, len(ico))
            self.assertEqual(ico[offset:offset+4], b"\x89PNG")

    def test_sign_in_landscape(self):
        photo = self.get("/mountains.webp", "image/webp")
        self.assertEqual(photo[:4], b"RIFF")
        self.assertEqual(photo[8:12], b"WEBP")
        self.assertTrue(self.get("/ridges.svg", "image/svg+xml").startswith(b"<svg "))
        css = self.get("/app.css", "text/css")
        for name in ("mountains.webp", "ridges.svg"):
            self.assertIn(("/" + name).encode(), css)
            self.assertEqual(increment.targets("web/" + name), set())
        self.assertIn(b"prefers-reduced-motion", css)

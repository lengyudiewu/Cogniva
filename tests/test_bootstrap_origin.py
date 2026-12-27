"""An incomplete installation may switch to a domain without changing credentials."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


class BootstrapOrigin(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / ".local" / "instance.json"
        self.state.parent.mkdir()
        self.saved = dict(project="cogniva", port="18231", origin="https://192.0.2.1")
        self.enterContext(patch.multiple(install, create=True, ROOT=self.root,
            project="cogniva", port="18231", origin="https://desk.example",
            instance=self.state, saved=self.saved))

    def test_first_install(self):
        install.remember_instance()
        self.assertEqual(json.loads(self.state.read_text()), dict(self.saved, origin=install.origin))

    def test_resume_and_repeat(self):
        self.state.write_text(json.dumps(self.saved))
        (self.root / ".https-pending").write_text("desk.example import\n")
        install.remember_instance()
        install.remember_instance()
        self.assertEqual(json.loads(self.state.read_text()), dict(self.saved, origin=install.origin))

    def test_existing_live_site(self):
        self.state.write_text(json.dumps(self.saved))
        install.remember_instance()
        self.assertEqual(json.loads(self.state.read_text()), self.saved)

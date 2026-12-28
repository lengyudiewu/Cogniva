"""First-run address and time zone share a single successful submission."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ops")]
import app
import public_site as site


class FirstWorkspace(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(app, STATE=root, ZONES=["UTC"], ZoneInfo=lambda z: z))
        self.enterContext(patch.object(app, "read_session", return_value="fixture"))
        self.enterContext(patch.object(app, "current", return_value=dict(started=True, step="choose", zone=None)))
        self.enterContext(patch.object(site, "origin", return_value="http://127.0.0.1"))
        self.publish = self.enterContext(patch.object(site, "apply", return_value={"origin": "https://desk.example"}))
        app.initialize("workspace-local-fixture-only")
        with app.connect() as db:
            db.execute("INSERT INTO sessions(key,expires,idle_until) VALUES('fixture',1,1)")

    def submit(self, zone="UTC"):
        data = json.dumps(dict(zone=zone, domain="desk.example", mode="auto")).encode()
        return app.api({"REQUEST_METHOD":"POST", "CONTENT_TYPE":"application/json",
                        "HTTP_X_COGNIVA":"1", "CONTENT_LENGTH":str(len(data)),
                        "wsgi.input":io.BytesIO(data)}, "/api/site")

    def stored(self):
        with app.connect() as db:
            return tuple(db.execute("SELECT zone,(SELECT COUNT(*) FROM sessions) FROM owner").fetchone())

    def test_invalid_zone_never_publishes(self):
        with self.assertRaises(app.Failure):
            self.submit("invalid")
        self.publish.assert_not_called()

    def test_failed_change_stays_on_workspace_then_retry_saves_and_relogs(self):
        self.publish.side_effect = site.Problem("api.domain_tls")
        with self.assertRaises(app.Failure):
            self.submit()
        self.assertEqual(self.stored(), (None, 1))
        self.publish.side_effect = None
        result, headers = self.submit()
        self.assertEqual(self.stored(), ("UTC", 0))
        self.assertIn("Set-Cookie", dict(headers))
        self.assertNotIn("zone", self.publish.call_args.args[1])

    def test_settings_cannot_use_first_run_shortcut(self):
        app.current.return_value.update(step="home")
        with self.assertRaises(app.Failure):
            self.submit()
        self.publish.assert_not_called()

    def test_member_unconfirmed_is_distinct_from_rejection(self):
        app.current.return_value.update(step="home")
        for code, status in (("api.member_unconfirmed",503),("api.invalid",400)):
            with patch.object(app.cloud,"handle",side_effect=app.cloud.Problem(code)):
                with self.assertRaises(app.Failure) as error:
                    app.api({"REQUEST_METHOD":"POST", "CONTENT_TYPE":"application/json",
                             "HTTP_X_COGNIVA":"1", "CONTENT_LENGTH":"2",
                             "wsgi.input":io.BytesIO(b"{}")}, "/api/members/send")
                self.assertEqual(error.exception.args[:2], (status,code))

import copy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from dashboard import bridge
from character_baseline import fixtures as f


class CharacterPanel(TestCase):
    def setUp(self):
        self.base = json.loads((Path(f.__file__).parent / "frozen/normal.json").read_text())
        self.card = bridge.profile_config(Path(bridge.__file__).parents[1] / "config/character.json")

    def project(self):
        old = copy.deepcopy(self.base)
        result = bridge.character(self.base, f.c, "path:test", "/private/example", f.T,
                                  {"status": "unavailable"})
        self.assertEqual(old, self.base)
        self.assertNotIn("/private/", json.dumps(result))
        self.assertFalse(result["personal"])
        return result

    def test_identity_never_returns_raw_soul(self):
        with TemporaryDirectory() as tmp, patch.object(bridge, "profile_config", return_value=self.card):
            h = Path(tmp)
            self.assertEqual(bridge.identity(h)["status"], "unavailable")
            (h / "SOUL.md").write_bytes(b"synthetic-private")
            self.assertEqual(bridge.identity(h), {"status": "changed", "avatar_asset": "monogram"})
            self.card["reviewed_soul_sha256"] = hashlib.sha256(b"synthetic-private").hexdigest()
            verified = bridge.identity(h)
            self.assertEqual(verified["status"], "verified")
            self.assertNotIn("synthetic-private", str(verified))
            self.assertNotIn(self.card["reviewed_soul_sha256"], str(verified))

    def test_schema_and_asset_allowlist(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid.json"
            for change in (dict(schema_version=2), dict(schema_version=True),
                           dict(avatar_asset="../other"), dict(summary=""), dict(prompt="untrusted")):
                path.write_text(json.dumps(dict(self.card, **change)))
                with self.assertRaises(ValueError):
                    bridge.profile_config(path)

    def test_goal_book_withdrawal(self):
        self.base["goals"] = [dict(id=2, state="跟进中", seed=1, opened="2026-12-14", reason="工况")]
        self.assertEqual(self.project()["highlights"][0]["kind"], "goal")
        self.base["goals"][0]["seed"] = 7
        self.assertEqual(self.project()["highlights"][0]["kind"], "book")
        self.base["books"].clear()
        self.assertEqual(self.project()["highlights"], [])

    def test_trial_and_signal_expiry(self):
        self.base["trials"] = [dict(task="教学", method="举例", last=9, start=f.T-1, until=f.T+1)]
        self.assertEqual(self.project()["highlights"][-1]["id"], 9)
        self.base["trials"][0]["until"] = f.T
        self.base["signals"] = [dict(id=3, at=f.T-86400)]
        view = self.project()
        self.assertEqual(len(view["highlights"]), 1)
        self.assertIsNone(view["expression"]["latest"])
        self.assertEqual(view["availability"]["expression"], "empty")

    def test_old_plugin_and_pause(self):
        with f.profile() as h:
            def read():
                return bridge.respond(h, f.g, {"scope": "个人", "action": ""})
            with patch.object(bridge, "character", side_effect=KeyError("missing field")):
                data = read()
                self.assertIn("mood", data)
                self.assertNotIn("character", data)
            with f.c.dbopen(h) as db:
                f.c.setflag(db, "pause", "1")
            result = read()["character"]
            self.assertEqual(set(result["availability"].values()), {"paused"})
            self.assertTrue(result["personal"])

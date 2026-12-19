"""Offline contracts for the first character and dashboard baseline."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from character_baseline import fixtures as f
from package_owner import package
from shared.owner import OwnerGate, digest


class CharacterBaseline(TestCase):
    def test_frozen_hooks(self):
        rows = f.replay()
        self.assertEqual(rows, self.frozen("replay"))
        self.assertEqual(len({r["text"] for r in rows}), 30)
        for row in rows:
            if row["mode"] in {"external", "quiet", "listen", "repair"}:
                self.assertFalse(row["tags"], row["text"])

    @staticmethod
    def frozen(name):
        path = Path(f.__file__).parent / "frozen" / (name + ".json")
        return json.loads(path.read_text())

    def test_dashboard_states(self):
        states = json.loads(json.dumps(dict(f.snapshots())))  # compare wire JSON, not tuples
        self.assertEqual(set(states), {"normal", "empty", "paused", "invalid"})
        for name, data in states.items():
            if data is not None:
                data.pop("character", None)  # original wire contract before optional extensions
            self.assertEqual(data, self.frozen(name), name)
        self.assertIsNone(states["invalid"])
        self.assertTrue(states["paused"]["paused"])
        self.assertFalse(states["empty"]["signals"])
        self.assertEqual(states["normal"]["mood"][0], [60, 79, 97, 88])

    def test_feishu_binding(self):
        package()
        config = {"qq_owner_hash": digest("qq")}
        gate = OwnerGate(SimpleNamespace(register_hook=lambda *args: None, get_config=config.get))
        self.assertIsNone(gate.authorize("feishu", "qq", "hello"))
        config["feishu_owner_hash"] = digest("bound")
        for uid in ("qq", "other", "", None):
            self.assertIsNone(gate.authorize("feishu", uid, "hello"))
        self.assertEqual(gate.authorize("feishu", "bound", "hello"), "feishu")
        self.assertIsNone(gate.authorize("onebot", "bound", "hello"))

    def test_feishu_scope_and_clock(self):
        ts = f.T - 11 * 3600  # 01:00 Shanghai, previous interaction day
        with f.profile() as h, patch("time.time", return_value=ts):
            fn = f.hook(f.g, h, cwd="/tmp/synthetic-project", feishu="bound")
            for i, (uid, text) in enumerate([("unknown", "为什么"), ("bound", "为什么"),
                                             ("bound", "【甲】为什么")]):
                fn(session_id="test", turn_id=str(i), platform="feishu", sender_id=uid,
                   user_message=text)
            with f.c.dbopen(h) as db:
                self.assertEqual({r[0] for r in db.execute("SELECT day FROM signals")}, {f.c.day(ts-10800)})
                scopes = [r[0] for r in db.execute("SELECT scope FROM signals ORDER BY id")]
                self.assertEqual(scopes, ["personal", f.c.scope("【甲】", "")[0]])

    def test_decay_and_isolation(self):
        with f.profile() as h, f.c.dbopen(h) as db:
            db.execute("INSERT INTO signals(scope,at,day,turn,tag,delta) VALUES(?,?,?,?,?,?)",
                       ("personal", f.T, f.c.day(f.T), "one", "项目", "[0,0,0,8]"))
            self.assertEqual(f.c.mood(db, "personal", f.T+10800)[3], 84)
            self.assertEqual(f.c.mood(db, "personal", f.T+86400), list(f.c.BASE))
            self.assertEqual(f.c.mood(db, "other", f.T), list(f.c.BASE))

from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest
from unittest.mock import patch

from release import NAMES, PLUGINS, publish, inventory
from restore import reverse, require_reverse_order
from shared.owner import OwnerGate, digest
from types import SimpleNamespace


class Maintenance(unittest.TestCase):
    def test_preserve(self):
        old = {"plugins":{"enabled":["other","mood"]}}
        new = {"plugins":{"enabled":["other","growth"],"disabled":["mood"]}}
        now = {"plugins":{"enabled":["other","growth","extra"],"disabled":["mood","xyz"]},"ui":1}
        self.assertEqual(reverse(old,new,now),dict(plugins=dict(enabled=["other","mood","extra"],disabled=["xyz"]),ui=1))

    def test_conflict(self):
        with self.assertRaises(ValueError):
            reverse({},{"plugins":{"entries":{"growth":{"owner":"a"}}}},
                    {"plugins":{"entries":{"growth":{"owner":"b"}}}})
        with self.assertRaises(ValueError):
            reverse({},{"plugins":{"enabled":["growth"]}},{"plugins":{"enabled":["x"]}})
        with self.assertRaises(ValueError):
            require_reverse_order({"plugins":{"enabled":["peliane-growth"]}},"peliane-contact")

    def test_receipts(self):
        ctx=SimpleNamespace(get_config=lambda *args:digest("a"),register_hook=lambda *args:None,
                            session_source=lambda:"",turn_origin=lambda:"",fork_origin=lambda:"",
                            in_delegated_child=lambda:False)
        g=OwnerGate(ctx)
        self.assertFalse(g.interactive("s","t","parent","hi"))
        self.assertFalse(g.authorize("local","","",allow_empty=False))
        for kind in ("group","dm"):
            with patch("shared.owner.time.monotonic",return_value=20):
                g.admit("onebot",dict(user_id="a",chat_id="private:"+"a",chat_type=kind),"ok","m")
            with patch("shared.owner.time.monotonic",return_value=111):
                self.assertIsNone(g.authorize("onebot","a","ok"))
        g.admit("onebot",dict(user_id="a",chat_id="private:"+"a",chat_type="dm"),"ok","m")
        self.assertTrue(g.authorize("onebot","a","ok"))
        self.assertIsNone(g.authorize("onebot","a","ok"))

    def test_code_swap(self):
        with TemporaryDirectory() as d:
            h=Path(d)
            (h/"plugin-data/peliane-contact").mkdir(parents=True)
            (h/"backups").mkdir()
            (h/"gateway_state.json").write_text('{"active_agents":0}')
            for name in NAMES:
                shutil.copytree(PLUGINS/name,h/"plugins"/name)
            (h/"plugins"/NAMES[0]/"old.py").touch()
            old=inventory(h/"plugins")
            shutil.copytree(h/"plugins",h/"base")
            saved=publish(h,baseline=h/"base",apply=True)
            self.assertEqual(inventory(h/"plugins"),inventory(PLUGINS))
            publish(h,undo=saved,apply=True)
            self.assertEqual(inventory(h/"plugins"),old)

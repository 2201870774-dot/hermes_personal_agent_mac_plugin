"""Unit tests for the SnowLuma OneBot 11 loopback forwarder and proactive tick gate."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class SnowLumaForwarderTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fwd = _load("snowluma_fwd_test", "integrations/onebot/snowluma/onebot_forwarder.py")
        self.tick = _load("peliane_tick_test", "scripts/peliane_tick.py")
        self.main = "222222"
        self.bot = "111111"
        self.other = "999999"
        self.fwd.CREDS = {
            "http_token": "ht", "http_port": 3000, "http_path": "/",
            "ws_token": "wt", "ws_port": 3001, "ws_path": "/",
            "hermes_token": "dt", "allowed_main": self.main,
            "digest": hashlib.sha256(self.bot.encode()).hexdigest(),
        }
        self.fwd.STATE = self.fwd.State()
        self.fwd.STATE.bot_uid = self.bot
        self.fwd.STATE.bot_identity_ok = True
        self.fwd.STATE.online = True
        self.fwd.STATE.good = True
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.fwd.STATUS_PATH = self.tmp / "plugin-data/onebot-platform/relay/status.json"

    def test_tick_gate_requires_all_fields_and_freshness(self):
        now = time.time()
        self.fwd.STATE.upstream_connected = True
        self.fwd.STATE.hermes_connected = True
        self.fwd.STATE.updated = int(now)
        self.fwd.write_status()
        self.assertTrue(self.tick.owner_link_ready(self.tmp, now))
        self.assertFalse(self.tick.owner_link_ready(self.tmp, now + 95))
        for field in ("online", "good", "bot_identity_ok", "upstream_connected", "hermes_connected"):
            setattr(self.fwd.STATE, field, False)
            self.fwd.write_status()
            self.assertFalse(self.tick.owner_link_ready(self.tmp, now), field)
            setattr(self.fwd.STATE, field, True)

    async def test_inbound_filtering_and_scoped_media_authorization(self):
        now = time.time()
        self.fwd.STATE.started_at = now - 10
        for act, params in [
            ("get_image", {"file": "img1.jpg"}),
            ("get_record", {"file": "rec1.amr", "out_format": "wav"}),
            ("get_file", {"file": "fid1"}),
            ("get_private_file_url", {"file_id": "fid1"}),
        ]:
            ok, reason, _ = self.fwd.validate_action(act, params)
            self.assertFalse(ok)
            self.assertEqual(reason, "media_not_authorized")

        # Non-owner or group message must NOT authorize media tokens
        bad_ev = {
            "post_type": "message", "message_type": "private", "sub_type": "friend",
            "self_id": int(self.bot), "user_id": int(self.other),
            "sender": {"user_id": int(self.other)}, "message_id": 10, "time": int(now),
            "message": [{"type": "image", "data": {"file": "other_img.jpg"}}],
        }
        await self.fwd.handle_upstream_text(json.dumps(bad_ev))
        self.assertNotIn("other_img.jpg", self.fwd.STATE.allowed_media)

        # Valid owner friend private message authorizes its media tokens
        good_ev = {
            "post_type": "message", "message_type": "private", "sub_type": "friend",
            "self_id": int(self.bot), "user_id": int(self.main),
            "sender": {"user_id": int(self.main)}, "message_id": -99, "time": int(now),
            "message": [
                {"type": "image", "data": {"file": "img1.jpg"}},
                {"type": "record", "data": {"file": "rec1.amr"}},
                {"type": "file", "data": {"file_id": "fid1", "file_hash": "h1"}},
            ],
        }
        await self.fwd.handle_upstream_text(json.dumps(good_ev))
        self.assertTrue(self.fwd.validate_action("get_image", {"file": "img1.jpg"})[0])
        self.assertTrue(self.fwd.validate_action("get_record", {"file": "rec1.amr", "out_format": "wav"})[0])
        self.assertFalse(self.fwd.validate_action("get_record", {"file": "rec1.amr", "out_format": "sh"})[0])
        ok, _, norm = self.fwd.validate_action("get_private_file_url", {"file_id": "fid1", "file_hash": "h1"})
        self.assertTrue(ok)
        self.assertEqual(norm, {"user_id": int(self.main), "file_id": "fid1", "file_hash": "h1"})
        self.assertFalse(self.fwd.validate_action("get_private_file_url", {"user_id": self.other, "file_id": "fid1"})[0])

    async def test_get_msg_blocks_cross_contact_and_allows_owner_thread(self):
        cases = [
            ({"message_type": "private", "sub_type": "friend", "user_id": int(self.main),
              "sender": {"user_id": int(self.main)}, "message": [{"type": "image", "data": {"file": "q.png"}}]}, 200),
            ({"message_type": "private", "sub_type": "friend", "user_id": int(self.bot),
              "sender": {"user_id": int(self.bot)}, "target_id": int(self.main), "message": []}, 200),
            ({"message_type": "private", "sub_type": "friend", "user_id": int(self.other),
              "sender": {"user_id": int(self.other)}, "message": []}, 403),
            ({"message_type": "private", "sub_type": "friend", "user_id": int(self.bot),
              "sender": {"user_id": int(self.bot)}, "target_id": int(self.other), "message": []}, 403),
            ({"message_type": "group", "group_id": 123, "user_id": int(self.main),
              "sender": {"user_id": int(self.main)}, "message": []}, 403),
        ]
        for data, expected in cases:
            async def fake_http(*_a, **_kw):
                return 200, json.dumps({"status": "ok", "retcode": 0, "data": data}).encode()
            with patch.object(self.fwd, "http_upstream", side_effect=fake_http):
                code, _ = await self.fwd.fetch_verified_owner_msg({"message_id": -1})
                self.assertEqual(code, expected)
        self.assertIn("q.png", self.fwd.STATE.allowed_media)

    def test_write_target_and_local_source_guards(self):
        b64 = "base64://" + base64.b64encode(b"ok").decode()
        self.assertTrue(self.fwd.validate_action("send_private_msg", {"user_id": self.main, "message": "hi"})[0])
        self.assertFalse(self.fwd.validate_action("send_private_msg", {"user_id": self.other, "message": "hi"})[0])
        self.assertFalse(self.fwd.validate_action("send_msg", {"message_type": "group", "group_id": 1, "message": "hi"})[0])
        self.assertTrue(self.fwd.validate_action("set_input_status", {"user_id": self.main, "event_type": 1})[0])
        self.assertFalse(self.fwd.validate_action("set_input_status", {"user_id": self.other, "event_type": 1})[0])
        self.assertTrue(self.fwd.validate_action("upload_private_file", {"user_id": self.main, "file": b64, "name": "a.txt"})[0])
        self.assertFalse(self.fwd.validate_action("upload_private_file", {"user_id": self.main, "file": "file:///etc/passwd", "name": "a.txt"})[0])
        self.assertFalse(self.fwd.validate_action("send_private_msg", {
            "user_id": self.main,
            "message": [{"type": "image", "data": {"file": "/app/data/config/onebot.json"}}],
        })[0])


if __name__ == "__main__":
    unittest.main()

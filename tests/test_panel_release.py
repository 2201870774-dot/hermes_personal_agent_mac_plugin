"""Third-stage checks use disposable homes only."""
import json
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
import yaml
from dashboard import bridge
from character_baseline import fixtures as f


class PanelRelease(TestCase):
    def test_recollection_scope_and_withdrawn_sources(self):
        private = dict(kind="回顾", refs=[1, 2], body="private", details="private")
        data = dict(books=[dict(id=7)], evidence=[dict(id=1), dict(id=2)])
        item = dict(sharing=private.copy(), history=[private.copy()])
        bridge.scoped_contact(item, data, True)
        self.assertEqual(item["sharing"]["refs"], [1, 2])
        bridge.scoped_contact(item, data, False)
        self.assertNotIn("private", json.dumps(item))
        self.assertEqual(item["history"][0]["refs"], [])
        item = dict(sharing=dict(kind="观点", refs=[7, 8]), history=[dict(kind="阅读", refs=[7])])
        bridge.scoped_contact(item, data, True)
        self.assertIsNone(item["sharing"])
        self.assertEqual(item["history"][0]["refs"], [7])

    def test_heartbeat_age_and_binding(self):
        with f.profile() as h:
            config = yaml.safe_load((h/"config.yaml").read_text())
            config["plugins"]["enabled"].append("feishu")
            for entry in config["plugins"]["entries"].values():
                entry["settings"]["feishu_owner_hash"] = f.owner
            (h/"config.yaml").write_text(yaml.safe_dump(config))
            home = h/".hermes"
            home.mkdir()
            (home/"config.yaml").write_bytes((h/"config.yaml").read_bytes())
            relay = home/"plugin-data/onebot-platform/relay"
            relay.mkdir(parents=True)
            base_st = dict(
                updated=f.T, online=True, good=True, bot_identity_ok=True,
                main_bound=True, upstream_connected=True, hermes_connected=True, identity="Jiemin",
            )
            with patch.object(Path, "home", return_value=h):
                for age, check in [(90, "fresh"), (91, "stale"), (-1, "stale")]:
                    (relay/"status.json").write_text(json.dumps(dict(base_st, updated=f.T-age)))
                    self.assertEqual(bridge.channel_status(home, f.T), dict(feishu="configured", qq=check))
                for online, hermes, want in [(False, True, "offline"), (True, False, "disconnected")]:
                    (relay/"status.json").write_text(json.dumps(dict(base_st, online=online, hermes_connected=hermes)))
                    self.assertEqual(bridge.channel_status(home, f.T)["qq"], want)
                (relay/"status.json").write_text("{}")
                self.assertEqual(bridge.channel_status(home, f.T)["qq"], "unknown")

    def test_module_failures_and_identity(self):
        with f.profile() as h:
            def read():
                return bridge.respond(h, f.g, dict(scope="个人", action=""))
            with patch.object(f.g.portrait, "snapshot", side_effect=ValueError), patch.object(
                    f.g.community, "snapshot", side_effect=OSError):
                data = read()
                self.assertIsNone(data["portrait"])
                self.assertIsNone(data["community"])
                self.assertEqual(data["character"]["runtime"]["contact"], "unavailable")
                self.assertTrue(data["mood"])
            desk = f.contact(h)
            with desk.connect(h) as db, db:
                desk.setv(db, owner="mismatch")
            data = read()
            self.assertIsNone(data["contact"])
            self.assertEqual(data["character"]["runtime"]["contact"], "unbound")
            (h/"config.yaml").write_text("plugins: {}")
            with self.assertRaises(PermissionError):
                read()

    def test_memory_snapshot_and_actions(self):
        import importlib.util, sys
        with f.profile() as h:
            spec = importlib.util.spec_from_file_location("pm_br", h/"plugins/peliane-memory/__init__.py")
            pm = importlib.util.module_from_spec(spec); sys.modules["pm_br"] = pm; spec.loader.exec_module(pm)
            mfolder = h/"plugin-data/agent-plugin-peliane-memory-test"
            pm.store.process(mfolder, "s1", "建档：人物=晚风落衣襟（别名：晚风；关系：朋友）", "", f.owner, f.T)
            pm.store.process(mfolder, "s1", "记住：测试约定=周五碰头", "", f.owner, f.T)
            pm.store.record_episode(mfolder, "2026-12-17", "测试话题", "测试摘要",
                                    candidates=[("personal", "候选事项", "待办内容", "待办")], now=f.T)
            data = bridge.respond(h, f.g, dict(scope="个人", action=""))
            self.assertEqual(len(data["memory"]["entities"]), 1)
            self.assertEqual(len(data["memory"]["candidates"]), 1)
            self.assertEqual(len(data["memory"]["notes"]), 1)
            cid = data["memory"]["candidates"][0]["id"]
            data2 = bridge.respond(h, f.g, dict(scope="个人", action=f"记忆·确认候选#{cid}"))
            self.assertIn("已确认候选", data2["notice"])
            self.assertEqual(len(data2["memory"]["candidates"]), 0)
            self.assertEqual(len(data2["memory"]["notes"]), 2)

    def test_calendar_helper_path_and_daemon_bridge(self):
        import io, sys
        from unittest.mock import patch as _patch
        import importlib.util
        with f.profile() as h:
            # 1. Calendar helper prefers ~/.hermes/helpers/PelianeCalendar.app over ~/Applications
            fake_home = h / "userhome"
            (fake_home / "Applications/PelianeCalendar.app").mkdir(parents=True)
            f.contact(h)
            cal_mod = importlib.import_module("peliane_contact.calendars")
            self.assertEqual(
                cal_mod.calendar_app_path(fake_home),
                fake_home / "Applications/PelianeCalendar.app",
            )
            (fake_home / ".hermes/helpers/PelianeCalendar.app").mkdir(parents=True)
            self.assertEqual(
                cal_mod.calendar_app_path(fake_home),
                fake_home / ".hermes/helpers/PelianeCalendar.app",
            )

            # 2. Sectioned response & system health
            bridge._HEALTH_CACHE["ts"] = 0.0
            bridge._HEALTH_CACHE["data"] = None
            data = bridge.respond(h, f.g, dict(scope="个人", action="", section="controls"))
            self.assertIn("system", data)
            self.assertIn("calendar_helper", data["system"])
            self.assertIsNone(data["community"])

            # 3. Persistent NDJSON daemon handles valid + invalid requests without exiting
            inp = io.BytesIO(
                b'{"scope":"\xe4\xb8\xaa\xe4\xba\xba","action":"","section":"controls"}\n'
                b'not-json\n'
                b'{"scope":"\xe4\xb8\xaa\xe4\xba\xba","action":"","section":"controls"}\n'
            )
            out = io.BytesIO()
            fake_stdin = type("S", (), {"buffer": inp})()
            fake_stdout = type("S", (), {"buffer": out})()
            with _patch.object(sys, "stdin", fake_stdin), _patch.object(sys, "stdout", fake_stdout):
                bridge.serve_daemon(h, f.g)
            lines = [json.loads(ln) for ln in out.getvalue().decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 3)
            self.assertIn("system", lines[0])
            self.assertEqual(lines[1], {"error": "bridge_failed"})
            self.assertIn("system", lines[2])

    def test_f4_desktop_chat_clones_qq_rules(self):
        with f.profile() as h:
            # 1. 【换条】 splits into consecutive bubbles and persists for today's 03:00 day window
            res = bridge.handle_chat_request(
                h,
                {"type": "chat_send", "scope": "个人", "text": "晚上好"},
                now=f.T,
                runner=lambda text, sess, sc: "晚上好呀【换条】今天过得怎么样？",
            )
            self.assertEqual(res["type"], "chat_reply")
            self.assertEqual(res["bubbles"], ["晚上好呀", "今天过得怎么样？"])
            self.assertEqual(len(res["messages"]), 3)

            # 2. Hermes English approval status receipt is localized with zero emoji
            res2 = bridge.handle_chat_request(
                h,
                {"type": "chat_send", "scope": "个人", "text": "/approve"},
                now=f.T + 10,
                runner=lambda text, sess, sc: "✅ Command approved. The agent is resuming...",
            )
            self.assertEqual(res2["bubbles"], ["收到，我继续处理了。"])

            # 3. Hermes diagnostic notice is withheld cleanly
            res3 = bridge.handle_chat_request(
                h,
                {"type": "chat_send", "scope": "个人", "text": "状态"},
                now=f.T + 20,
                runner=lambda text, sess, sc: "⏳ Working — iteration 1",
            )
            self.assertEqual(res3["bubbles"], [])

            # 4. Reloading chat_history restores today's messages
            hist = bridge.handle_chat_request(h, {"type": "chat_history"}, now=f.T + 30)
            self.assertEqual(hist["type"], "chat_history")
            self.assertEqual(hist["messages"][1]["text"], "晚上好呀")
            self.assertEqual(hist["messages"][2]["text"], "今天过得怎么样？")

    def test_calendar_snapshot_aggregates_four_categories(self):
        with f.profile() as h:
            cron_dir = h / "cron"
            cron_dir.mkdir(parents=True, exist_ok=True)
            (cron_dir / "jobs.json").write_text(json.dumps({
                "jobs": [
                    {"id": "j1", "name": "喝水提醒", "enabled": True, "next_run_at": "2026-12-19T09:30:00+08:00", "schedule": {"display": "每天 09:30"}},
                    {"id": "j2", "name": "Péliane · 主动联系本机巡检", "enabled": True, "next_run_at": "2026-12-19T09:40:00+08:00"},
                ]
            }, ensure_ascii=False))
            fake_data = {"journal": [{"day": "2026-12-18", "kind": "互动", "body": "讨论了新界面"}], "signals": [{"day": "2026-12-18", "tag": "专注"}]}
            fake_mem = {"notes": [{"id": 1, "kind": "待办", "title": "核对日历视图", "body": "检查月视图", "date": "2026-12-18"}], "episodes": [{"day": "2026-12-17", "topics": "前端重构", "summary": "完成 2.0"}]}
            fake_contact = {"focus": [{"label": "期末复习", "due": "2026-12-20"}]}
            with patch.object(bridge, "_read_apple_calendar_cached", return_value=("ok", [{"uid": "u1", "title": "ECE2001 Final", "start": 1797744600, "end": 1797751800}])):
                snap = bridge.calendar_snapshot(h, fake_data, fake_mem, fake_contact, f.T, read_apple=True)
            kinds = {e["kind"] for e in snap["entries"]}
            self.assertEqual(kinds, {"event", "todo", "interaction", "reminder"})
            titles = [e["title"] for e in snap["entries"]]
            self.assertIn("ECE2001 Final", titles)
            self.assertIn("核对日历视图", titles)
            self.assertIn("喝水提醒", titles)
            self.assertIn("期末复习", titles)
            self.assertNotIn("Péliane · 主动联系本机巡检", titles)

    def test_user_profile_dossier_save_and_agent_writable(self):
        import importlib.util, sys
        with f.profile() as h:
            # 1. Load defaults and save updates via profile_card
            default_card = f.g.profile_card.load(h, now=f.T)
            self.assertEqual(len(default_card["metrics"]), 8)
            saved = f.g.profile_card.save(
                h,
                {
                    "nickname": "劼忞",
                    "tagline": "喜欢折腾本地智能体",
                    "appearance": "短发、黑衬衫",
                    "interests": "AI、音乐、历史",
                    "metrics": {"closeness": 95, "trust": 100, "fatigue": 35},
                },
                updated_by="user",
                now=f.T,
            )
            self.assertEqual(saved["nickname"], "劼忞")
            self.assertEqual(saved["interests"], ["AI", "音乐", "历史"])
            by_key = {m["key"]: m["value"] for m in saved["metrics"]}
            self.assertEqual(by_key["closeness"], 95)
            self.assertEqual(by_key["trust"], 100)
            self.assertEqual(by_key["fatigue"], 35)

            # 2. Verify peliane-memory guard allows agent autonomous write to user_profile.json (no approval block)
            spec = importlib.util.spec_from_file_location("pm_up_guard", Path(__file__).resolve().parents[1] / "plugins/peliane-memory/__init__.py")
            pm = importlib.util.module_from_spec(spec); sys.modules["pm_up_guard"] = pm; spec.loader.exec_module(pm)
            self.assertIsNone(pm.guard("write_file", {"path": "~/.hermes/plugin-data/peliane-growth/user_profile.json"}))
            self.assertIsNone(pm.guard("write_file", {"path": "~/.hermes/plugin-data/peliane-growth/agent_profile.json"}))

    def test_agent_profile_12_dim_decay_reset_and_soul_ack(self):
        with f.profile() as h:
            (h / "SOUL.md").write_text("initial soul", encoding="utf-8")
            ap0 = f.g.agent_profile.load(h, now=f.T)
            pos = [m for m in ap0["metrics"] if m["group"] == "pos"]
            neg = [m for m in ap0["metrics"] if m["group"] == "neg"]
            self.assertEqual(len(pos), 6)
            self.assertEqual(len(neg), 6)
            self.assertEqual(sum(1 for m in pos if m["core"]), 4)
            neg_keys = {m["key"] for m in neg}
            self.assertEqual(neg_keys, {"sleepy", "stubborn", "down", "anxious", "irked", "indulgent"})

            # Save high tension values & current_thought
            saved = f.g.agent_profile.save(
                h,
                {
                    "current_thought": "有点想摸鱼听会儿音乐",
                    "metrics": {"irked": 60, "indulgent": 80},
                },
                updated_by="agent",
                now=f.T,
            )
            by_key = {m["key"]: m["value"] for m in saved["metrics"]}
            self.assertEqual(by_key["irked"], 60)
            self.assertEqual(by_key["indulgent"], 80)

            # After 4 hours (1 half-life), negative dimensions decay halfway back to baseline
            later = f.g.agent_profile.load(h, now=f.T + 4 * 3600)
            later_key = {m["key"]: m["value"] for m in later["metrics"]}
            self.assertAlmostEqual(later_key["irked"], 8 + (60 - 8) * 0.5, places=1)
            self.assertAlmostEqual(later_key["indulgent"], 22 + (80 - 22) * 0.5, places=1)

            # Modify SOUL.md -> soul_status becomes changed; ack_soul restores verified
            (h / "SOUL.md").write_text("updated soul v2", encoding="utf-8")
            changed = f.g.agent_profile.load(h, now=f.T + 10)
            self.assertEqual(changed["soul_status"], "changed")
            acked = f.g.agent_profile.ack_soul(h, now=f.T + 20)
            self.assertEqual(acked["soul_status"], "verified")

            # Reset restores baseline
            reset = f.g.agent_profile.reset_metrics(h, now=f.T + 30)
            reset_key = {m["key"]: m["value"] for m in reset["metrics"]}
            self.assertEqual(reset_key["irked"], 8)
            self.assertEqual(reset_key["indulgent"], 22)

    def test_f5_avatar_vrm_discovery_priority_and_safety(self):
        with f.profile() as h:
            av_dir = h / "assets/avatar"
            av_dir.mkdir(parents=True, exist_ok=True)
            (av_dir / "sample_vrm1.vrm").write_bytes(b"glTF-sample")
            snap1 = bridge.avatar_assets_snapshot(h)
            self.assertEqual(snap1["active"], "sample_vrm1.vrm")

            # Dropping peliane.vrm takes priority automatically (hot-replace contract)
            (av_dir / "peliane.vrm").write_bytes(b"glTF-custom")
            snap2 = bridge.avatar_assets_snapshot(h)
            self.assertEqual(snap2["active"], "peliane.vrm")

            loaded = bridge.load_avatar_vrm(h, "peliane.vrm")
            self.assertEqual(loaded["name"], "peliane.vrm")
            self.assertTrue(loaded["data_b64"])

            # Path traversal must be rejected
            bad = bridge.load_avatar_vrm(h, "../config.yaml")
            self.assertEqual(bad["error"], "invalid_name")
            self.assertEqual(bad["data_b64"], "")

    def test_f53_pet_whisper_respects_quiet_and_dismiss(self):
        with f.profile() as h:
            contact_quiet = {"quiet": True, "muted": False, "sharing": {"kind": "阅读", "body": "夜间不该弹出"}}
            self.assertIsNone(bridge.pet_whisper_snapshot(h, contact_quiet, None, f.T))

            contact_active = {"quiet": False, "muted": False, "sharing": {"kind": "阅读", "body": "刚看到一篇很有意思的小行星文章"}}
            w1 = bridge.pet_whisper_snapshot(h, contact_active, None, f.T)
            self.assertIsNotNone(w1)
            self.assertIn("小行星", w1["text"])

            # Dismissing persists so the same whisper won't reappear
            res = bridge.dismiss_pet_whisper(h, w1["id"])
            self.assertTrue(res["ok"])
            self.assertIsNone(bridge.pet_whisper_snapshot(h, contact_active, None, f.T + 10))

    def test_f54_backchannel_cache_and_tts_speed_modulation(self):
        with f.profile() as h:
            fake_wav = b"RIFF" + b"\x00" * 1200
            calls = []
            def fake_synth(text, speed_factor=1.0, timeout=25):
                calls.append((text, speed_factor))
                return fake_wav

            with patch.object(bridge, "synthesize_perlica_wav", side_effect=fake_synth):
                # 1. First backchannel synthesizes and caches WAV
                r1 = bridge.handle_pet_backchannel(h, {"text": "今天怎么这么累？", "turn_seq": "1"})
                self.assertEqual(r1["type"], "pet_backchannel")
                self.assertEqual(r1["label"], "tired")
                self.assertTrue(r1["audio_b64"])
                self.assertEqual(len(calls), 1)

                # 2. Second identical backchannel hits local WAV cache (0 extra TTS calls)
                r2 = bridge.handle_pet_backchannel(h, {"text": "今天怎么这么累？", "turn_seq": "2"})
                self.assertEqual(r2["audio_b64"], r1["audio_b64"])
                self.assertEqual(len(calls), 1)

                # 3. TTS speak modulates speed based on 12-dim agent_profile
                f.g.agent_profile.save(h, {"metrics": {"sleepy": 80, "active": 40}}, updated_by="agent", now=f.T)
                t_res = bridge.handle_tts_speak(h, f.g, {"text": "晚安，早点休息。", "seq": "9"})
                self.assertEqual(t_res["type"], "tts_audio")
                self.assertTrue(t_res["audio_b64"])
                self.assertLess(calls[-1][1], 1.0)

    def test_f55_vrma_discovery_and_safety(self):
        with f.profile() as h:
            anim_dir = h / "assets/avatar/animations"
            anim_dir.mkdir(parents=True, exist_ok=True)
            (anim_dir / "idle_breathe.vrma").write_bytes(b"glTF-vrma-test")
            snap = bridge.avatar_assets_snapshot(h)
            self.assertEqual([a["name"] for a in snap["animations"]], ["idle_breathe.vrma"])

            loaded = bridge.load_avatar_vrma(h, "idle_breathe.vrma")
            self.assertEqual(loaded["name"], "idle_breathe.vrma")
            self.assertTrue(loaded["data_b64"])

            # Path traversal and wrong extension must be rejected
            bad_trav = bridge.load_avatar_vrma(h, "../sample_vrm1.vrm")
            self.assertEqual(bad_trav["error"], "invalid_name")
            self.assertEqual(bad_trav["data_b64"], "")
            bad_ext = bridge.load_avatar_vrma(h, "evil.txt")
            self.assertEqual(bad_ext["error"], "not_found")

    def test_question_cooldown_and_curiosity_rebinding(self):
        self.assertFalse(f.g._tone.has_question("看看这个链接 https://example.com/?q=1 挺有意思的"))
        self.assertTrue(f.g._tone.has_question("今天忙完之后感觉怎么样？"))
        self.assertEqual(f.g._tone.question_cooldown_hint(0), "")
        self.assertIn("上一轮已经发过问了", f.g._tone.question_cooldown_hint(1))
        self.assertIn("连续发问两轮", f.g._tone.question_cooldown_hint(2))

        # Verify curiosity/sharing notes rebind expression away from interrogation
        by_key = {m["key"]: m["note"] for m in f.g.agent_profile.DEFAULT_METRICS}
        self.assertIn("而非多提问", by_key["curiosity"])
        self.assertIn("不靠追问", by_key["sharing"])

        # End-to-end hook test: post_llm_call tracks streaks, pre_llm_call injects cooldown
        with f.profile() as h:
            hooks = {}
            class _State:
                data_dir = h / "plugin-data/peliane-growth"
            class _Ctx:
                state = _State()
                def register_hook(self, name, fn):
                    hooks[name] = fn
                def get_config(self, k, default=""):
                    return f.owner if k == "qq_owner_hash" else default
                def session_cwd(self):
                    return ""
                def turn_origin(self):
                    return ""
                def fork_origin(self):
                    return ""
                def in_delegated_child(self):
                    return False
                def session_source(self):
                    return "cli"

            f.g.register(_Ctx())
            pre, post = hooks["pre_llm_call"], hooks["post_llm_call"]

            # Turn 1: fresh session -> no cooldown hint
            r1 = pre(session_id="s1", turn_id="t1", platform="cli", user_message="刚吃完晚饭")
            self.assertNotIn("节奏提示", (r1 or {}).get("context", ""))

            # Assistant asks a question -> streak = 1
            post(session_id="s1", turn_id="t1", assistant_response="吃了什么好吃的呀？")
            r2 = pre(session_id="s1", turn_id="t2", platform="cli", user_message="随便吃了碗面")
            self.assertIn("上一轮已经发过问了", (r2 or {}).get("context", ""))

            # Task mode bypasses cooldown
            r_task = pre(session_id="s1", turn_id="t2b", platform="cli", user_message="紧急，帮我直接给结论")
            self.assertNotIn("节奏提示", (r_task or {}).get("context", ""))

            # Assistant replies declaratively -> streak resets to 0
            post(session_id="s1", turn_id="t2", assistant_response="忙完吃碗热汤面最省心了")
            r3 = pre(session_id="s1", turn_id="t3", platform="cli", user_message="确实挺舒服")
            self.assertNotIn("节奏提示", (r3 or {}).get("context", ""))

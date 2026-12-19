import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
import yaml

from dashboard.bridge import respond, scope
from layout import PLUGINS
from peliane_learn import load

plugin = load(PLUGINS / "peliane-growth")
c, e, p = plugin.core, plugin.experience, plugin.panel
D = 86400
T = 1797307200


class Panel(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        owner = c.digest("test-owner")
        entries = {k: {"settings": {"qq_owner_hash": owner}} for k in (
            "peliane-growth", "partner-style", "peliane-memory", "peliane-contact")}
        self.config = self.home / "config.yaml"
        self.config.write_text(yaml.safe_dump({"plugins": {"entries": entries, "enabled": list(entries)}}))
        with c.dbopen(self.home) as db:
            c.setflag(db, "owner", owner)

    def query(self, cmd="", name="个人"):
        return respond(self.home, plugin, dict(scope=name, action=cmd))

    def test_owner_and_inputs(self):
        self.assertEqual(scope(c, "研习"), c.scope("【研习】", "")[0])
        self.assertEqual(scope(c, "/tmp"), c.scope("", "/tmp")[0])
        for name in ("【个人】", "x\ny"):
            with self.assertRaises(ValueError):
                self.query(name=name)
        with self.assertRaises(ValueError):
            self.query("清空成长记录")
        self.config.write_text("plugins: {}")
        with self.assertRaises(PermissionError):
            self.query("暂停成长")
        with c.dbopen(self.home) as db:
            self.assertFalse(c.flag(db, "pause"))

    def test_pause_and_local(self):
        self.query("暂停每日反思")
        self.query("暂停情绪记录")
        with c.dbopen(self.home) as db:
            c.observe(self.home, db, "personal", "为什么", "t", T)
            e.begin(db, "personal", "s", "t", "为什么", T)
            c.reflect(self.home, db, T + D, Mock(side_effect=AssertionError))
            for table in ("flow", "signals", "runs"):
                self.assertFalse(db.execute("SELECT * FROM " + table).fetchall())
        self.assertTrue(self.query("暂停成长")["paused"])
        self.assertFalse(self.query("恢复成长")["modules"]["每日反思"])
        x = self.query("仅本地成长")
        self.assertTrue(x["readLocal"] and x["reflectLocal"])
        self.assertTrue(x["modules"]["自主阅读"])
        self.assertFalse(self.query("恢复深度阅读")["readLocal"])
        self.assertTrue(self.query()["reflectLocal"])

    def test_trial_removal_across_sessions(self):
        with c.dbopen(self.home) as db:
            for n in (1, 2):
                t = T - n*D
                sid = "session" + str(n)
                e.begin(db, "personal", sid, "a", "为什么会这样", t)
                e.finish(db, sid, "a", "比如蓝色星星。", t+1)
                e.begin(db, "personal", sid, "b", "我明白了", t+10)
                db.execute("INSERT INTO signals(scope,at,day,turn,tag,delta) VALUES(?,?,?,?,?,?)",
                           ("personal", t, c.day(t), c.digest(sid+"|a"), "求知", "[3,1,2,5]"))
            e.promote(db, T)
            snap = p.snapshot(db, "personal", T)
            self.assertEqual(len(snap["trials"]), 1)
            self.assertNotIn(c.digest("session1|a"), json.dumps(snap))
            self.assertFalse(p.snapshot(db, "other", T)["evidence"])
            self.assertIn("没有", p.apply(self.home, db, "other", "撤回互动#1", T))
            self.assertTrue(e.begin(db, "personal", "before", "start", "为什么会这样", T+2))
            p.apply(self.home, db, "personal", "撤回互动#1", T+4)
        with c.dbopen(self.home) as db:
            self.assertFalse(e.begin(db, "personal", "new", "next", "为什么会这样", T+5))
            snap = p.snapshot(db, "personal", T+5)
            self.assertFalse(snap["trials"])
            self.assertEqual([x["id"] for x in snap["evidence"]], [2])

    def test_reading_removal(self):
        with c.dbopen(self.home) as db:
            for i in (1, 2):
                db.execute("INSERT INTO reading(id,day,url,title) VALUES(?,?,?,?)",
                           (i, c.day(T), "https://example.org/"+str(i), "<script>"))
                db.execute("INSERT INTO goals(seed,state) VALUES(?,?)", (i, "已停止"))
                db.execute("INSERT INTO material VALUES(?,?)", (i, i))
                db.execute("INSERT INTO positions VALUES(?,?,?)", (i, c.day(T), '{"view":"待核对"}'))
        x = self.query("撤回目标#1")
        self.assertEqual(len(x["books"]), 2)
        self.assertEqual([g["id"] for g in x["goals"]], [2])
        self.assertFalse(self.query("移除阅读#2")["goals"])
        with c.dbopen(self.home) as db:
            self.assertFalse(db.execute("SELECT * FROM positions").fetchall())
            self.assertEqual(db.execute("SELECT article FROM retired_seeds").fetchone()[0], 1)

    def test_version_chain(self):
        with c.dbopen(self.home) as db:
            for n in range(3):
                db.execute("INSERT INTO positions VALUES(1,?,?)", (c.day(T + n*D), "{}"))
            p.apply(self.home, db, "personal", "撤回观点#1 " + c.day(T + D), T+3*D)
            self.assertEqual([r[0] for r in db.execute("SELECT date FROM positions")], [c.day(T)])

    def test_paused_retention(self):
        with c.dbopen(self.home) as db:
            db.execute("INSERT INTO reading(day,url) VALUES(?,?)", (c.day(T), "https://example.org"))
            db.execute("INSERT INTO signals(scope,at) VALUES('personal',?)", (T,))
            p.apply(self.home, db, "personal", "暂停成长", T)
            c.reflect(self.home, db, T+91*D)
            for table in ("reading", "signals", "runs"):
                self.assertFalse(db.execute("SELECT * FROM " + table).fetchall())

    def test_meter(self):
        with c.dbopen(self.home) as db:
            db.execute("INSERT INTO study_usage VALUES(?,'local',516,326)", (c.day(T),))
            db.execute("INSERT INTO growth_calls VALUES('audit',?,'local',0,0)", (c.day(T),))
            db.execute("INSERT INTO growth_calls VALUES('expert',?,'ok',999,999)", (c.day(T),))
            db.execute("INSERT INTO reflection_usage VALUES(?,'ok',2000,2000)", (c.day(T-7*D),))
            info = p.usage(db, T)
            self.assertEqual([x["count"] for x in info["items"]], [0, 0, 1, 0, 0, 1, 0])
            self.assertEqual(info["cost"], "¥0.001314 – ¥0.003640")

    def test_portrait_edit(self):
        def groups(cmd="",sc="个人"):
            return self.query(cmd,sc)["portrait"]["groups"]
        self.assertEqual(groups("设置画像：学习·历史=熟练")[0]["items"][0]["status"],"本人确认")
        self.assertFalse(groups(sc="项目"))
        self.assertEqual(groups("更正画像：学习·历史=入门")[0]["items"][0]["value"],"入门")
        self.assertTrue(groups("删除画像#1"))
        self.assertFalse(groups("删除画像#2"))

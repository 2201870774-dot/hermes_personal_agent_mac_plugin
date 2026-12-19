"""Unit tests for M1: entities (person/project/org/place), aliases, disambiguation, bi-temporal, and precision cuts."""
import importlib.util
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import phase3

spec = importlib.util.spec_from_file_location("peliane_m1", ROOT / "plugins/peliane-memory/__init__.py")
plugin = importlib.util.module_from_spec(spec)
sys.modules["peliane_m1"] = plugin
spec.loader.exec_module(plugin)
s = plugin.store
DAY = s.DAY
BASE = 1700000000


class MemoryEntitiesM1(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.folder = self.home / "plugin-data" / phase3.NAME

    def ask(self, text, n=0, session="demo", cwd="", cross_scope=True):
        return s.process(self.folder, session, text, cwd, s.digest("alice"), BASE + n * DAY, cross_scope=cross_scope)

    def test_entity_kinds_and_alias_recall(self):
        self.assertIn("晚风落衣襟", self.ask("建档：人物=晚风落衣襟（别名：晚风、小晚；关系：朋友）")[0])
        self.assertIn("南山咖啡馆", self.ask("建档：地点=南山咖啡馆（别名：南山店；关系：常去）")[0])
        self.assertIn("开源社", self.ask("建档：组织=开源社（别名：KYS；关系：社区）")[0])
        self.assertIn("海岛书展", self.ask("建档：项目=海岛书展（别名：书展）")[0])

        self.ask("【晚风落衣襟】人物事实：饮食忌口=不吃香菜")
        self.ask("【南山咖啡馆】记住：座位电源=靠窗有插座")
        self.ask("【开源社】记住：月会时间=每月第一个周六")

        # Mentioning alias in personal/QQ chat automatically recalls the linked entity facts
        _, ev_person, _ = self.ask("今晚请晚风吃饭，需要注意什么？", 1, "s2")
        self.assertIn("不吃香菜", ev_person)

        _, ev_place, _ = self.ask("下午去南山店办公", 1, "s2")
        self.assertIn("插座", ev_place)

        _, ev_org, _ = self.ask("KYS 下次月会是什么时候？", 1, "s2")
        self.assertIn("周六", ev_org)

        # Person fact does not decay after 365 days
        _, ev_old, _ = self.ask("小晚忌口什么？", 365, "s3")
        self.assertIn("不吃香菜", ev_old)

        self.assertEqual(len(self.ask("人物列表")[0].splitlines()), 1)
        self.assertEqual(len(self.ask("实体列表")[0].splitlines()), 4)

    def test_homonym_disambiguation_and_1hop_relation(self):
        self.ask("建档：人物=李明（限定：高中同学；关系：同学）")
        self.ask("建档：人物=李明（限定：设计组；关系：同事）")
        self.ask("建档：项目=星图（别名：星图项目）")
        self.assertIn("已建立关联", self.ask("关联：李明·设计组->星图=负责视觉")[0])

        self.ask("【李明·高中同学】人物事实：现居城市=杭州")
        self.ask("【李明·设计组】人物事实：擅长工具=Figma")

        # Ambiguous alias command refuses blind merge
        self.assertIn("多个同名", self.ask("加别名：李明=老李")[0])
        self.assertIn("杭州", self.ask("【李明·高中同学】现居城市")[1])
        self.assertNotIn("Figma", self.ask("【李明·高中同学】现居城市")[1])

        # Contextual disambiguation via project relation & 1-hop activation
        _, ev_ctx, _ = self.ask("【星图】李明负责什么工具？", 1, "s2")
        self.assertIn("Figma", ev_ctx)
        self.assertNotIn("杭州", ev_ctx)

    def test_forget_entity_prevents_backup_resurrection(self):
        self.ask("建档：人物=测试联系人（别名：小测）")
        self.ask("【测试联系人】人物事实：习惯=早起跑步")
        snap = self.home / "notes_backup.db"
        shutil.copy(self.folder / "notes.db", snap)

        res = self.ask("忘掉人物：测试联系人", 1)[0]
        self.assertIn("已忘掉实体", res)

        # Restore old notes.db backup — guard.entity_revoked must purge it immediately
        shutil.copy(snap, self.folder / "notes.db")
        _, ev, _ = self.ask("小测有什么习惯？", 2, "s3")
        self.assertNotIn("早起跑步", ev)
        self.assertIn("还没有建立实体档案", self.ask("人物列表", 2, "s3")[0])

    def test_bitemporal_supersede_and_precision_topic_cut(self):
        with sqlite3.connect(self.home / "state.db") as raw:
            raw.executescript("""
            CREATE TABLE sessions(id,source,created_source,user_id,chat_id,chat_type,cwd,project_id,parent_session_id,hidden,archived);
            CREATE TABLE messages(session_id,role,content,active,_compressed_summary,display_kind,timestamp);
            """)
            raw.execute("INSERT INTO sessions VALUES(1,'onebot','onebot','alice','private:alice','dm',NULL,NULL,NULL,0,0)")
            raw.execute("INSERT INTO messages VALUES(1,'user','周末想去南山公园爬山',1,0,NULL,?)", (BASE - 10,))
            raw.execute("INSERT INTO messages VALUES(1,'user','书展海报主色定为墨绿',1,0,NULL,?)", (BASE - 5,))

        # Bi-temporal supersede keeps history for temporal lookback, but daily query gets only latest
        self.ask("记住：组会时间=每周二下午")
        self.ask("更正：组会时间=每周四上午", 1)
        _, latest, _ = self.ask("组会时间是哪天？", 2, "s2")
        self.assertIn("每周四上午", latest)
        self.assertNotIn("每周二下午", latest)

        _, hist, _ = self.ask("以前组会时间是哪天？", 2, "s2")
        self.assertIn("每周二下午", hist)

        # Precision cut: forgetting '书展海报主色' must NOT block unrelated '南山公园爬山' raw_history!
        self.ask("记住：书展海报主色=墨绿")
        self.ask("忘掉书展海报主色", 1)
        self.assertEqual(self.ask("还记得书展海报主色吗？", 2, "s3")[1], s.EMPTY)
        _, unrelated_hist, _ = self.ask("还记得上次想去南山公园爬山吗？", 2, "s3")
        self.assertIn("南山公园爬山", unrelated_hist)

    def test_legacy_db_schema_migration(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "withdrawals.db").touch()
        with sqlite3.connect(self.folder / "notes.db") as legacy:
            legacy.executescript("""
            CREATE TABLE notes(
              id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT UNIQUE, scope TEXT, title TEXT, body TEXT,
              kind TEXT, born REAL, confirmed REAL, stage INTEGER, source TEXT, version INTEGER,
              UNIQUE(scope,title));
            CREATE VIRTUAL TABLE idx USING fts5(words,tokenize='unicode61 remove_diacritics 0');
            CREATE TABLE meta(key TEXT PRIMARY KEY,value INTEGER);
            INSERT INTO notes VALUES(1,'u1','personal','旧偏好','喜欢黑咖啡','偏好',1700000000,1700000000,0,'src',1);
            INSERT INTO idx(rowid,words) VALUES(1,'黑咖 咖啡');
            """)
        # Opening via store.opened() migrates seamlessly and preserves existing row #1
        _, ev, _ = self.ask("黑咖啡", 1, "s2")
        self.assertIn("喜欢黑咖啡", ev)
        self.ask("更正：旧偏好=改喝乌龙茶", 2)
        _, ev2, _ = self.ask("旧偏好", 3, "s3")
        self.assertIn("乌龙茶", ev2)

    def test_onnx_semantic_recall_and_graceful_degradation(self):
        self.ask("偏好：肠胃敏感=少喝冰美式，改喝热乌龙茶")
        self.ask("偏好：阅读习惯=睡前看纸质书半小时")
        if s.vectors.available():
            _, ev1, _ = self.ask("下午点什么饮料比较合适？", 1, "s2")
            self.assertIn("热乌龙茶", ev1)
            _, ev2, _ = self.ask("晚上睡觉前一般做什么？", 1, "s2")
            self.assertIn("纸质书", ev2)
            # Irrelevant query should stay empty
            _, ev_irrel, _ = self.ask("请解释波粒二象性", 1, "s2")
            self.assertEqual(ev_irrel, "")
        # Graceful degradation when model dir is missing
        self.assertIsNone(s.vectors.embed("测试", model_dir=self.home / "nonexistent"))
        self.assertFalse(s.vectors.available(model_dir=self.home / "nonexistent"))

    def test_m3_episode_and_staging_candidates(self):
        # High-confidence active note must never be overwritten by staging
        self.ask("记住：接口格式=JSON")
        added = s.record_episode(
            self.folder, "2026-12-17", "书展排版与接口约定", "确认使用 JSON；待完成封面终稿",
            "qq-days/2026-12-17.md", BASE - 3600, BASE,
            candidates=[
                ("personal", "接口格式", "XML", "决定"),
                ("personal", "封面终稿", "周五前发给印厂校对", "待办"),
                ("personal", "敏感测试", "密码=123456", "临时"),
            ],
            now=BASE,
        )
        self.assertEqual(added, 1)  # XML blocked by conflict, password blocked by safe()

        # Candidate list & confirm flow
        clist = self.ask("候选列表")[0]
        self.assertIn("封面终稿", clist)
        self.assertNotIn("XML", clist)
        cid = clist.splitlines()[0].split()[0]  # e.g. #2
        # Unconfirmed staging is NOT recalled yet
        self.assertNotIn("印厂校对", self.ask("封面终稿怎么安排？", 1, "s2")[1])
        # Confirming activates it and keeps active JSON intact
        self.assertIn("已确认候选", self.ask(f"确认候选{cid}", 1)[0])
        self.assertIn("印厂校对", self.ask("封面终稿怎么安排？", 1, "s2")[1])
        self.assertIn("JSON", self.ask("接口格式", 1, "s2")[1])

        # Episode recall on history question
        _, ep_ev, _ = self.ask("还记得之前聊过书展排版吗？", 1, "s2")
        self.assertIn("情景摘要", ep_ev)
        self.assertIn("2026-12-17", ep_ev)


if __name__ == "__main__":
    unittest.main()

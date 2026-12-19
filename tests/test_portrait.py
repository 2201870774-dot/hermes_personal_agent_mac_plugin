from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from datetime import datetime
from layout import PLUGINS
from peliane_learn import load
import sqlite3
import importlib

g=load(PLUGINS/"peliane-growth")
p=importlib.import_module("peliane_growth.portrait")
T=datetime(2026,12,10,10,tzinfo=p.TZ).timestamp()
D=86400


class Portrait(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.h=Path(tmp.name)

    def test_projection(self):
        folder=self.h/"plugin-data/agent-plugin-peliane-memory-test"
        folder.mkdir(parents=True)
        with closing(sqlite3.connect(folder/"notes.db")) as db, db:
            db.execute("CREATE TABLE notes(id,kind,title,confirmed,stage,scope,uid)")
            db.executemany("INSERT INTO notes VALUES(?,'偏好','title',?,0,?,?)",
                           [(1,T,'personal','u'),(2,T,'other','k'),(3,T,'personal','rev')])
        self.assertFalse(p.notes(self.h,"personal"))
        with closing(sqlite3.connect(folder/"withdrawals.db")) as db, db:
            db.execute("CREATE TABLE revoked(uid)")
            db.execute("INSERT INTO revoked VALUES('rev')")
        self.assertEqual([r["id"] for r in p.notes(self.h,"personal")],[1])

    def test_threshold_conflict_and_retraction(self):
        with g.core.dbopen(self.h) as db:
            for i in range(3):
                p.record(db,"a","兴趣","历史","感兴趣",T+i*D,str(i))
                self.assertEqual(p.cards(db,"a",T+i*D)[0]["active"],i==2)
            self.assertFalse(p.cards(db,"b",T+3*D))
            p.record(db,"a","兴趣","历史","不感兴趣",T+3*D,"x")
            self.assertFalse(p.cards(db,"a",T+3*D)[0]["active"])
            p.command(db,"b","删除画像#4",T+3*D)
            self.assertEqual(p.cards(db,"a",T+3*D)[0]["status"],"待核对")
            p.command(db,"a","确认画像#4",T+3*D)
            p.expire(db,T+100*D)
            self.assertEqual(p.cards(db,"a",T+100*D)[0]["status"],"本人确认")
            p.command(db,"a","撤回画像依据#5",T+100*D)
            self.assertFalse(p.cards(db,"a",T+100*D))

    def test_pause_and_expiry(self):
        with g.core.dbopen(self.h) as db:
            p.command(db,"a","设置画像：学习·数学=入门",T)
            p.command(db,"a","暂停画像",T)
            p.record(db,"a","目标","数学","实践",T,"x")
            self.assertEqual(len(p.cards(db,"a",T)),1)
            self.assertFalse(p.cards(db,"a",T)[0]["active"])
            p.command(db,"a","恢复画像",T)
            p.record(db,"a","目标","数学","实践",T,"x")
            self.assertEqual(len(p.cards(db,"a",T+91*D)),1)

    def prepare_review(self):
        import yaml
        entries={k:dict(settings=dict(qq_owner_hash="binding")) for k in
                 ("partner-style","peliane-memory","peliane-growth","peliane-contact")}
        (self.h/"config.yaml").write_text(yaml.safe_dump(dict(plugins=dict(enabled=list(entries),entries=entries))))
        with g.core.dbopen(self.h) as db:
            g.core.setflag(db,"owner","binding")
            for i in range(3):
                p.record(db,"private","兴趣","历史","感兴趣",T+i*D,"secret"+str(i))

    def test_anonymous_review(self):
        self.prepare_review()
        calls=[]
        def ask(home,prompt,packet):
            calls.append(str(packet))
            return dict(decision="建议核对"),50,8
        for t in (T+3*D,T+3*D,T+4*D):
            p.review(self.h,t,ask)
        self.assertEqual(len(calls),1)
        for x in ("历史","private","secret","binding","2026"):
            self.assertNotIn(x,calls[0])
        with g.core.dbopen(self.h) as db:
            self.assertFalse(p.cards(db,"private",T+4*D)[0]["active"])
            self.assertEqual(g.panel.usage(db,T+4*D)["items"][-1]["inputs"],50)

    def test_inflight(self):
        self.prepare_review()
        def ask(*args):
            with g.core.dbopen(self.h) as db:
                p.command(db,"private","删除画像#3",T+3*D)
            return dict(decision="保留观察"),9,1
        p.review(self.h,T+3*D,ask)
        with g.core.dbopen(self.h) as db:
            self.assertFalse(db.execute("SELECT * FROM portrait_reviews").fetchall())
            self.assertEqual(db.execute("SELECT status FROM growth_calls").fetchone()[0],"discarded")

    def test_local_and_invalid_review(self):
        self.prepare_review()
        with g.core.dbopen(self.h) as db:
            g.core.setflag(db,"reflect_local","1")
        p.review(self.h,T+3*D,lambda *a:self.fail())
        with g.core.dbopen(self.h) as db:
            self.assertFalse(db.execute("SELECT * FROM growth_calls").fetchall())
            g.core.setflag(db,"reflect_local","")
        p.review(self.h,T+3*D,lambda *a:({"decision":"保留观察","text":"私事"},2,3))
        with g.core.dbopen(self.h) as db:
            self.assertEqual(p.cards(db,"private",T+3*D)[0]["review"],"本地规则")

    def test_only_direct_statements(self):
        with g.core.dbopen(self.h) as db:
            for q in ("如果我喜欢历史","朋友说我喜欢历史","我喜欢历史吗？","教我数学","我在生病","我喜欢历史，别记","我一直习惯用纸笔","我喜欢政治"):
                self.assertIsNone(p.observe(db,"personal",q,T,"s"))
            for q in ("我喜欢历史","我刚开始学习历史","我的长期目标是系统学习历史"):
                self.assertTrue(p.observe(db,"personal",q,T,"s"))
            items=p.summary(db,"personal",T)
            self.assertEqual(len(items),1)
            self.assertEqual({x["axis"] for x in items[0]["items"]},{"学习","目标","兴趣"})
            self.assertFalse(any(x["active"] for x in items[0]["items"]))
            self.assertFalse(p.summary(db,"work",T))

    def test_no_upgrading_ability_or_goal(self):
        with g.core.dbopen(self.h) as db:
            for i in range(5):
                for q in ("我数学水平是熟练","我计划了解数学"):
                    p.observe(db,"a",q,T+i*D,str(i))
            self.assertTrue(all(c["status"]=="暂定判断" for c in p.cards(db,"a",T+5*D)))

    def test_context_and_priority(self):
        with g.core.dbopen(self.h) as db:
            p.command(db,"personal","设置画像：学习·数学=熟练",T)
            p.command(db,"personal","设置画像：兴趣·历史=感兴趣",T)
            p.command(db,"work","设置画像：兴趣·教育=感兴趣",T)
            self.assertIn("边界条件",p.hint(db,"personal","讲讲数学",T))
            for q in ("讲讲历史","这次从零讲讲数学","帮同学推荐数学教材","你好"):
                self.assertFalse(p.hint(db,"personal",q,T))
            self.assertEqual(p.rank(p.priority(db,T),"教育"),0)
            self.assertEqual(p.rank(p.priority(db,T),"历史学"),1)
            p.command(db,"personal","暂停画像",T)
            self.assertFalse(p.priority(db,T))
            self.assertFalse(p.hint(db,"personal","讲讲数学",T))

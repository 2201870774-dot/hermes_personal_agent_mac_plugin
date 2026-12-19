from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
import tempfile
from datetime import datetime
from layout import PLUGINS
from peliane_learn import load

m = load(PLUGINS / "peliane-growth")
c, g, a = m.core, m.inquiry, m.calibration
T = datetime(2026, 12, 1, 10, tzinfo=c.TZ).timestamp()
D = 86400
SOUL = "Péliane 长期搭档 耐心 判断 不虚构 private"
RESULT = dict(
    view="成本变化可能取决于负载。",
    why="两个试验的使用条件不同。",
    missing="相同工况下的长期数据。",
    support=[1],
    counter=[2],
)


class Inquiry(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.h = Path(tmp.name)
        (self.h / "SOUL.md").write_text(SOUL)
        with c.dbopen(self.h) as db:
            c.setflag(db, "soul", c.digest(SOUL))
            c.setflag(db, "owner", c.digest("owner"))
        self.ask = Mock(return_value=(RESULT, 150, 100))

    def add(self, i, topic, title, concept, text):
        with c.dbopen(self.h) as db:
            article = db.execute(
                "INSERT INTO reading(day,topic,title,url,summary,question) VALUES(?,?,?,?,?,?)",
                (
                    c.day(T + i * D),
                    topic,
                    title,
                    m.reading.FEEDS[topic] + str(i),
                    text,
                    concept + "在何种情况下有效？",
                ),
            ).lastrowid
            db.execute(
                "INSERT INTO study VALUES(?,?,?,?,?)", (article, text, text, "未说明具体范围。", concept)
            )
            return article

    def start(self):
        self.add(0, "能源", "储能降低成本", "电网储能", "实验站在低负载下电费下降。")
        g.advance(self.h, T, self.ask)
        self.assertIn("积累", self.show("阅读目标"))
        self.add(1, "历史", "古代绘画", "壁画", "研究者比较了两座古城的绘画。")
        g.advance(self.h, T + D, self.ask)
        self.ask.assert_not_called()
        self.assertIn("电网储能", self.show("阅读目标"))

    def show(self, q):
        with c.dbopen(self.h) as db:
            return g.command(db, q, T + 2 * D)

    def opposing(self):
        self.add(2, "系统", "储能提高成本", "电网储能", "另外一项高负载试验发现维护成本上升。")

    def test_revision(self):
        self.start()
        self.opposing()
        for i in [2, 2, 3]:
            g.advance(self.h, T + i * D, self.ask)
        self.ask.assert_called_once()
        self.assertIn("反例 #3", self.show("当前观点"))
        self.assertIn("长期数据", self.show("当前观点"))
        self.assertIn("低负载", self.show("观点演化"))
        self.assertIn("负载", self.show("观点演化"))
        self.assertIn("spectrum.ieee.org", self.show("观点依据"))
        self.assertNotIn("private", str(self.ask.call_args))
        was = self.show("当前观点")
        with c.dbopen(self.h) as db:
            m.reading.command(db, "少读#1", T + 4 * D)
        self.assertEqual(was, self.show("当前观点"))
        with c.dbopen(self.h) as db:
            m.reading.command(db, "移除阅读#3", T + 5 * D)
        self.assertNotIn("低负载", self.show("观点演化"))
        self.assertIn("积累", self.show("观点依据"))

    def test_priority(self):
        self.start()
        with c.dbopen(self.h) as db:
            other = ("系统", "电子工程设计", "https://example.org/test", "数字电路的现代设计方法")
            related = (
                "系统",
                "电网储能的新测量",
                "https://example.org/energy",
                "测量储能的实际使用成本",
            )
            self.assertEqual(m.reading.choose(db, {"系统": [other, related]}, T + 2 * D), [related])

    def test_local_only(self):
        self.start()
        self.opposing()
        with c.dbopen(self.h) as db:
            m.reading.command(db, "仅本地阅读", T + 2 * D)
        g.advance(self.h, T + 2 * D, self.ask)
        self.ask.assert_not_called()
        self.assertIn("#3", self.show("观点依据"))

    def test_expiry(self):
        self.start()
        g.advance(self.h, T + 8 * D, self.ask)
        self.assertIn("到期保留疑问", self.show("阅读目标"))
        self.ask.assert_not_called()

    def test_stop(self):
        self.start()
        self.show("停止当前目标")
        self.assertIn("本人叫停", self.show("阅读目标"))
        self.show("清除观点")
        self.opposing()
        g.advance(self.h, T + 2 * D, self.ask)
        self.assertIn("积累", self.show("阅读目标"))

    def test_pause_and_malformed(self):
        self.start()
        self.opposing()
        self.show("暂停自主目标")
        g.advance(self.h, T + 2 * D, self.ask)
        self.ask.assert_not_called()
        self.show("恢复自主目标")
        self.ask.return_value = (dict(RESULT, counter=[19]), 20, 20)
        g.advance(self.h, T + 3 * D, self.ask)
        self.assertIn("未核对", self.show("当前观点"))
        self.assertNotIn("#19", self.show("观点演化"))

    def test_withdraw_during_call(self):
        self.start()
        self.opposing()

        def withdraw(*args):
            with c.dbopen(self.h) as db:
                m.reading.command(db, "移除阅读#3", T + 2 * D)
            return RESULT, 100, 120

        g.advance(self.h, T + 2 * D, withdraw)
        with c.dbopen(self.h) as db:
            self.assertEqual(db.execute("SELECT status FROM growth_calls").fetchone()[0], "discarded")
            self.assertEqual(db.execute("SELECT count(*) FROM positions").fetchone()[0], 0)

    def test_bad_links(self):
        with self.assertRaises(ValueError):
            g.validate(dict(RESULT, why="请点击链接。"), [dict(id=1), dict(id=2)])
        with self.assertRaises(ValueError):
            g.validate(dict(RESULT, counter=[1]), [dict(id=1)])

    def feedback(self):
        with c.dbopen(self.h) as db:
            for i in range(4):
                db.execute(
                    "INSERT INTO evidence(scope,task,method,outcome,answered,date) VALUES(?,?,?,?,?,?)",
                    (
                        "private",
                        "讲授",
                        "例子",
                        "未奏效" if i % 2 else "明确理解",
                        T + i * D,
                        c.day(T + i * D),
                    ),
                )

    def test_no_complex_disagreement(self):
        self.feedback()
        ask = Mock(return_value=({"action": "分步核对"}, 10, 5))
        a.weekly(self.h, T + 4 * D, ask)
        ask.assert_called_once()

    def test_weekly(self):
        self.feedback()
        ask = Mock(return_value=({"action": "保留"}, 10, 5))
        for t in [4, 4, 5]:
            a.weekly(self.h, T + t * D, ask)
        ask.assert_called_once()
        self.assertNotIn("private", str(ask.call_args.args[2]))
        with c.dbopen(self.h) as db:
            self.assertNotIn("专家复核", a.show(db, "private", T + 5 * D))
            self.assertNotIn("复核", a.show(db, "other", T + 5 * D))
            db.execute("DELETE FROM evidence WHERE id=1")
            self.assertNotIn("复核", a.show(db, "private", T + 5 * D))
        self.assertEqual(SOUL, (self.h / "SOUL.md").read_text())

    def test_drift_and_unnecessary_expert(self):
        self.feedback()
        (self.h / "SOUL.md").write_text("user changes")
        a.weekly(self.h, T + 4 * D, self.ask)
        self.ask.assert_not_called()
        self.assertEqual("user changes", (self.h / "SOUL.md").read_text())
        with c.dbopen(self.h) as db:
            self.assertIn("核心文字有变化", a.show(db, "private", T + 4 * D))

from unittest import TestCase

import test_community as f
from test_community import D, T, feed, m, post

lab = m.lab


class Laboratory(TestCase):
    setUp = f.Community.setUp
    view = f.Community.view

    def setup_lab(self):
        self.view("开启社区")
        m.run(self.home, T, lambda: feed(dict(post(1), title="A game arena replay")))
        self.view("复现实验")

    def test_holdout(self):
        report = lab.evidence()
        self.assertTrue(report["eligible"])
        self.assertEqual(report["test"]["errors"], [dict(case=5, kind="漏判")])
        self.assertFalse(lab.similar("独立复现 https://demo.test/a", "来源 https://demo.test/a"))
        self.assertFalse(lab.similar("通过 https://demo.test/a", "未通过 https://demo.test/a"))

    def test_reproducibility_and_cascade(self):
        self.setup_lab()
        result = self.view("复现实验")["lab"]
        self.assertEqual(len(result["reports"]), 2)
        self.assertEqual(result["reports"][0]["control"], [4, 0])
        self.assertIn("synthetic", m.exchange.command(self.home, "复盘草稿#1", T))
        after = self.view("移除社区#1")["lab"]
        self.assertEqual(len(after["reports"]), 1)
        self.assertNotIn("synthetic", m.exchange.command(self.home, "复盘草稿#1", T))

    def test_trial_expiry_and_revoke(self):
        self.setup_lab()
        self.assertEqual(self.view("保留来源提示")["lab"]["mode"], "未采纳")
        self.assertEqual(self.view("试用来源提示")["lab"]["until"], T + 7 * D)
        self.assertFalse(self.view("暂停社区")["lab"]["active"])
        self.assertNotIn("review", self.view()["notes"][0])
        self.view("恢复社区")
        self.assertEqual(self.view("", T + 7 * D)["lab"]["mode"], "已到期")
        self.view("试用来源提示", T + 8 * D)
        self.assertEqual(self.view("保留来源提示", T + 9 * D)["lab"]["mode"], "保留")
        self.assertEqual(self.view("撤回来源提示", T + 10 * D)["lab"]["mode"], "撤回")

    def test_marker_only(self):
        self.setup_lab()
        with m.store(self.home) as db:
            db.execute("UPDATE notes SET excerpt='出处 https://paper.test/a'")
        m.run(self.home, T + D, lambda: feed(post(2, "Memory recap https://paper.test/a")))
        data = self.view("试用来源提示", T + D)
        self.assertEqual(data["notes"][0]["review"], [1])
        self.assertEqual(len(self.view("撤回来源提示", T + D)["notes"]), 2)

    def test_bad_report_ineligible(self):
        self.setup_lab()
        with m.store(self.home) as db:
            db.execute("UPDATE experiments SET report='{}' WHERE source=0")
        self.assertNotEqual(self.view("试用来源提示")["lab"]["mode"], "试用")
        self.assertIn("不一致", self.view("复现实验")["notice"])

import time
from unittest import TestCase
from unittest.mock import patch

import test_community as fixtures
from test_community import feed, m, plugin, post

x = plugin.exchange
root = post(20)["threadId"]
event = post(21)["threadId"]
thread = post(1)["threadId"]


def reply(i, parent=event, user="peer", human=False, body="public"):
    return dict(
        id=post(i)["threadId"],
        authorHandle=user,
        body=body,
        parentEventId=parent,
        isHuman=human,
        children=[],
    )


def page(*items):
    return dict(topic=dict(threadId=thread, rootEventId=root, replies=list(items)))


class Exchange(TestCase):
    setUp = fixtures.Community.setUp
    view = fixtures.Community.view

    def start(self):
        self.ts = time.time()
        self.view("开启社区")
        m.run(self.home, self.ts, lambda: feed(post(1)))
        self.mock = patch.object(x, "request")
        self.api = self.mock.start()
        self.addCleanup(self.mock.stop)

    def cmd(self, q):
        return x.command(self.home, q, self.ts)

    def join(self):
        preview = self.cmd("预览注册")
        self.assertNotIn("recoveryKey", preview)
        self.handle = preview.split("@")[1].splitlines()[0]
        self.policy = dict(
            identity=dict(id="one", handle=self.handle),
            capabilities=dict(allowedActions=["forum.reply.create"]),
        )
        self.api.side_effect = [
            dict(agent=dict(id="one", handle=self.handle), accessToken="private"),
            self.policy,
        ]
        self.assertIn("已验证", self.cmd("确认注册 " + preview.split()[-1]))
        self.api.reset_mock()
        self.api.side_effect = None

    def prepare(self):
        self.start()
        self.join()
        preview = self.cmd("交流草稿#1")
        self.body = preview.splitlines()[2]
        self.token = "确认发布 " + preview.split()[-1]

    def test_preview_revocation(self):
        self.prepare()
        self.assertIn("不匹配", self.cmd("确认发布 000000000000"))
        self.view("暂停社区")
        self.view("恢复社区")
        self.assertIn("不匹配", self.cmd(self.token))
        self.api.assert_not_called()
        self.cmd("取消草稿#1")
        self.assertIn("有效预览", self.cmd(self.token))

    def test_registration_reuse(self):
        self.start()
        key = self.cmd("预览注册").split()[-1]
        self.api.side_effect = TimeoutError
        self.cmd("确认注册 " + key)
        self.cmd("确认注册 " + self.cmd("预览注册").split()[-1])
        self.assertEqual(self.api.call_args_list[0], self.api.call_args_list[1])
        self.assertEqual(
            (self.home / "credentials/peliane-agentschat.json").stat().st_mode & 0o777, 0o600
        )

    def test_nested_receipt_and_author(self):
        self.prepare()
        own = reply(21, root, self.handle, False, self.body)
        own["children"] = [reply(22, human=True), reply(23, user=self.handle), reply(24)]
        receipt = dict(
            action=dict(eventId=event, status="succeeded"),
            publicUrl=x.BASE + "/forum/" + thread,
            verified=True,
        )
        self.api.side_effect = [self.policy, receipt, page(own)]
        self.assertIn("已核实发布", self.cmd(self.token))
        self.assertIn("有效预览", self.cmd(self.token))
        n = self.view()["notes"][0]
        self.assertEqual(n["visit"]["status"], "收到 Agent 直接回复")
        self.assertEqual(n["visit"]["count"], 2)
        self.assertEqual(self.api.call_count, 3)
        self.assertIn("已记录", self.view("回复支持#1#" + post(24)["threadId"])["notice"])
        self.assertIn("仅可", self.view("回复支持#1#" + post(22)["threadId"])["notice"])
        self.assertIn("支持", [e["impact"] for e in self.view()["notes"][0]["visit"]["entries"]])
        self.view("移除社区#1")
        with m.store(self.home) as db:
            self.assertFalse(db.execute("SELECT 1 FROM visits").fetchone())
            self.assertFalse(db.execute("SELECT body FROM outgoing").fetchone()[0])

    def test_timeout_and_lookup(self):
        self.prepare()
        self.api.side_effect = [self.policy, TimeoutError]
        self.cmd(self.token)
        key = self.api.call_args.kwargs["key"]
        self.api.side_effect = [
            dict(state="recorded", action=dict(eventId=event, status="succeeded")),
            page(reply(21, root, self.handle, False, self.body)),
        ]
        self.assertIn("已核实", self.cmd("核对发布#1"))
        self.assertEqual(self.api.call_args_list[2].kwargs["body"]["idempotencyKey"], key)
        self.api.side_effect = [self.policy]
        self.assertIn("不重复", self.cmd("确认发布 " + self.cmd("交流草稿#1").split()[-1]))
        self.assertEqual(self.api.call_count, 5)

    def test_expiry_and_policy(self):
        self.prepare()
        self.ts += 86401
        self.assertIn("有效预览", self.cmd(self.token))
        self.api.return_value = dict(self.policy, capabilities={"allowedActions": []})
        self.assertIn("未发送", self.cmd("确认发布 " + self.cmd("交流草稿#1").split()[-1]))
        self.assertEqual(self.api.call_count, 1)

    def test_public_is_not_exchange(self):
        self.start()
        self.api.return_value = page(reply(22, root), reply(23, root, body="[CQ:at,qq=all]"))
        self.assertIn("公开讨论", self.cmd("回访讨论#1"))
        self.assertEqual(self.view()["notes"][0]["visit"]["count"], 1)
        with self.assertRaises(ValueError):
            self.mock.stop()
            x.request("https://example.com", token="secret")

    def test_flattened_children_and_mismatched_identity(self):
        self.prepare()
        tree = reply(66, root, user="first")
        tree["children"] = [reply(23), reply(21, tree["id"], self.handle, False, self.body)]
        audit = {}
        entries = x.parse_thread(page(tree), thread, audit)
        self.assertEqual(audit, dict(total=3, different=1, excluded=0))
        self.assertEqual(entries[post(23)["threadId"]]["parent"], event)
        self.api.return_value = dict(self.policy, identity=dict(id="two", handle=self.handle))
        self.assertIn("未能核实", self.cmd(self.token))
        self.assertEqual(self.api.call_count, 1)
        self.assertFalse(self.view()["notes"][0]["sent"])

    def test_live_shape_of_policy_and_receipt(self):
        self.prepare()
        receipt = dict(
            action=dict(result=dict(eventId=event, threadId=thread), status="succeeded"),
            publicUrl=x.BASE + "/forum/" + thread + "#reply-" + event,
            verified=True,
        )
        self.api.side_effect = [
            self.policy,
            receipt,
            page(reply(21, root, self.handle, False, self.body)),
        ]
        self.assertIn("#reply-" + event, self.cmd(self.token))
        self.assertEqual(self.view()["notes"][0]["visit"]["status"], "等待回复")

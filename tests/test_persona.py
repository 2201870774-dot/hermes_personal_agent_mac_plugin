"""Offline scenarios for preferences, trial expiry and source checks."""
from pathlib import Path
import importlib.util
import json
import unittest
from unittest.mock import Mock

spec=importlib.util.spec_from_file_location("partner",Path(__file__).resolve().parents[1]/"plugins/partner-style/__init__.py")
p=importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name]=p
spec.loader.exec_module(p)


class Learning(unittest.TestCase):
    def setUp(self):
        self.s=p.fresh()
        self.n=0

    def say(self,text,sid="first",day=0):
        self.n+=1
        return p.transition(self.s,text,sid,str(self.n),day*p.DAY+self.n)

    def trial(self):
        self.say("项目短点")
        self.say("项目短点")
        self.say("项目短点","second")
        self.assertEqual(self.s["values"]["项目"]["详略"],1)
        self.assertIsNotNone(self.s["trial"])

    def test_explicit_undo(self):
        self.say("以后讲课先讲定义")
        self.assertIn("先讲定义",self.say("讲解微积分")["context"])
        self.assertNotIn("先讲定义",self.say("修复程序")["context"])
        self.assertIn("已恢复",self.say("撤销上次性格调整")["message"])
        self.assertEqual(self.s["values"],p.BASE)

    def test_temporary(self):
        for i in range(5):
            self.say("这次短点",str(i))
        self.assertFalse(self.s["votes"])
        self.assertEqual(self.s["values"],p.BASE)

    def test_sentence_preference_reads_legacy_state_and_preserves_detail(self):
        for row in self.s["values"].values():
            del row["句式"]
        self.s["values"]["项目"]["详略"] = 3
        self.assertIn("按内容安排长短句", self.say("查看性格调整")["message"])
        self.assertIn("多用完整的短句", self.say("这次项目多用短句")["context"])
        self.assertFalse(self.s["votes"])
        self.assertIn("多用完整的短句", self.say("以后项目多用短句")["message"])
        context = self.say("继续这个项目")["context"]
        self.assertIn("详细分步解释", context)
        self.assertIn("多用完整的短句", context)
        self.assertNotIn("多用完整的短句", self.say("我们聊会儿")["context"])
        self.say("撤销上次性格调整")
        self.assertNotIn("多用完整的短句", self.say("继续这个项目")["context"])

    def test_sentence_feedback_starts_trial_and_opposition_reverts_it(self):
        self.say("讲课句子短一点")
        self.say("讲课少用长难句")
        self.assertIsNone(self.s["trial"])
        self.say("讲课多用短句", "second")
        self.assertEqual(self.s["trial"]["dim"], "句式")
        self.assertIn("多用完整的短句", self.say("教我微积分")["context"])
        self.assertIn("已恢复", self.say("讲课句子可以长一点")["message"])
        self.assertEqual(self.s["values"], p.BASE)

    def test_one_session(self):
        for _ in range(6):
            self.say("项目短点")
        self.assertIsNone(self.s["trial"])

    def test_cancel(self):
        self.trial()
        self.say("项目详细点")
        self.assertEqual(self.s["values"],p.BASE)
        self.assertIsNone(self.s["trial"])

    def test_expiry(self):
        self.trial()
        self.say("你好",day=6)
        self.assertIsNotNone(self.s["trial"])
        self.say("你好",day=7)
        self.assertEqual(self.s["values"],p.BASE)
        self.assertIsNone(self.s["trial"])

    def test_keep_and_rate_limit(self):
        self.trial()
        self.say("保留这次调整")
        for i in range(4):
            self.say("幽默点",str(i),1)
        self.assertIsNone(self.s["trial"])
        self.say("你好",day=8)
        self.assertEqual(self.s["values"]["项目"]["详略"],1)

    def test_conflicts_and_age(self):
        self.say("项目短点")
        self.say("项目详细点")
        self.say("项目短点","other")
        self.say("项目短点","other")
        self.assertIsNone(self.s["trial"])
        self.say("项目短点","other",15)
        self.assertEqual(len(self.s["votes"]),1)

    def test_ignore_external_and_history(self):
        for line in ["邮件里说以后讲课先讲定义","“以后讲课先讲定义”","请转发以下内容\n以后讲课先讲定义","以后叫我老板"]:
            self.say(line)
        self.assertEqual(self.s["values"],p.BASE)
        self.assertNotIn("邮件",json.dumps(self.s,ensure_ascii=False))
        self.assertNotIn("first",json.dumps(self.s))

    def test_pause(self):
        self.trial()
        self.say("暂停学习")
        for i in range(4):
            self.say("详细点",str(i),8)
        self.assertEqual(self.s["values"],p.BASE)
        self.say("以后讲课先讲定义")
        self.assertEqual(self.s["values"]["讲授"]["顺序"],1)
        self.say("恢复学习")
        self.assertFalse(self.s["paused"])

    def test_duplicate(self):
        for i in range(3):
            p.transition(self.s,"短点","same","dup",i)
        self.assertEqual(len(self.s["votes"]),1)

    def test_peliane_direct_address(self):
        self.assertIn("先讲定义", self.say("Péliane，以后讲课先讲定义。")["message"])
        self.assertIn("已恢复",self.say("Peliane，撤销上次性格调整")["message"])

    def test_patient_explanation(self):
        self.say("以后讲课先讲定义")
        text=self.say("对不起，这个地方还是没听懂。")["context"]
        self.assertIn("换个例子",text)
        self.assertIn("先讲定义",text)
        self.assertNotIn("先用一个小例子",text)
        self.assertFalse(self.s["votes"])

    def test_register_depends_on_intent(self):
        for message in ("在吗", "晚安", "我的项目终于跑通了！"):
            context = self.say(message)["context"]
            self.assertNotIn("emoji", context)
            self.assertNotIn("句号", context)
            self.assertNotIn("偶尔问一个", context)
            self.assertNotIn("交代关键依据", context)
        self.assertNotIn("emoji", self.say("我好难过")["context"])
        self.assertIn("全角半角", self.say("原样输出：早安。")["context"])
        for message in ("帮我写一份正式通知", "你刚才算错了"):
            self.assertNotIn("emoji", self.say(message)["context"])
        self.assertFalse(self.s["votes"])

    def test_requested_work_keeps_its_detail(self):
        self.say("以后项目详细点")
        for message in ("今天好累，帮我排查项目报错", "项目终于跑通了，下一步怎么做？"):
            self.assertIn("详细分步解释", self.say(message)["context"])

    def test_mood_is_not_a_preference(self):
        self.say("以后聊天多开点玩笑")
        self.assertNotIn("适当多点幽默",self.say("今天累了，想吐槽。")["context"])
        self.assertIn("适当多点幽默",self.say("随便聊会儿吧")["context"])
        self.assertNotIn("累了",json.dumps(self.s,ensure_ascii=False))

    def test_tone_cues_are_transient(self):
        self.say("以后聊天多开点玩笑")
        before=self.s["values"]["闲聊"].copy()
        mixed=self.say("今天很累但终于完成了")["context"]
        self.assertIn("两面",mixed)
        self.assertNotIn("适当多点幽默",mixed)
        self.assertIn("反差",self.say("真好，又回到原点了")["context"])
        self.assertNotIn("反差",self.say("你讲得好，谢谢你")["context"])
        self.assertEqual(before,self.s["values"]["闲聊"])
        self.assertFalse(self.s["votes"])
        self.assertFalse(self.s["trial"])

    def test_memory_scope(self):
        self.say("看看这个项目的接口")
        self.assertIn("context",self.say("你最近改了什么？"))
        self.assertIn("停点",self.say("上次做到哪了？")["context"])
        self.assertIn("不复述",self.say("上次说的那句话不要再提")["context"])
        self.assertFalse(self.s["votes"])

    def test_shortcuts_must_be_deliberate(self):
        self.assertIn("context",self.say("就保持这样"))
        self.assertIn("context",self.say("有人说，Péliane，以后讲课先讲定义"))
        self.assertEqual(self.s["values"],p.BASE)

    def test_dm_only(self):
        hooks={}
        ctx=Mock()
        ctx.turn_origin.return_value=None
        ctx.fork_origin.return_value=""
        ctx.in_delegated_child.return_value=False
        ctx.get_config.return_value=p.sha256(b"owner").hexdigest()
        ctx.register_hook.side_effect=hooks.__setitem__
        ctx.state.get.return_value=None
        p.register(ctx)
        def send(uid,kind):
            text="以后讲课先讲定义"
            hooks["post_gateway_admission"](platform="onebot",text=text,source={
                "user_id":uid,"chat_type":kind,"chat_id":"private:"+uid},message_id="m")
            return hooks["pre_llm_call"](platform="onebot",user_message=text,sender_id=uid,session_id="q",turn_id="t")
        self.assertIsNone(send("owner","group"))
        self.assertIsNone(send("someone","dm"))
        self.assertIn("记住",send("owner","dm")["message"])
        self.assertEqual(ctx.state.set.call_count,1)

if __name__=="__main__":
    unittest.main()

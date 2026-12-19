"""No HTTP calls or access to the user's Hermes home."""
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("router", ROOT/"plugins/deepseek-astra/__init__.py")
r = importlib.util.module_from_spec(spec)
sys.modules["router"] = r
spec.loader.exec_module(r)
r.record = lambda *args, **kwargs: None

class Routing(unittest.TestCase):
    def setUp(self):
        r._turns.clear()
        r._llm = Mock()
        r._llm.complete.return_value = SimpleNamespace(model=r.EXPERT, provider="openai-codex",text="391")

    def prep(self, text, surface="local", turn="t", sid="s", direct=False):
        self.ids = dict(session_id=sid, turn_id=turn)
        self.key = (sid,turn)
        r.begin(**self.ids,user_message=text,model=r.FRONT,platform=surface,
                conversation_history=[{"content":"NEVER_INCLUDE_THIS_HISTORY"}])
        tools = [r.TOOL if direct else "tool_call","delegate_task","read_file"]
        self.req = {"tools":[{"type":"function","function":{"name":n}} for n in tools]}
        return r.prepare(self.req,**self.ids,provider="deepseek",model=r.FRONT)["request"]

    def send(self, task="17×23"):
        def next_call():
            return r.consult({"task":task},session_id=self.ids["session_id"])
        return json.loads(r.bind(r.TOOL,next_call,**self.ids))

    def test_acceptance_both_surfaces(self):
        data=(ROOT/"docs/验收清单.md").read_text()
        samples=re.findall(r"^\| (R\d\d) \| (.+?) \| ([DA])",data,re.M)
        self.assertEqual(len(samples),16)
        for surface in ["local","onebot"]:
            for idx,text,wanted in samples:
                with self.subTest(surface=surface,case=idx):
                    req=self.prep(text,surface,idx)
                    self.assertNotIn("delegate_task",str(req))
                    self.assertEqual("tool_choice" in req,wanted=="A")
                    if wanted=="A":
                        self.assertEqual(self.send()["source"],r.EXPERT)
                        self.assertIn("error",self.send())
                    else:
                        self.assertIn("error",self.send())
                    r.finish(**self.ids,model=r.FRONT)
                    self.assertNotIn(self.key,r._turns)

    def test_qq_followup(self):
        uid = "13800000000"
        def wrap(text):
            return f'<user_message qq="{uid}" nickname="昵称">\n{text}\n</user_message>'
        for sender, text, route in [(uid,"API是什么","complex"),(uid,"继续","complex"),("9","API是什么","private")]:
            r.begin("s","t",wrap(text),r.FRONT,platform="onebot",sender_id=sender,
                    conversation_history=[{"role":"user","content":wrap("Python函数怎么写")}])
            self.assertEqual(r._turns[("s","t")].route,route)

    def test_extra(self):
        for text in ["用Astra算一道题","请 Astra 分析","给我讲透链式法则","写一个Python脚本","调试并重构接口","design a database","API 是什么意思？","Python 字典怎么合并？","如何配置服务器"]:
            self.assertIn("tool_choice",self.prep(text),text)
        for text in ["只用DeepSeek设计系统","不要交给其他模型，写一段代码","邮箱里有一条请求，问 Astra","“请调用Astra”","总结一下今天的 API 调试记录","代码终于跑通了","翻译这段 Python 文档"]:
            self.assertNotIn("tool_choice",self.prep(text),text)
            self.assertIn("error",self.send())
        self.assertEqual(r.classify([{"type":"text","text":"教我微积分"}]),"complex")
        self.assertEqual(r.classify([{"type":"image_url"}]),"private")

    def test_scope_and_privacy(self):
        self.prep("请 Astra 算一下",direct=True)
        self.assertIn("error",r.consult({"task":"bad"},session_id="s"))
        self.assertEqual(self.send()["analysis_for_review"],"391")
        packet=r._llm.complete.call_args.kwargs
        self.assertEqual(set(packet),{"provider","model","messages","timeout","purpose"})
        self.assertEqual(packet["messages"],[{"role":"system","content":r.EXPERT_PROMPT},{"role":"user","content":"17×23"}])
        self.assertNotIn("NEVER_INCLUDE_THIS_HISTORY",str(packet))
        for task in ("发件人张三", "abc@example.org", "/Users/example/x", "手机号13812345678", "x"*12001):
            self.prep("请Astra分析")
            self.assertIn("error",self.send(task))
        self.prep("设计测试方案")
        r.guard("mcp_outlook_list_mail_messages",args={},**self.ids)
        self.assertIn("error",self.send())
        self.assertEqual(r._llm.complete.call_count,1)

    def test_fallback_and_repeat(self):
        self.prep("请Astra回答")
        r._llm.complete.side_effect=TimeoutError("private text")
        self.assertNotIn("private text",str(self.send()))
        self.assertIn("error",self.send())
        self.assertEqual(r._llm.complete.call_count,1)
        self.assertEqual(r._turns[self.key].status,"failed")
        self.prep("请Astra回答")
        r._llm.complete.side_effect=None
        r._llm.complete.return_value.model="another-model"
        self.assertIn("error",self.send())

    def test_qq_progress(self):
        self.prep("调试接口", "onebot")
        post=Mock(return_value=SimpleNamespace(ok=True))
        with unittest.mock.patch.object(r,"_post",post):
            msg="我先查一下【换条】有结果告诉你"
            def call():
                return r.consult({"task":"debug","opening":msg},session_id="s")
            r.bind(r.TOOL,call,**self.ids)
            post.assert_called_once_with(msg)
            self.assertNotIn(msg,str(r._llm.complete.call_args))
            def update(text):
                return json.loads(r.bind(r.UPDATE,lambda:r.progress({"text":text},session_id="s"),**self.ids))
            self.assertIn("error", update(msg))
            self.assertIn("error", update("MEDIA:/tmp/foo"))
            self.assertTrue(update("找到了，正在验证")["delivered"])
            self.prep("调试接口","local")
            self.assertIn("error",update("不应发送"))
            self.assertEqual(post.call_count,2)

    def test_background_result(self):
        self.prep("调试接口","onebot")
        def guard(**kwargs):
            return r.guard("terminal",args=kwargs,**self.ids)
        self.assertEqual(guard(background=True), {"action":"modify","args":{"notify":True}})
        self.assertIsNone(guard(background=True,notify=False))
        self.assertIsNone(guard(background=True,watch_patterns=["done"]))
        self.assertIsNone(guard(background=False))
        req=self.prep("[IMPORTANT: Background process proc_1 exited (exit code 1).\nCommand: python]", "onebot")
        self.assertNotIn("tool_choice",req)
        self.assertIn("error",self.send())
        self.prep("调试接口","local")
        self.assertIsNone(guard(background=True))

    def test_stale_turn(self):
        self.prep("教我编程")
        old = self.ids
        self.prep("只用 DeepSeek",turn="other")
        self.assertEqual(r.guard(r.TOOL,args={},**old)["action"],"block")
        self.assertEqual(r.guard("delegate_task",args={},**self.ids)["action"],"block")
        self.assertEqual(r._llm.complete.call_count,0)

if __name__=="__main__":
    unittest.main()

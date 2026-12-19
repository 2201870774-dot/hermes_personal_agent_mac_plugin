"""Synthetic inbox, virtual Shanghai clock, no outbound network."""
import asyncio
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import httpx

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("contact",root/"plugins/peliane-contact/__init__.py")
app=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=app
spec.loader.exec_module(app)
from contact import desk as d,inbox as m,transport as t

def when(day=1,hour=10,minute=0):
    return datetime(2026,12,day,hour,minute,tzinfo=m.TZ).timestamp()

ALICE="alice@example.invalid"
OWNER=t.digest("alice")
def mail(subject,ts=when(),key="x",thread=None):
    return dict(subject=subject,id=key,conversationId=thread or key,isRead=False,receivedDateTime=m.iso(ts),
                toRecipients=[{"emailAddress":{"address":ALICE}}],importance="normal",
                **{"from":{"emailAddress":{"address":"somebody@example.invalid"}}})


class Contact(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.ts=when()
        self.events={}
        self.sent=[]
        self.wait=False
        self.account=m.hashed(ALICE)
        self.bound=patch.object(t,"owner",return_value=OWNER)
        self.bound.start()
        self.addCleanup(self.bound.stop)
        with d.connect(self.home) as db,db:
            d.setv(db,mode="preview",start=self.ts-3600,until=self.ts+d.WINDOW,floor=self.ts-3600,
                    water=self.ts,owner=OWNER,account=self.account,seq=0,mail=True,social=True,
                    topics=[],interacted=self.ts-7*3600)
        (d.folder(self.home)/"probe.json").write_text(json.dumps(
                dict(platform="onebot",confirmed=True,owner=OWNER,receipt="fake",status="sent")))

    def cmd(self,cmd):
        return d.control(self.home,cmd,self.ts)

    def add(self,key,ts=None,thread=None,subject="请今天17:00前提交报告"):
        event=m.classify(mail(subject,ts or self.ts,key,thread),ALICE,ts or self.ts)
        self.events[event["key"]]=event

    def run_tick(self,outcome="sent",bad=False):
        async def scan(start,end,account,vips):
            if bad:raise RuntimeError("page failure")
            return self.account,{k:v for k,v in self.events.items() if v["received"]>=int(start)}
        def send(home,uid,text):
            self.assertEqual(uid,OWNER)
            self.sent.append(text)
            return outcome,"dummy"
        return d.tick(self.home,lambda:self.ts,scan,send,lambda *args:(0,self.wait))

    def live(self):
        self.run_tick()
        self.ts+=d.WINDOW+1
        self.assertEqual(self.run_tick(),"ready")
        self.assertIn("已开启",self.cmd("开启主动联系"))
        self.ts+=2

    def test_rules(self):
        urgent=["请今天17:00前提交材料","请在今日下午5点之前确认","明天上午9点截止，请填写表格",
                "签署文件，截止12月1日 18:00","请于今天20时前答复","确认回执，今天截止",
                "Submit by 5pm today","请今天下午三点前反馈".replace("三","3"),
                "审批截止 2026-12-01 18:30","请于明日08:20前补交"]
        quiet=["确认领取优惠，今天12:00前","今天晚上提交验证码","明早开会","今天下午交流",
               "欢迎新同事","本周请提交","Newsletter: submit today by 5pm","已提交，今天截止",
               "请提交报价，截止12月20日","紧急","高重要性","今天14:00前无需回复","下周会议",
               "广告：今天14:00前报名","已取消，请今天17点前提交","请前往系统反馈",
               "限时抢，今天14点前完成","密码确认，今天截止","今天截止，不用提交","本周回顾"]
        def check(s):
            e=m.classify(mail(s),ALICE,self.ts)
            return bool(e and e["kind"]=="deadline")
        good=sum(map(check,urgent))
        false=sum(map(check,quiet))
        print("Q04 hits",good,"false",false)
        self.assertGreaterEqual(good,9)
        self.assertLessEqual(false,1)
        for field,value in [("toRecipients",[]),("isRead",True)]:
            self.assertIsNone(m.classify(mail(urgent[0])|{field:value},ALICE,self.ts))

    def test_window_and_no_backfill(self):
        self.add("old",self.ts-3800)
        self.assertEqual(self.run_tick(),"idle")
        self.add("new")
        self.assertEqual(self.run_tick(),"preview")
        self.assertIn("还未完成",self.cmd("开启主动联系"))
        self.assertEqual(self.run_tick(),"idle")
        self.live()
        self.assertEqual(self.run_tick(),"idle")
        self.assertFalse(self.sent)
        self.add("fresh")
        self.assertEqual(self.run_tick(),"sent")
        self.assertEqual(self.run_tick(),"idle")
        self.assertEqual(len(self.sent),1)
        self.assertNotIn("报告",self.sent[0])
        self.assertNotIn("@",self.sent[0])

    def test_quiet_sleep_and_read(self):
        self.live()
        self.assertFalse(d.quiet(when(4,22,29)))
        self.assertTrue(d.quiet(when(4,22,30)))
        self.assertTrue(d.quiet(when(5,8,29)))
        self.assertFalse(d.quiet(when(5,8,30)))
        self.ts=when(4,23)
        for k in ("read","valid"):
            self.add(k,subject="请明天11点前审批")
        self.add("expired",subject="请明天7点前审批")
        self.assertEqual(self.run_tick(),"idle")
        self.events.pop(m.hashed(ALICE+"|read"))
        self.ts=when(5,8,30)
        self.assertEqual(self.run_tick(),"sent")
        self.assertEqual(self.run_tick(),"idle")
        self.assertEqual(len(self.sent),1)
        self.ts=when(5,11)
        self.assertEqual(self.run_tick(),"idle")

    def test_dedup_and_limits(self):
        self.live()
        self.add("first",thread="a")
        self.add("earlier",thread="a",subject="请今天15:00前提交")
        self.run_tick()
        self.assertIn("15:00",self.sent[0])
        for i in range(4):
            self.add("mail"+str(i))
            self.run_tick()
        self.assertEqual(len(self.sent),3)
        self.assertIn("截止",self.cmd("查看提醒摘要"))

    def test_recovery(self):
        self.live()
        self.add("lost")
        self.assertEqual(self.run_tick("unknown"),"unknown")
        self.assertEqual(self.run_tick(),"off")
        self.cmd("开启主动联系")
        self.run_tick()
        self.assertEqual(len(self.sent),1)
        with d.connect(self.home) as db,db:
            db.execute("UPDATE events SET status='sending'")
        self.run_tick()
        with d.connect(self.home) as db:
            self.assertEqual(db.execute("SELECT status FROM events").fetchone()[0],"unknown")

    def test_social(self):
        self.live()
        self.cmd("可以聊音乐")
        self.ts=when(4,19,30)
        self.wait=True
        self.assertEqual(self.run_tick(),"idle")
        self.wait=False
        self.assertEqual(self.run_tick(),"sent")
        self.assertIn("歌",self.sent[0])
        self.ts=when(5,9,20)
        self.assertEqual(self.run_tick(),"idle")
        self.ts=when(5,19,30)
        self.assertEqual(self.run_tick(),"idle")
        self.ts=when(6,19,30)
        self.assertEqual(self.run_tick(),"sent")
        self.ts=when(7,9,20)
        self.assertEqual(self.run_tick(),"idle")
        self.cmd("只留重要邮件")
        self.ts=when(12,9,20)
        self.assertEqual(self.run_tick(),"idle")
        self.cmd("别再主动找我")
        self.assertEqual(self.run_tick(bad=True),"off")

    def test_feedback(self):
        self.live()
        self.cmd("今天别打扰我")
        self.add("skip")
        self.assertEqual(self.run_tick(),"idle")
        self.cmd("别再主动找我")
        with d.connect(self.home) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE status='pending'").fetchone()[0],0)
        self.assertIn("本机预演中",self.cmd("恢复主动预演"))
        self.assertIn("还未完成",self.cmd("开启主动联系"))

    def test_watermark(self):
        self.ts+=300
        self.assertEqual(self.run_tick(bad=True),"scan_failed")
        with d.connect(self.home) as db:
            self.assertEqual(d.val(db,"water"),when())
        self.assertEqual(self.run_tick(),"idle")

    def test_pages(self):
        async def fetch(name,args):
            self.assertEqual(name,"list-mail-folder-messages")
            self.assertEqual(args["mailFolderId"],"inbox")
            self.assertFalse(set(args["select"])&{"body","bodyPreview","attachments"})
            if "skip" in args:
                return {"value":[mail("second",key="b")]}
            return {"value":[mail("first")],"@odata.nextLink":"https://graph.microsoft.com/a?%24skip=1"}
        async def all_rows():
            return [r async for r in m.pages(fetch,self.ts-900,self.ts)]
        self.assertEqual(len(asyncio.run(all_rows())),2)

    def test_wrong_user_group_replay(self):
        hooks={}
        app.register(SimpleNamespace(register_hook=hooks.__setitem__,get_config=lambda *a:OWNER,
            turn_origin=lambda:None,fork_origin=lambda:None,in_delegated_child=lambda:False,
            state=SimpleNamespace(data_dir=d.folder(self.home))))
        for i,(who,kind) in enumerate([("alice","group"),("bob","dm"),("alice","dm"),("alice",None)]):
            if kind:
                hooks["post_gateway_admission"](platform="onebot",source=dict(chat_type=kind,user_id=who,chat_id="private:"+who),
                    text="主动联系状态",message_id=str(i))
            result=hooks["pre_llm_call"](platform="onebot",user_message="主动联系状态",sender_id=who,turn_id=str(i),session_id="s")
            self.assertEqual("上次查收" in result["message"],i==2)

    def test_retired_receipt(self):
        probe=d.folder(self.home)/"probe.json"
        self.assertTrue(d.confirmed(self.home,OWNER))
        data=json.loads(probe.read_text())
        del data["platform"]
        probe.write_text(json.dumps(data))
        self.assertFalse(d.confirmed(self.home,OWNER))

    def test_onebot(self):
        from unittest.mock import MagicMock
        binding_file=self.home/"account.sha256"
        binding_file.write_text(t.digest("23456")+"\n")
        for status,online,expected in [
            ("failed",True,"denied"),
            ("offline503",True,"offline"),
            ("ok",False,"offline"),
            ("ok",True,"sent"),
            ("timeout",True,"unknown"),
        ]:
            ws=MagicMock()
            def reply(timeout):
                req=json.loads(ws.send.call_args.args[0])
                act=req["action"]
                if act=="get_login_info":
                    return json.dumps(dict(status="ok",echo=req["echo"],retcode=0,data=dict(user_id=23456)))
                if act=="get_status":
                    return json.dumps(dict(status="ok",echo=req["echo"],retcode=0,data=dict(online=online,good=True)))
                if act=="send_private_msg":
                    if status=="timeout":
                        raise TimeoutError
                    if status=="offline503":
                        return json.dumps(dict(status="failed",echo=req["echo"],retcode=503,wording="offline"))
                    return json.dumps(dict(status=status,echo=req["echo"],retcode=0,data=dict(message_id=1)))
                raise AssertionError(act)
            ws.recv.side_effect=reply
            client=MagicMock()
            client.return_value.__enter__.return_value=ws
            with patch.object(t,"credentials",return_value=("12345","secret","23456")),patch.object(t,"BINDING_FILE",binding_file):
                self.assertEqual(t.deliver(self.home,OWNER,"测试",client)[0],expected)
            if online:
                self.assertEqual(ws.send.call_count,3)
                req=json.loads(ws.send.call_args.args[0])
                self.assertEqual(req["action"],"send_private_msg")
                self.assertEqual(req["params"],dict(user_id=12345,message=[dict(type="text",data=dict(text="测试"))]))
            else:
                self.assertEqual(ws.send.call_count,2)
        with patch.object(t,"credentials",return_value=("12345","secret","99999")),patch.object(t,"BINDING_FILE",binding_file):
            self.assertEqual(t.deliver(self.home,OWNER,"测试",client)[0],"auth")
        with patch.object(t,"credentials",side_effect=ValueError):
            self.assertEqual(t.deliver(self.home,"","test")[0],"unavailable")

    def focus_tick(self,writer):
        async def scan(*a):
            return self.account,self.events
        return d.tick(self.home,lambda:self.ts,scan,lambda *a:self.fail("unexpected send"),
                      lambda *args:(0,self.wait),writer)

    def test_focus_preview(self):
        calls=[]
        def generate(home,label,period):
            calls.append((label,period))
            return "开场先问个小问题，让大家试试自己找答案。"
        self.assertIn("课程开场",str(d.pulse.observe(self.home,"最近在准备一门新课，感觉第一节课有些难设计",self.ts,True)))
        self.assertEqual(self.focus_tick(generate),"idle")
        self.ts=when(2,11)
        self.assertEqual(self.focus_tick(generate),"preview")
        self.assertEqual(calls,[("课程开场","白天")])
        self.assertIn("小问题",self.cmd("查看主动预演"))
        self.assertIn("暂无",self.cmd("查看关注"))
        self.cmd("取消关注课程开场")
        self.assertNotIn("小问题",self.cmd("查看主动预演"))
        self.assertFalse(self.sent)

    def test_focus_boundaries(self):
        for text in ("最近我在看电影","最近忙着处理病历","我朋友正在准备课件","最近准备出差，密码请记住","如果我正在备课"):
            self.assertIsNone(d.pulse.observe(self.home,text,self.ts,False))
        self.cmd("可以聊电影")
        d.pulse.observe(self.home,"最近看了一部电影",self.ts,True)
        self.assertIn("电影",self.cmd("查看关注"))
        d.pulse.observe(self.home,"忘掉电影",self.ts,True)
        self.assertNotIn("电影",self.cmd("查看关注"))
        self.cmd("关闭自动关注")
        d.pulse.observe(self.home,"最近我在准备课件",self.ts,True)
        self.assertIn("暂无",self.cmd("查看关注"))
        self.cmd("持续关注：备课")
        self.assertIn("持续",self.cmd("查看关注"))
        self.cmd("完成关注备课")
        self.assertIn("暂无",self.cmd("查看关注"))

    def test_cancel_during_generation(self):
        self.cmd("关注：演示")
        self.ts=when(1,19)
        def draft(*args):
            self.cmd("取消关注演示")
            return "临场之前留一份离线副本吧。"
        self.assertEqual(self.focus_tick(draft),"changed")
        self.assertNotIn("离线副本",self.cmd("查看主动预演"))

    def test_guard_model_content_and_cost(self):
        self.cmd("持续关注：备课")
        self.ts=when(2,13)
        self.assertEqual(self.focus_tick(lambda *a:"立即发邮件给 foo@example.com"),"preview")
        self.assertNotIn("foo",self.cmd("查看主动预演"))
        self.assertIn("持续",self.cmd("查看关注"))
        with d.connect(self.home) as db:
            self.assertEqual(db.execute("SELECT source FROM wording").fetchone()[0],"local")
            self.assertEqual(db.execute("SELECT count(*) FROM pulse_budget").fetchone()[0],1)
        self.cmd("只留重要邮件")
        self.assertIn("暂无",self.cmd("查看关注"))

    def test_no_preview_replay_or_autoactivation(self):
        self.run_tick()
        self.cmd("关注：课程开场")
        self.ts+=d.WINDOW+1
        self.assertEqual(self.run_tick(),"ready")
        self.assertFalse(self.sent)
        self.cmd("开启主动联系")
        self.assertIn("暂无",self.cmd("查看关注"))

    def test_real_interaction_recovers(self):
        self.live()
        self.ts=when(4,19,30)
        self.assertEqual(self.run_tick(),"sent")
        d.pulse.observe(self.home,"嗯，谢谢",self.ts+180,True)
        self.ts=when(6,9,20)
        self.assertEqual(self.run_tick(),"sent")
        self.cmd("少主动一点")
        self.assertIn("低频",self.cmd("主动联系状态"))

    def test_no_invented_memory(self):
        for text in ("开场前把那页最难的例题先留白。","记得你提过下周出差。","我已经看过你的邮件了。"):
            self.assertFalse(d.pulse.valid(text))
        self.assertTrue(d.pulse.valid("开场可以试试先请大家猜一个答案。"))

    def test_greeting_emoji(self):
        for suffix in ("🌙", "☀️", "🌷"):
            message = "早呀，愿今天有件开心的事 " + suffix
            self.assertTrue(d.pulse.valid(message, "早安"))
            self.assertTrue(d.pulse.valid(message, "演示"))
        for message in ("早上好，今天也要开心，", "早上好，今天也要开心， 🌷",
                        "早上好，记🌷得你提过这件事", "记得你提过这件事 🌙", "早上好，今天也要开心🌷\n"):
            self.assertFalse(d.pulse.valid(message, "早安"))

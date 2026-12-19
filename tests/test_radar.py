"""No network, invented calendar intervals and project fixtures."""
from pathlib import Path
from unittest.mock import patch
import sqlite3,sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from peliane_tick import load
d=load(Path(__file__).resolve().parents[1])
r=d.radar
c=r.calendars
t=d.local(1797292800).replace(hour=11,minute=0,second=0).timestamp()
pid=d.hashed("书展")


def entry(name="书展评审",start=3600,uid="x",end=7200):
    return dict(title=name,uid=uid,start=t+start,end=t+end)


class Radar(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.h=Path(tmp.name)/".hermes"
        self.owner=patch.object(d.transport,"owner",return_value="bound")
        self.owner.start()
        self.addCleanup(self.owner.stop)
        with d.connect(self.h) as db,db:
            d.setv(db,owner="bound",account="acct",mode="preview",floor=t-d.DAY,water=t-60,
                   until=t+7*d.DAY,seq=0,radar=True,social=True,mail=True,interacted=t)
        self.sources={"Apple":[entry()],"Outlook":[entry()]}
        self.stats={pid:(2,t-16000)}
        self.mail={}
        self.cmd("【书展】跟踪项目")
        self.cmd("【书展】项目关键词：海岛展")
        self.cmd("【书展】项目进度：60%")

    def cmd(self,text):
        self.assertTrue(d.operation(text))
        return d.control(self.h,text,t)

    def tick(self,ts=t):
        async def scan(start,end,account,vips,projects=None):
            return account,self.mail
        def bundle(home,db,at):
            return d.val(db,"projects"),self.sources,self.stats
        def forbidden(*a):
            self.fail("No transmission")
        with patch.object(r,"collect",side_effect=bundle):
            return d.tick(self.h,lambda:ts,scan,forbidden,lambda *args:(t,False),forbidden)

    def test_calendar_merge(self):
        self.assertEqual(len(r.merge(self.sources,{})),1)
        self.sources["Outlook"]=[entry(uid="other")]
        self.assertEqual(len(r.merge(self.sources,{})),1)
        self.sources["Outlook"].append(entry(start=10800,end=12500))
        self.assertEqual(len(r.merge(self.sources,{})),2)

    def test_graph_privacy(self):
        e=dict(start={"dateTime":"2026-12-15T08:00:00","timeZone":"UTC"},
               end={"dateTime":"2026-12-15T09:00:00","timeZone":"UTC"},subject="书展评审",sensitivity="private")
        self.assertEqual(c.graph_event(e)["title"],"")
        self.assertEqual(d.local(c.graph_event(e)["start"]).hour,16)
        for diff in (dict(isAllDay=True),dict(isCancelled=True),dict(showAs="free"),dict(responseStatus={"response":"declined"})):
            self.assertIsNone(c.graph_event(e|diff))

    def test_merged_push(self):
        self.mail={"test":dict(key="test",thread="t",project=pid,kind="deadline",
                               received=t-5,expires=t+5400,timed=1)}
        self.assertEqual(self.tick(),"preview")
        body=self.cmd("查看主动预演")
        for value in ("落在已排日程","同项目","2 项待办"):
            self.assertIn(value,body)
        self.assertNotIn("书展评审",body)
        self.assertEqual(self.tick(t+600),"idle")
        self.assertIn("60%",self.cmd("查看项目进度"))
        self.assertIn("相关邮件 1 封",self.cmd("查看项目进度"))

    def test_reschedule_and_cancellation(self):
        self.sources={"Apple":None,"Outlook":[entry("海岛展",start=4*3600,end=5*3600)]}
        self.assertEqual(self.tick(),"idle")
        self.assertIn("不可用",self.cmd("事务状态"))
        self.assertIn("日程 1 项",self.cmd("查看项目进度"))
        self.sources["Outlook"]=[]
        self.assertEqual(self.tick(t+7200),"idle")
        self.assertNotIn("项目日程",self.cmd("查看事务"))

    def test_pre_meeting_then_complete(self):
        self.assertEqual(self.tick(),"preview")
        self.assertIn("待办",self.cmd("查看主动预演"))
        self.cmd("【书展】完成项目")
        self.assertNotIn("书展",self.cmd("查看项目进度"))
        self.assertEqual(self.tick(t+7200),"idle")

    def test_after(self):
        self.sources={"Apple":[entry(start=-8000,end=-5000)]}
        self.assertEqual(self.tick(),"idle")
        self.sources={"Apple":[entry()]}
        self.assertEqual(self.tick(t+10860),"preview")
        self.assertIn("预定结束",self.cmd("查看主动预演"))

    def test_stale(self):
        self.sources={}
        self.assertEqual(self.tick(t+3*d.DAY+600),"preview")
        self.assertEqual(self.tick(t+4*d.DAY),"idle")
        self.assertIn("三天",self.cmd("查看主动预演"))

    def test_conflict_without_mail(self):
        self.cmd("关闭邮件提醒")
        self.sources["Outlook"]=[entry("另一个安排",3900,"two",5000)]
        self.assertEqual(self.tick(),"preview")
        self.assertIn("重叠",self.cmd("查看主动预演"))

    def test_no_project_ambiguity(self):
        self.cmd("【画展】项目关键词：海岛展")
        with d.connect(self.h) as db:
            plans=d.val(db,"projects")
        self.assertEqual(r.match("海岛展策划",plans),"")
        self.assertEqual(r.match("书展策划",plans),pid)

    def test_real_memory_schema(self):
        path=self.h/"plugin-data"/"agent-plugin-peliane-memory-test"
        path.mkdir()
        db=sqlite3.connect(path/"notes.db")
        db.execute("ATTACH DATABASE ? AS guard",(str(path/"withdrawals.db"),))
        db.executescript("""CREATE TABLE notes(uid,scope,kind,confirmed);CREATE TABLE guard.revoked(uid);
            INSERT INTO guard.revoked VALUES('revoked')""")
        db.executemany("INSERT INTO notes VALUES(?,?,?,?)",[(uid,"name:"+pid,"待办",t) for uid in ("revoked","active")])
        db.commit()
        db.close()
        self.assertEqual(r.tasks(self.h,{pid:{}})[pid],(1,t))

    def test_controls(self):
        self.cmd("只留重要邮件")
        self.assertIn("已关闭",self.cmd("事务状态"))
        self.assertEqual(self.tick(),"idle")
        self.cmd("恢复事务关联")
        self.assertEqual(self.tick(),"preview")
        self.cmd("别再主动找我")
        self.assertEqual(self.tick(),"off")

    def test_mail_failure_does_not_block_calendar_or_replay_pending(self):
        async def fail(*args):
            raise RuntimeError
        with d.connect(self.h) as db,db:
            db.execute("INSERT INTO events VALUES('old','old','deadline',?,?,1,'pending',?,'')",
                       (t-60,t+3600,t))
        with patch.object(r,"collect",return_value=(
                {pid:dict(name="书展",terms=["书展"],updated=t-60,pct=60)},self.sources,self.stats)):
            self.assertEqual(d.tick(self.h,lambda:t,fail,lambda *a:self.fail(),lambda *a:(t,True)),"preview")
        with d.connect(self.h) as db:
            self.assertEqual(d.val(db,"water"),t-60)
            self.assertEqual(db.execute("SELECT kind FROM events WHERE status='preview'").fetchone()[0],"radar")
            self.assertEqual(db.execute("SELECT status FROM events WHERE key='old'").fetchone()[0],"pending")

    def test_policies_and_audit(self):
        self.assertEqual(d.policy.panel(self.h,t,"联系模式安静模式")["mode"],"preview")
        self.assertEqual(self.tick(),"idle")
        self.assertIn("模式",d.policy.panel(self.h,t)["checks"][0]["reason"])
        self.cmd("联系模式专注工作")
        self.assertEqual(self.tick(),"preview")
        snapshot=d.policy.panel(self.h,t)
        self.assertEqual(snapshot["counts"],[1,0])
        self.assertEqual(snapshot["history"][0]["status"],"preview")
        for forged in ("开启主动联系","执行脚本","联系模式直接发送"):
            with self.assertRaises(ValueError):
                d.policy.panel(self.h,t,forged)

    def test_native_reservation_and_mute(self):
        ts=d.local(t).replace(hour=15).timestamp()
        self.cmd("联系模式自然陪伴")
        with d.connect(self.h) as db,db:
            self.assertEqual(d.slot_for(db,ts),"午后")
            self.assertIsNone(d.choose(db,ts,ts-30000,False,True,True))
            self.assertEqual(d.val(db,"why"),"reminder")
            d.setv(db,muted=ts+10)
            self.assertFalse(d.choose(db,ts,ts-30000,False))
            d.policy.command(db,"解除今日静默")
            self.assertEqual(d.choose(db,ts,ts-30000,False)["kind"],"social")

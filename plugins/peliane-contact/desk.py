"""Local scheduling decisions and transactional delivery journal, independent of chat models."""
import asyncio
from contextlib import contextmanager
from datetime import datetime,timedelta
import fcntl
import json
import os
import sqlite3
import time
from . import inbox,transport,pulse,radar,policy,sharing
from .inbox import TZ,DAY,hashed

NAME="peliane-contact"
WINDOW=72*3600
TOPICS={
    "读书":"最近读到过哪句话，让你忍不住停下来多看了一遍？",
    "音乐":"最近有没有一首歌，听完一遍就又点回去的？",
    "散步":"最近散步时，有没有发现一个以前没留意的小地方？",
    "电影":"最近看过的片子里，有哪个镜头还会突然想起来？",
}
GREET={
    "午后":"下午好，来跟你打声招呼",
    "早安":"早呀，愿今天有件让你高兴的小事",
    "晚上好":"晚上好，今天过得怎么样？"
}
COMMANDS={"主动联系状态","查看主动预演","查看提醒摘要","今天别打扰我","只留重要邮件","恢复问候",
          "别再主动找我","暂停主动联系","恢复主动预演","开启主动联系","主动联系帮助","清空闲聊话题",
          "关闭邮件提醒","恢复邮件提醒","只看截止邮件","恢复重点邮件"}
COUNTS=("preview","sent","unknown","sending")


def folder(home):
    return home/"plugin-data"/NAME


@contextmanager
def connect(home):
    p=folder(home)
    p.mkdir(mode=0o700,parents=True,exist_ok=True)
    p.chmod(0o700)
    f=p/"desk.db"
    if not f.exists():
        f.touch(mode=0o600,exist_ok=True)
    f.chmod(0o600)
    db=sqlite3.connect(f,timeout=3)
    db.row_factory=sqlite3.Row
    try:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS events(
          key TEXT PRIMARY KEY, thread TEXT, kind TEXT, received REAL, expires REAL,
          timed INTEGER, status TEXT, at REAL, receipt TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS activity ON events(status,at);
        CREATE TABLE IF NOT EXISTS audit(at REAL,reason TEXT);
        """)
        pulse.schema(db)
        db.executescript(sharing.SCHEMA)
        yield db
    finally:
        db.close()


def val(db,key,default=None):
    row=db.execute("SELECT v FROM meta WHERE k=?",(key,)).fetchone()
    return json.loads(row[0]) if row else default


def setv(db,**pairs):
    db.executemany("INSERT OR REPLACE INTO meta VALUES(?,?)",
                   [(k,json.dumps(v,ensure_ascii=False)) for k,v in pairs.items()])


def audit(db,ts,reason):
    db.execute("INSERT INTO audit VALUES(?,?)",(ts,reason))
    db.execute("DELETE FROM audit WHERE at<?",(ts-14*DAY,))
    db.execute("DELETE FROM events WHERE at<? AND status!='pending'",(ts-30*DAY,))


def local(ts):
    return datetime.fromtimestamp(ts,TZ)


def stamp(ts):
    return local(ts).strftime("%m月%d日 %H:%M") if ts else "尚无"


def quiet(ts):
    d=local(ts)
    return not 510<=d.hour*60+d.minute<1350


def social_slot(ts):
    d=local(ts)
    n=d.hour*60+d.minute
    if 555<=n<565:
        return "早安"
    if 1170<=n<1180:
        return "晚上好"


def slot_for(db,ts):
    t=local(ts)
    if val(db,"profile")=="自然陪伴" and t.hour==15 and t.minute<10:
        return "午后"
    return social_slot(ts)


def confirmed(home,bound):
    try:
        probe=json.loads((folder(home)/"probe.json").read_text())
        return bool(probe.get("platform")=="onebot" and probe.get("confirmed") and probe["status"]=="sent" and probe["receipt"]
                    and probe["owner"]==bound==transport.owner(home))
    except Exception:
        return False


def mode(db,ts):
    m=val(db,"mode","off")
    return "ready" if m=="preview" and ts>=val(db,"until",0) else m


def setup(home,ts):
    bound=transport.owner(home)
    transport.credentials(home,bound)
    account,_=asyncio.run(inbox.timed_scan(ts,ts))
    with connect(home) as db,db:
        if val(db,"owner"):
            raise ValueError("Existing installation")
        setv(db,mode="preview",owner=bound,account=account,start=ts,until=ts+WINDOW,
             floor=ts,water=ts,mail=True,social=True,topics=[],interacted=ts,muted=0,seq=0)
        audit(db,ts,"baseline")


def summary(db,ts):
    m={"off":"已停止","preview":"本机预演中","ready":"预演结束，等待你开启","live":"已开启"}[mode(db,ts)]
    if mode(db,ts)=="preview":
        m+="，到 "+stamp(val(db,"until"))+" 自动停止预演"
    status=dict(db.execute("SELECT status,count(*) FROM events WHERE at>=? GROUP BY status",(val(db,"start",0),)))
    unknown=status.get("unknown",0)+status.get("sending",0)
    topics="、".join(val(db,"topics",[])) or "未选兴趣话题"
    return (f"主动联系{m}。上次查收 {stamp(val(db,'last_ok'))}。"
            +("最近一次巡检未成功。" if val(db,"error") else "")
            +f"\n邮件{'开' if val(db,'mail') else '关'}，问候{'开' if val(db,'social') else '关'}，{topics}。"
            +("\n静默至 "+stamp(val(db,"muted"))+"。" if val(db,"muted",0)>ts else "")
            +f"\n预演 {status.get('preview',0)} 条，接口成功 {status.get('sent',0)} 条，"
            +f"待核对 {unknown} 条，被拒或未发 {status.get('denied',0)+status.get('unavailable',0)+status.get('auth',0)} 条。"
            +f"\n自动关注{'开' if val(db,'auto',True) else '关'}，智能文案{'开' if val(db,'creative',True) else '关'}，"
            +("标准频率。" if val(db,'regular',True) else "低频。"))


def render(event,ts):
    kind=event["kind"]
    if kind=="social":
        label=event["thread"]
        return pulse.RULES[label][2] if label in pulse.RULES else GREET.get(label,"（话题已撤回）")
    if kind=="deadline":
        end=local(event["expires"])
        day="今天" if end.date()==local(ts).date() else "明天"
        when=day+(end.strftime(" %H:%M") if event["timed"] else "")
        return f"有封邮件的截止时间是{when}，方便时看一下 Outlook，别错过了。"
    if kind=="priority":
        return "有位你标记过的联系人发来了需要处理的邮件，方便时看一下 Outlook。"
    return "有邮件可能需要处理，具体时间请以 Outlook 为准。"


def operation(text):
    return sharing.accepts(text) or text in policy.COMMANDS or radar.operation(text) or pulse.supported(text) or text in COMMANDS or any(text==prefix+t for prefix in ("可以聊","不再聊") for t in TOPICS)


def control(home,text,ts):
    with connect(home) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if val(db,"owner")!=transport.owner(home):
            return "绑定信息有变化，主动联系不可用。"
        setv(db,interacted=ts)
        if sharing.accepts(text):
            return sharing.command(home,db,text,ts)
        if text in policy.COMMANDS:
            return policy.command(db,text)
        if radar.operation(text):
            return radar.control(db,text,ts)
        if text in ("只留重要邮件","别再主动找我","暂停主动联系","恢复主动预演","关闭邮件提醒","开启主动联系"):
            radar.reset(db)
            if text=="只留重要邮件":
                setv(db,radar=False)
        if pulse.supported(text):
            return pulse.command(db,text,ts)
        if text in ("只留重要邮件","别再主动找我","暂停主动联系","恢复主动预演"):
            db.execute("DELETE FROM focus")
        if text=="清空闲聊话题":
            pulse.drop(db,pulse.TOPICS)
        if text.startswith("不再聊") and text[3:] in TOPICS:
            pulse.drop(db,[text[3:]])
        if text=="主动联系状态":
            return summary(db,ts)+"\n"+policy.command(db,"联系策略")+"\n"+radar.control(db,"事务状态",ts)
        if text=="查看主动预演":
            rows=db.execute("SELECT events.*,wording.body FROM events LEFT JOIN wording USING(key) WHERE status='preview' ORDER BY at DESC LIMIT 6").fetchall()
            return summary(db,ts)+"\n"+("\n".join(stamp(r["at"])+"　"+(sharing.describe(sharing.current(home,db,ts,r["thread"])) if r["thread"].startswith("share:") else r["body"] or render(r,r["at"])) for r in rows)
                                      or "还没有符合条件的预演消息。")
        if text=="查看提醒摘要":
            rows=db.execute("""SELECT * FROM events WHERE kind NOT IN ('social','radar') AND expires>? AND status IN
                ('pending','digest','denied','auth','unknown','unavailable','limited','merged')
                ORDER BY expires LIMIT 6""",(ts,)).fetchall()
            return "\n".join(render(r,ts) for r in rows) or "目前没有保留的待查邮件。"
        if text=="主动联系帮助":
            return ("用「主动联系状态」「查看主动预演」「查看提醒摘要」查看情况。可说「今天别打扰我」"
                    "「只留重要邮件」「恢复问候」「可以聊读书」「不再聊读书」「别再主动找我」。"
                    "可选读书、音乐、散步、电影。「分享候选」「联系反馈」查看分享与调整。「关注帮助」查看跟进设置，「事务帮助」查看项目关联。预演结束后由你说「开启主动联系」。")
        if text in ("别再主动找我","暂停主动联系"):
            setv(db,mode="off",seq=val(db,"seq",0)+1)
            db.execute("DELETE FROM events WHERE status IN ('pending','digest','limited','merged')")
            return "主动联系和邮件巡检已停止，待发项已清空。正常聊天不受影响。"
        if text=="今天别打扰我":
            until=(local(ts)+timedelta(days=1)).replace(hour=8,minute=30,second=0,microsecond=0)
            setv(db,muted=until.timestamp())
            return "好，明早 08:30 前不主动打扰你。"
        if text in ("只留重要邮件","恢复问候"):
            setv(db,social=text=="恢复问候")
            if text=="只留重要邮件" and not val(db,"mail"):
                setv(db,mail=True,water=ts,floor=ts,seq=val(db,"seq")+1)
            return summary(db,ts)
        if text in ("关闭邮件提醒","恢复邮件提醒"):
            if text=="关闭邮件提醒":
                db.execute("DELETE FROM events WHERE status IN ('pending','digest','limited','merged')")
            if val(db,"mail")!=(text=="恢复邮件提醒"):
                setv(db,mail=text=="恢复邮件提醒",water=ts,floor=ts,seq=val(db,"seq")+1)
            return summary(db,ts)
        if text in ("只看截止邮件","恢复重点邮件"):
            setv(db,deadline_only=text=="只看截止邮件")
            return "只筛选明确截止的待办。" if text=="只看截止邮件" else "已允许重点联系人待办，联系人名单默认空。"
        if text in ("开启主动联系","恢复主动预演"):
            if text=="开启主动联系":
                if mode(db,ts)=="live":
                    return summary(db,ts)
                if (ts<val(db,"until") or not val(db,"last_ok") or val(db,"last_ok")<val(db,"start")
                        or not confirmed(home,val(db,"owner"))):
                    return "还未完成 72 小时预演、邮箱检查或私聊确认。不会自动开启。"
                # State changes only on an explicit owner command. Never replay the preview queue.
                db.execute("DELETE FROM focus")
                new="live"
            else:
                new="preview"
                setv(db,until=ts+WINDOW,start=ts)
            db.execute("DELETE FROM events WHERE status IN ('pending','digest','limited','merged')")
            setv(db,mode=new,water=ts,floor=ts,seq=val(db,"seq")+1)
            return summary(db,ts)+"\n从现在起重新筛选，旧消息不会补发。"
        if text=="清空闲聊话题" or text[3:] in TOPICS:
            topics=set(val(db,"topics",[]))
            if text=="清空闲聊话题":
                topics.clear()
            elif text.startswith("可以聊"):
                topics.add(text[3:])
            else:
                topics.discard(text[3:])
            setv(db,topics=sorted(topics))
            return summary(db,ts)
        return "未修改。"


def reconcile(db,incoming,ts):
    # Every pending message is included in the scan window again right before selection.
    for r in db.execute("""SELECT key,status FROM events WHERE kind NOT IN ('social','radar') AND
          status IN ('pending','limited','digest','merged','denied','auth','unavailable')""").fetchall():
        if r["key"] not in incoming:
            db.execute("UPDATE events SET status='cancelled' WHERE key=?",(r["key"],))
    for e in incoming.values():
        if e["received"]<val(db,"floor") or e["expires"]<=ts:
            continue
        status="digest" if e["kind"]=="digest" or (val(db,"deadline_only") and e["kind"]=="priority") else "pending"
        db.execute("""INSERT INTO events(key,thread,kind,received,expires,timed,status,at)
            VALUES(:key,:thread,:kind,:received,:expires,:timed,:status,:at)
            ON CONFLICT(key) DO UPDATE SET
            expires=excluded.expires,kind=excluded.kind,timed=excluded.timed,status=excluded.status
            WHERE events.status IN ('digest','pending')""",dict(e,status=status,at=ts))


def choose(db,ts,last_contact,pending_question,mail_ok=True,near_reminder=False,home=None):
    def skip(why):
        setv(db,why=why)
        return None
    if quiet(ts) or ts<val(db,"muted",0) or mode(db,ts) not in ("live","preview"):
        return skip("quiet")
    start=local(ts).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
    profile=val(db,"profile","日常搭档")
    if profile=="安静模式":
        return skip("profile")
    preview=mode(db,ts)=="preview"
    history=[r for r in db.execute("SELECT * FROM events WHERE at>=? ORDER BY at DESC",(ts-14*DAY,))
             if r["status"] in COUNTS and (r["status"]=="preview")==preview]
    sent=[r for r in history if r["kind"]!="social"]
    today=[r for r in sent if r["at"]>=start]
    if mail_ok and val(db,"mail"):
        selected=None
        for r in db.execute("SELECT * FROM events WHERE status='pending' AND expires>? ORDER BY expires,received",(ts,)).fetchall():
            if len(today)>=3:
                db.execute("UPDATE events SET status='limited' WHERE key=?",(r["key"],))
            elif (selected and selected["thread"]==r["thread"]) or any(
                    x["thread"]==r["thread"] and ts-x["at"]<1800 for x in sent):
                db.execute("UPDATE events SET status='merged' WHERE key=?",(r["key"],))
            elif not selected:
                selected=r
        if selected:
            return selected
    if val(db,"radar"):
        if len(today)<3:
            item=radar.pick(db,ts,sent)
            if item:
                return item
        if val(db,"busy_until",0)>ts:
            return skip("busy")
    if profile=="专注工作":
        return skip("profile")
    if near_reminder:
        return skip("reminder")
    if not val(db,"social"):
        return skip("disabled")
    if today:
        return skip("mail")
    pref=sharing.preferences(db,ts)
    if sharing.period(ts) in pref["slots"]:
        return skip("timing")
    window=slot_for(db,ts)
    slot=window if val(db,"greeting",True) and "问候" not in pref["avoid"] else None
    social=[r for r in history if r["kind"]=="social"]
    recent={s["thread"] for s in social}
    focus=pulse.pick(db,ts,recent) if val(db,"follow",True) else None
    if "对话跟进" in pref["avoid"]:
        focus=None
    if val(db,"follow",True) and "对话跟进" not in pref["avoid"] and not focus and db.execute("SELECT 1 FROM focus WHERE due>? AND due<=? AND until>?",(ts,ts+DAY,ts)).fetchone():
        return skip("empty")
    if not window and not focus:
        return skip("empty")
    if pending_question:
        return skip("waiting")
    if ts-last_contact<6*3600 or ts-last_contact>7*DAY:
        return skip("recent")
    regular=val(db,"regular",True) and not pref["low"]
    gap=DAY if regular else 3*DAY
    if not preview:
        unanswered=0
        for s in social:
            word=db.execute("SELECT answered FROM wording WHERE key=?",(s["key"],)).fetchone()
            if word and word[0]:
                break
            unanswered+=1
        if unanswered>=2 and ts-social[0]["at"]<7*DAY:
            return skip("cooldown")
        if unanswered:
            gap=max(gap,2*DAY)
    if (social and ts-social[0]["at"]<gap) or sum(r["at"]>ts-7*DAY for r in social)>=(2 if regular else 1):
        return skip("budget")
    idea=sharing.suggest(home,db,ts) if home and window and not focus else None
    choices=[focus] if focus else [t for t in val(db,"topics",[])+[slot] if slot and t and t not in recent]
    previous_share=social and social[0]["thread"].startswith("share:")
    if idea and not (choices and (previous_share or "问候" in pref["like"]) and idea["kind"] not in pref["like"]):
        choices=[idea["thread"]]
    else:
        idea=None
    if not choices:
        return skip("empty")
    key=hashed("social"+str(start)+(slot or "focus")+str(val(db,"seq",0)))
    row=dict(key=key,thread=choices[0],received=ts,expires=ts+600,kind="social",timed=0)
    cur=db.execute("""INSERT OR IGNORE INTO events(key,thread,kind,received,expires,timed,status,at)
        VALUES(:key,:thread,'social',:received,:expires,0,'candidate',:received)""",row)
    if cur.rowcount:
        row["idea"]=idea
        row["category"]=idea["kind"] if idea else "对话跟进" if focus else "问候"
        return row


def activity(home,bound,ts):
    """Only timestamps, roles and a yes/no question flag leave the local history query."""
    db=sqlite3.connect((home/"state.db").as_uri()+"?mode=ro",uri=True,timeout=2)
    try:
        db.create_function("owner",1,lambda uid:int(bool(uid and hashed(str(uid))==bound)))
        rows=db.execute("""SELECT m.role,m.timestamp,CASE WHEN m.role='assistant' THEN
             (rtrim(m.content) LIKE '%？' OR rtrim(m.content) LIKE '%?') ELSE 0 END
             FROM messages m JOIN sessions s ON s.id=m.session_id
             WHERE m.role IN ('user','assistant') AND m.active=1 AND m.timestamp>=?
             AND NOT coalesce(s.hidden,0) AND NOT coalesce(s.archived,0)
             AND NOT coalesce(m._compressed_summary,0) AND (coalesce(s.parent_session_id,'')='' OR (s.source='onebot' AND s.created_source='onebot'))
             AND ((s.source='onebot' AND s.chat_type='dm' AND s.chat_id=('private:' || s.user_id) AND owner(s.user_id))
             OR (s.source IN ('gui','desktop','cli','tui','local')
                AND coalesce(s.created_source,s.source) IN ('gui','desktop','cli','tui','local')))
             ORDER BY m.timestamp DESC LIMIT 100""",(ts-7*DAY,)).fetchall()
        if not rows:
            return 0,True
        return max((r[1] for r in rows if r[0]=="user"),default=0),bool(rows[0][0]=="user" or rows[0][2])
    finally:
        db.close()


def tick(home,clock=time.time,scan=inbox.timed_scan,send=transport.deliver,context=activity,writer=pulse.draft):
    with (folder(home)/"tick.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return "busy"
        with connect(home) as db:
            ts=int(clock())
            with db:
                db.execute("DELETE FROM audit WHERE at<?",(ts-14*DAY,))
                db.execute("DELETE FROM events WHERE at<? AND status!='sending'",(ts-30*DAY,))
                db.execute("DELETE FROM focus WHERE until<=?",(ts,))
                db.execute("DELETE FROM wording WHERE key NOT IN (SELECT key FROM events)")
                db.execute("DELETE FROM pulse_budget WHERE day<?",(str(local(ts-14*DAY).date()),))
                db.execute("DELETE FROM events WHERE status='candidate'")
                if db.execute("UPDATE events SET status='unknown' WHERE status='sending'").rowcount:
                    setv(db,mode="off",error="delivery")
                    audit(db,ts,"unknown")
                    return "off"
                state=mode(db,ts)
                if state not in ("live","preview"):
                    return state
                seq=val(db,"seq")
                bound=val(db,"owner")
                if bound!=transport.owner(home) or (state=="live" and not confirmed(home,bound)):
                    setv(db,mode="off",error="binding")
                    return "blocked"
                mail=val(db,"mail")
                enabled=val(db,"radar",False)
                plans=val(db,"projects",{}) if enabled else {}
                start=max(val(db,"floor"),val(db,"water")-900)
                first=db.execute("""SELECT min(received) FROM events WHERE expires>?
                    AND status IN ('pending','limited','digest','merged','denied','auth','unavailable')""",(ts,)).fetchone()[0]
                if first is not None:
                    start=min(start,first-1)
            bundle=None
            if enabled:
                try:
                    bundle=radar.collect(home,db,ts)
                except Exception:
                    bundle=(plans,{"Apple":None,"Outlook":None},{})
            try:
                events={}
                mail_ok=True
                if mail:
                    account,events=asyncio.run(scan(start,ts,val(db,"account"),val(db,"vips",[]),*([plans] if plans else [])))
                    if account!=val(db,"account"):
                        raise ValueError("account")
            except Exception:
                mail_ok=False
                events={}
                with db:
                    setv(db,error="scan",why="scan_failed")
                    audit(db,ts,"scan_failed")

            try:
                last,waiting=context(home,bound,ts) if (slot_for(db,ts) or pulse.pick(db,ts,set())) else (0,True)
            except Exception:
                last,waiting=0,True
            now=int(clock())
            with db:
                db.execute("BEGIN IMMEDIATE")
                if seq!=val(db,"seq") or state!=mode(db,now):
                    return "changed"
                if mail and mail_ok:
                    reconcile(db,events,now)
                    setv(db,last_ok=ts,water=ts,error=None)
                if enabled:
                    radar.build(db,now,bundle,events)
                jobs=policy.reminders(home)
                near=any(abs(t-now)<=1800 for t in jobs or ())
                event=choose(db,now,max(last,val(db,"interacted",0)),waiting,mail_ok,near,home)
                if not event:
                    audit(db,now,val(db,"why","no_candidate"))
                    return "idle" if mail_ok else "scan_failed"
                social=event["kind"]=="social"
                label=event["thread"]
                body=(event["text"] if event["kind"]=="radar" else
                      val(db,"links",{}).get(event["key"],render(event,now)))
                idea=event["idea"] if social else None
                if idea:
                    body=idea["body"]
                author="local"
                use_model=social and not idea and val(db,"creative",True) and db.execute(
                    "INSERT OR IGNORE INTO pulse_budget VALUES(?)",(str(local(now).date()),)).rowcount
            if use_model:
                period="早晨" if local(now).hour<11 else "白天" if local(now).hour<18 else "晚上"
                try:
                    text=writer(home,label,period)
                    if pulse.valid(text, label):
                        body,author=text,"deepseek"
                except Exception:
                    pass
            with db:
                db.execute("BEGIN IMMEDIATE")
                now=int(clock())
                if (seq!=val(db,"seq") or state!=mode(db,now) or event["expires"]<=now or quiet(now)
                    or val(db,"muted",0)>now or (social and
                        (not val(db,"social") or now-val(db,"interacted",0)<6*3600))):
                    return "changed"
                if social:
                    if idea and sharing.current(home,db,now,label)!=idea:
                        return "changed"
                    if not idea:
                        pulse.consume(db,label,now)
                    db.execute("INSERT INTO reactions(event,category) VALUES(?,?)",(event["key"],event["category"]))
                if event["kind"] in ("social","radar","deadline","priority"):
                    db.execute("INSERT INTO wording VALUES(?,?,?,0)",(event["key"],"" if idea else body,"theme:"+idea["theme"] if idea else author))
                status="preview" if state=="preview" else "sending"
                if enabled and event["key"] in events:
                    project=events[event["key"]].get("project")
                    if project:
                        cool=val(db,"related",{})
                        cool[hashed("p:"+project)]=now
                        setv(db,related=cool)
                setv(db,why=status)
                db.execute("UPDATE events SET status=?,at=? WHERE key=?",(status,now,event["key"]))
                audit(db,now,status)
                if status=="preview":
                    return status
            # Claim committed. A crash from here to the final commit is never retried.
            with db:
                db.execute("BEGIN IMMEDIATE")
                when=int(clock())
                if (val(db,"profile")=="安静模式" or (social and val(db,"profile")=="专注工作")
                    or mode(db,when)!="live" or seq!=val(db,"seq") or quiet(when)
                    or val(db,"muted",0)>when or event["expires"]<=when
                    or (idea and sharing.current(home,db,when,label)!=idea)
                    or not confirmed(home,bound)
                    or (social and when-val(db,"interacted",0)<6*3600)
                    or not val(db,"social" if social else "radar" if event["kind"]=="radar" else "mail")):
                    outcome,receipt="cancelled",""
                else:
                    outcome,receipt=send(home,bound,body)
                    setv(db,why=outcome)
                db.execute("UPDATE events SET status=?,receipt=? WHERE key=?",(outcome,receipt,event["key"]))
                if outcome in ("denied","unknown","unavailable","auth"):
                    setv(db,mode="off",error="delivery")
                audit(db,when,outcome)
            return outcome

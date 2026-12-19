"""P2. Rebuild the local view on each sweep. No titles in the database or push text."""
import asyncio
import re
import sqlite3
import unicodedata
from . import calendars
from .inbox import DAY,hashed

COMMANDS={"事务状态","查看事务","查看项目进度","关闭事务关联","恢复事务关联",
          "关闭Apple日历","恢复Apple日历","关闭Outlook日历","恢复Outlook日历","事务帮助"}
LABEL=r"[\w .+-]{2,36}"
PROJECT=re.compile(r"【("+LABEL+r")】\s*(跟踪项目|项目进度[：: ]*\d{1,3}%|项目关键词[：: ]+"+LABEL+r"|完成项目|停止跟踪)")


def operation(text):
    return text in COMMANDS or bool(PROJECT.fullmatch(text))


def norm(t):
    return " ".join(unicodedata.normalize("NFKC",t).casefold().split())


def match(title,projects):
    title=norm(title)
    hits=set()
    for pid,p in projects.items():
        for token in p["terms"]:
            if (re.search(r"(?<![a-z0-9])"+re.escape(token)+r"(?![a-z0-9])",title)
                  if token.isascii() else token in title):
                hits.add(pid)
    return next(iter(hits)) if len(hits)==1 else ""


def reset(db):
    from .desk import val,setv
    setv(db,agenda=[],links={},related={},busy_until=0,checked=0,sources={},progress={},seq=val(db,"seq",0)+1)
    db.execute("DELETE FROM events WHERE kind='radar' AND status='candidate'")


def control(db,text,ts):
    from .desk import val,setv,stamp
    plans=val(db,"projects",{})
    if text=="事务帮助":
        return ("「【书展】跟踪项目」「【书展】项目关键词：海岛展」「【书展】项目进度：60%」"
                "「【书展】完成项目」「查看项目进度」「事务状态」「查看事务」。"
                "日历可单独关闭，如「关闭Apple日历」。")
    if text in ("事务状态","查看事务","查看项目进度"):
        states=val(db,"sources",{})
        enabled=val(db,"radar",False)
        lines=["事务关联"+("已启用" if enabled else "已关闭")+"，上次检查 "+stamp(val(db,"checked"))+"。"]
        for k in ("Apple","Outlook"):
            n=states.get(k)
            state="关闭" if not val(db,k,True) else "待查" if k not in states else "不可用" if n is None else f"{n} 项"
            lines.append(k+" 日历 "+state)
        lines.append(f"合并后 {states.get('merged',0)} 项，跟踪 {len(plans)} 个项目。")
        if text!="事务状态":
            for pid,p in plans.items():
                x=val(db,"progress",{}).get(pid,{})
                count=x.get("tasks")
                lines.append(f"【{p['name']}】"+(str(p["pct"])+"%" if p["pct"] is not None else "未填百分比")
                  +("，待办未核对" if count is None else f"，待办 {count} 项")
                  +f"，相关邮件 {x.get('mail',0)} 封，日程 {x.get('calendar',0)} 项。")
        if text=="查看事务":
            lines.extend(item["text"] for item in val(db,"agenda",[])[:6] if item["expires"]>ts)
            lines.extend(list(val(db,"links",{}).values())[:3])
        return "\n".join(lines)
    if text.startswith(("关闭","恢复")):
        key="Apple" if "Apple" in text else "Outlook" if "Outlook" in text else "radar"
        reset(db)
        setv(db,**{key:text.startswith("恢复")})
        return "已"+text+"，正式推送开关未变。"
    m=PROJECT.fullmatch(text)
    name=m[1].strip()
    cmd=m[2]
    pid=hashed(name.casefold())
    if len(name)<2 or name=="个人" or re.search(r"\d{7,}|密码|验证码|密钥",text):
        return "请用不含隐私的简短项目代号。"
    if cmd in ("完成项目","停止跟踪"):
        if not plans.pop(pid,None):
            return "没有找到该项目。"
        reset(db)
        setv(db,projects=plans)
        return "已停止跟踪并清除该项目的关联，原任务和日历保留。"
    plan=plans.setdefault(pid,dict(name=name,pct=None,terms=[norm(name)],updated=ts))
    if cmd.startswith("项目进度"):
        progress=int(re.search(r"\d+",cmd)[0])
        if progress>100:
            return "进度范围为 0% 到 100%。"
        if progress==100:
            return control(db,f"【{name}】完成项目",ts)
        plan.update(pct=progress,updated=ts)
    if cmd.startswith("项目关键词"):
        term=norm(cmd[5:].lstrip(" ：:"))
        if len(term)<2:
            return "关键词至少两个字。"
        if term not in plan["terms"]:
            plan["terms"].append(term)
    reset(db)
    setv(db,projects=plans)
    return f"已跟踪【{name}】，关键词 {'、'.join(plan['terms'])}。下次巡检时更新关联。"


def tasks(home,plans):
    if not plans:
        return {}
    roots=list((home/"plugin-data").glob("agent-plugin-peliane-memory-*/notes.db"))
    if len(roots)!=1:
        return {}
    ledger=roots[0].with_name("withdrawals.db")
    if not ledger.exists():
        return {}
    result={}
    try:
        conn=sqlite3.connect(roots[0].as_uri()+"?mode=ro",uri=True,timeout=1)
        try:
            conn.execute("ATTACH DATABASE ? AS guard",(ledger.as_uri()+"?mode=ro",))
            for pid in plans:
                result[pid]=conn.execute("""SELECT count(*) FILTER (WHERE kind='待办'),max(confirmed)
                  FROM notes WHERE scope=? AND uid NOT IN (SELECT uid FROM guard.revoked)""",("name:"+pid,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    return result


def merge(sources,plans):
    rows=[]
    seen=set()
    for origin in ("Outlook","Apple"):
        for e in sources.get(origin) or []:
            start,end=int(e["start"]),int(e["end"])
            if end<=start:
                continue
            title=norm(e["title"])
            ids=set()
            if e["uid"]:
                ids.add(("uid",e["uid"],start))
            if title:
                ids.add(("title",title,start,end))
            duplicate=bool(ids&seen)
            seen.update(ids)
            if duplicate:
                continue
            rows.append((start,end,match(title,plans),hashed(str(start)+":"+str(end)+":"+title)))
    return sorted(rows)


def collect(home,db,ts):
    from .desk import val
    plans=val(db,"projects",{})
    sources=asyncio.run(calendars.read(home.parent,val(db,"account"),ts,val(db,"Apple",True),val(db,"Outlook",True)))
    return plans,sources,tasks(home,plans)


def build(db,ts,bundle,mail):
    from .desk import setv,val,stamp
    plans,sources,stats=bundle
    calendar=merge(sources,plans)
    counts={k:len(v) if v is not None else None for k,v in sources.items()}
    counts["merged"]=len(calendar)
    busy=max((b for a,b,_,_ in calendar if a<=ts<b),default=0)
    agenda=[]
    links={}
    progress={}
    def add(key,thread,due,expires,text,priority):
        if expires>ts:
            agenda.append(dict(key=hashed("r:"+key),thread=hashed("p:"+thread),due=due,
                              expires=expires,text=text,rank=priority))
    for i,(a,b,p,k) in enumerate(calendar):
        if a<=ts:
            continue
        for c,d,_,other in calendar[i+1:]:
            if c>=b:
                break
            add(k+other,k,c-3*3600,c,f"{stamp(c)} 有两项日程重叠，方便时看一下是否需要调整。",0)
            break
    for key,event in mail.items():
        due=event["expires"]
        if event["kind"]=="deadline" and event["timed"] and any(a<=due<b for a,b,_,_ in calendar):
            links[key]=f"邮件截止时间 {stamp(due)} 落在已排日程中，建议提前处理。"
    for pid,p in plans.items():
        n,latest=stats.get(pid,(None,None))
        changed=max(latest or 0,p["updated"])
        meetings=[r for r in calendar if r[2]==pid]
        emails=[e for e in mail.values() if e.get("project")==pid and e["expires"]>ts]
        progress[pid]=dict(tasks=n,mail=len(emails),calendar=len(meetings))
        upcoming=next((r for r in meetings if r[0]>ts),None)
        past=next((r for r in reversed(meetings) if r[1]<=ts),None)
        details=(f"还有 {n} 项待办" if n else "有未读待处理邮件" if emails else
                 f"登记进度为 {p['pct']}%" if p["pct"] is not None else "")
        for e in emails:
            if e["kind"]=="digest":
                continue
            key=e["key"]
            prefix=links.get(key,"这封项目邮件"+("截止于 "+stamp(e["expires"])+"。" if e["kind"]=="deadline" else "待处理。"))
            if upcoming and upcoming[0]-ts<=DAY:
                prefix+=f"同项目有 {stamp(upcoming[0])} 的日程。"
            if n:
                prefix+=f"还有 {n} 项待办。"
            links[key]=prefix
        if upcoming and details:
            a,b,_,k=upcoming
            extra="，另有相关未读邮件" if emails and n else ""
            add(k+"prep",pid,a-3*3600,a,f"{stamp(a)} 有项目日程，{details}{extra}。要不要先核对准备情况？",1)
        if past and changed<past[1] and details and past[1]>val(db,"floor",ts):
            add(past[3]+"after",pid,past[1]+3600,past[1]+DAY,
                f"{stamp(past[1])} 的项目日程已过预定结束时间，{details}。有新进展可以更新一下。",2)
        if (n or p["pct"] is not None) and not upcoming and not past:
            add(pid+str(changed),pid,changed+3*DAY,changed+10*DAY,
                f"一个跟踪项目已有三天没登记新进展，{details}。方便时可以核对一下。",3)
    agenda.sort(key=lambda r:(r["rank"],r["due"]))
    setv(db,checked=ts,sources=counts,busy_until=busy,progress=progress,links=links,agenda=agenda)


def pick(db,ts,history):
    from .desk import val
    if val(db,"busy_until",0)>ts:
        return None
    for r in val(db,"agenda",[]):
        if not r["due"]<=ts<r["expires"]:
            continue
        if ts-val(db,"related",{}).get(r["thread"],0)<6*3600:
            continue
        if any(h["thread"]==r["thread"] and ts-h["at"]<6*3600 for h in history):
            continue
        item=dict(r,kind="radar",received=ts,timed=1)
        if db.execute("""INSERT OR IGNORE INTO events(key,thread,kind,received,expires,timed,status,at)
             VALUES(:key,:thread,'radar',:received,:expires,1,'candidate',:received)""",item).rowcount:
            return item
    return None

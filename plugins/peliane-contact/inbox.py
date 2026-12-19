"""Outlook Inbox metadata only. No model, body, attachment or write API."""
import asyncio
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

TZ=ZoneInfo("Asia/Shanghai")
DAY=86400
VERSION="0.205.1"
FIELDS=["id","conversationId","receivedDateTime","isRead","importance","subject","toRecipients","from"]
ACTION=re.compile(r"提交|确认|答复|回复|填写|审批|审核|签署|上传|补交|报名|反馈|签字|处理|缴费|交付|回执|完成|报送|核对|补充|预约|交稿|"
                  r"\b(?:submit|confirm|respond|reply|sign|review|approve|complete|register|rsvp|action required)\b",re.I)
IGNORE=re.compile(r"退订|订阅|优惠|折扣|促销|营销|广告|快讯|周报汇总|自动回复|无需|无须|不用|已完成|已提交|已确认|已取消|已解决|"
                  r"验证码|动态码|密码|口令|加群|抽奖|限时抢|红包|unsubscribe|newsletter|promotion|discount|verification code|"
                  r"\bOTP\b|no action|cancelled|out of office|password|no.reply|do.not.reply",re.I)
DUE=re.compile(r"(?:今[天日]|明[天日]|本日|today|tomorrow|今晚|今早)|(?:(?P<year>20\d\d)[年/-])?(?P<mon>\d{1,2})[月/-](?P<day>\d{1,2})日?",re.I)
CLOCK=re.compile(r"(上午|下午|晚上|中午|傍晚)?\s*(?<!\d)([01]?\d|2[0-3])(?:[:：]([0-5]\d)|[点时](?:([0-5]?\d)分?|半)?|\s*(?:am|pm)\b)",re.I)
LIMIT=re.compile(r"截止|截至|最迟|之前|以前|当日|内完成|前|之内|不晚于|deadline|\bby\b|\bdue\b|before",re.I)


def hashed(text):
    return sha256(text.encode()).hexdigest()


def deadline(subject,received):
    dates=list(DUE.finditer(subject))
    clocks=list(CLOCK.finditer(subject))
    if len(dates)!=1 or len(clocks)>1 or not LIMIT.search(subject) or re.search(
            r"UTC|GMT|[A-Z]{1,2}[SD]T\b|美东|纽约|伦敦|延期至另行|下周",subject):
        return None
    current=datetime.fromtimestamp(received,TZ)
    m=dates[0]
    try:
        if m["day"]:
            target=current.replace(year=int(m["year"] or current.year),month=int(m["mon"]),day=int(m["day"]))
            if not m["year"] and current.month==12 and target.month==1:
                target=target.replace(year=current.year+1)
        else:
            target=current+timedelta(days=int(m[0].lower() in ("明天","明日","tomorrow")))
        hh,mm=23,59
        if clocks:
            t=clocks[0]
            hh,mm=int(t[2]),int(t[3] or t[4] or (30 if "半" in t[0] else 0))
            if (t[1] in ("下午","晚上","傍晚","中午") or t[0].lower().endswith("pm") or "今晚" in subject) and hh<12:
                hh+=12
            if t[0].lower().endswith("am") and hh==12:
                hh=0
        return target.replace(hour=hh,minute=mm,second=59,microsecond=0).timestamp()
    except ValueError:
        return None


def classify(m,account,now,vips=()):
    """Return only de-identified fields. Date without an hour is never displayed as 23:59."""
    if m.get("isRead") is not False:
        return None
    addresses={r.get("emailAddress",{}).get("address","").casefold() for r in (m.get("toRecipients") or [])}
    if account not in addresses:
        return None
    subject=m.get("subject") or ""
    sender=((m.get("from") or {}).get("emailAddress") or {}).get("address","").casefold()
    if not sender or IGNORE.search(subject+" "+sender):
        return None
    received=datetime.fromisoformat(m["receivedDateTime"]).timestamp()
    if received>now or now-received>=DAY*2:
        return None
    action=bool(ACTION.search(subject))
    due=deadline(subject,received)
    if due and (due<=now or due<=received):
        return None
    vip=hashed(sender) in vips
    if action and due and due-now<=DAY:
        kind="deadline"
    elif action and vip and not due and now-received<DAY:
        kind="priority"
    elif action or m.get("importance")=="high" or re.search("紧急|urgent",subject,re.I):
        kind="digest"
    else:
        return None
    key=hashed(account+"|"+m["id"])
    return dict(key=key,thread=hashed(account+"|"+(m.get("conversationId") or m["id"])),
                kind=kind,received=received,expires=due or received+DAY,
                timed=int(bool(due and CLOCK.search(subject))))


def iso(ts):
    return datetime.fromtimestamp(ts,timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")


async def pages(call,start,end):
    from urllib.parse import urlsplit,parse_qs
    q=dict(mailFolderId="inbox",top=40,select=FIELDS,orderby=["receivedDateTime desc"],
           filter="receivedDateTime ge "+iso(start)+" and receivedDateTime le "+iso(end))
    seen=set()
    for _ in range(50):
        data=await call("list-mail-folder-messages",q.copy())
        messages=data["value"]
        if not isinstance(messages,list):
            raise ValueError("shape")
        for m in messages:
            if ("body" in m or "bodyPreview" in m or not m.get("id")
                    or not isinstance(m.get("isRead"),bool)):
                raise ValueError("fields")
            yield m
        link=data.get("@odata.nextLink")
        if not link:
            return
        # Never dereference an URL supplied in message data.
        params=parse_qs(urlsplit(link).query)
        key="skiptoken" if "$skiptoken" in params else "skip"
        val=params["$"+key][0]
        if (key,val) in seen or not val:
            raise ValueError("repeated page")
        seen.add((key,val))
        q.pop("skip",None)
        q.pop("skiptoken",None)
        q[key]=int(val) if key=="skip" else val
    raise ValueError("page limit")


def binary():
    for entry in sorted(Path.home().glob(".npm/_npx/*/node_modules/@softeria/ms-365-mcp-server/dist/index.js")):
        pkg=json.loads((entry.parent.parent/"package.json").read_text())
        if pkg["name"]=="@softeria/ms-365-mcp-server" and pkg["version"]==VERSION:
            return entry
    raise ValueError("version")


async def scan(start,end,account_hash="",vips=(),projects=None):
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    server=StdioServerParameters(command="/opt/homebrew/bin/node",
        args=[str(binary()),"--preset","mail","--read-only"])
    with open(os.devnull,"w") as dev:
        async with stdio_client(server,errlog=dev) as (r,w),ClientSession(r,w) as session:
            if (await session.initialize()).server_info.version!=VERSION:
                raise ValueError("version")
            async def call(name,args):
                if name not in ("verify-login","list-accounts","list-mail-folder-messages"):
                    raise ValueError("method")
                res=await session.call_tool(name,args)
                if res.is_error:
                    raise ValueError("mail")
                return json.loads(res.content[0].text)
            login=await call("verify-login",{})
            addr=login["userData"]["userPrincipalName"].casefold()
            accounts=(await call("list-accounts",{}))["accounts"]
            if (not login["success"] or not addr or len(accounts)!=1 or
                accounts[0]["email"].casefold()!=addr or (account_hash and hashed(addr)!=account_hash)):
                raise ValueError("account")
            results={}
            async for m in pages(call,start,end):
                event=classify(m,addr,end,vips)
                if event and event["expires"]>end:
                    if projects:
                        from .radar import match
                        event["project"]=match(m.get("subject") or "",projects)
                    results[event["key"]]=event
            return hashed(addr),results


async def timed_scan(*args):
    return await asyncio.wait_for(scan(*args),timeout=35)

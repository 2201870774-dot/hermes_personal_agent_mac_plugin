"""Common contact policy. Native user reminders remain owned by Hermes."""
import json
from datetime import datetime
from . import pulse,sharing

PROFILES = ("日常搭档", "专注工作", "自然陪伴", "安静模式")
SWITCHES = {
    "mail": ("邮件提醒", "恢复邮件提醒", "关闭邮件提醒"),
    "radar": ("事务关联", "恢复事务关联", "关闭事务关联"),
    "Apple": ("Apple 日历", "恢复Apple日历", "关闭Apple日历"),
    "Outlook": ("Outlook 日历", "恢复Outlook日历", "关闭Outlook日历"),
    "social": ("问候与跟进总开关", "恢复问候", "关闭问候"),
    "greeting": ("日常问候与兴趣闲聊", "恢复日常问候", "关闭日常问候"),
    "follow": ("对话跟进", "恢复对话跟进", "关闭对话跟进"),
    "auto": ("自动提取新关注", "恢复自动关注", "关闭自动关注"),
    "creative": ("Flash 智能文案", "恢复智能文案", "关闭智能文案"),
    "regular": ("标准频率", "恢复联系频率", "少主动一点"),
}
DIRECT = {op: (key, op == yes) for key,(label,yes,no) in SWITCHES.items()
          for op in (yes,no) if key in ("greeting","follow") or op=="关闭问候"}
COMMANDS = set(DIRECT) | {"联系模式"+x for x in PROFILES} | {"解除今日静默","联系策略"}
UI = COMMANDS | {op for label,yes,no in SWITCHES.values() for op in (yes,no)} | {
    "今天别打扰我","暂停主动联系","恢复主动预演","只看截止邮件","恢复重点邮件"}
REASONS = dict(pulse.REASONS, timing="根据本人反馈避开这个时段", profile="当前联系模式限制此类消息", reminder="优先留给本人安排的提醒",
               scan_failed="邮件扫描异常，跳过邮件候选", mail="今天已有邮件或事务提醒",
               denied="平台拒绝", auth="授权异常", unknown="送达未知，暂停投递",
               unavailable="发送通道不可用", cancelled="发送前状态改变", no_candidate="无合适候选")


def reminders(home):
    # Only expose times. Never return identifiers, task descriptions or destinations.
    try:
        rows = json.loads((home/"cron/jobs.json").read_bytes())["jobs"]
        return sorted(datetime.fromisoformat(j["next_run_at"]).timestamp() for j in rows
                      if j.get("enabled", True) and j.get("next_run_at") and
                      (j.get("deliver") == "origin" and (j.get("origin") or {}).get("platform") == "onebot"
                       or str(j.get("deliver","")).split(":")[0] == "onebot"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def command(db, q):
    from .desk import setv, val
    if q == "联系策略":
        return "当前模式为" + val(db,"profile","日常搭档") + "。可发送「联系模式」加" + "、".join(PROFILES) + "。原生提醒独立。"
    if q in DIRECT:
        key, value = DIRECT[q]
    elif q == "解除今日静默":
        key, value = "muted", 0
    else:
        key, value = "profile", q[4:]
    setv(db,seq=val(db,"seq",0)+1,**{key:value})
    return "已设置「"+q+"」。投递模式及原生提醒不变。"


def panel(home,ts,action=""):
    from . import desk as d
    if action:
        if not sharing.accepts(action) and action not in UI and action not in {"取消关注"+k for k in pulse.RULES} and not any(
            action == op+k for k in d.TOPICS for op in ("可以聊","不再聊")):
            raise ValueError("unsupported")
        notice=d.control(home,action,ts)
    else:
        notice=""
    with d.connect(home) as db,db:
        db.execute("BEGIN")
        def get(k,default=None):
            return d.val(db,k,default)
        if not get("owner") or get("owner")!=d.transport.owner(home):
            raise PermissionError("binding")
        mode=d.mode(db,ts)
        start=d.local(ts).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
        counts=[0,0]
        history=[]
        ideas={x["thread"]:x for x in sharing.sources(home,db,ts)}
        for r in db.execute("""SELECT e.kind,e.thread,e.at,e.status,w.body,w.source,w.answered,r.id,r.vote,r.category
            FROM events e LEFT JOIN wording w USING(key) LEFT JOIN reactions r ON r.event=e.key
            WHERE e.status NOT IN ('candidate','pending','digest') ORDER BY e.at DESC"""):
            social=r["kind"]=="social"
            if r["status"] in d.COUNTS and (r["status"]=="preview")== (mode in ("preview","ready")):
                if r["at"] >= (ts-7*d.DAY if social else start):
                    counts[int(social)]+=1
            if len(history)<35:
                label=("对话跟进" if r["thread"] in pulse.RULES else "问候") if social else (
                    "日历与项目" if r["kind"]=="radar" else "邮件")
                share=r["thread"].startswith("share:")
                idea=ideas.get(r["thread"])
                history.append(dict(id=r["id"] if r["thread"]!="已撤回" else None,vote=r["vote"],
                                    refs=idea["refs"] if idea else [],time=d.stamp(r["at"]),kind=r["category"] or label,status=r["status"],
                                    body=(idea["body"] if idea else "来源已撤回、暂停或过期") if share else r["body"] or "",source="local" if share else r["source"],answered=bool(r["answered"])))
        jobs=reminders(home)
        checks=[dict(time=d.stamp(t),reason=REASONS.get(reason,"本轮未发送"))
                for t,reason in db.execute("SELECT at,reason FROM audit ORDER BY rowid DESC LIMIT 12")]
        return dict(mode=mode, notice=notice, sharing=sharing.suggest(home,db,ts),
            preferences=sharing.preferences(db,ts),
            extras=[dict(label=name,on=sharing.enabled(db,key),yes="恢复"+name,no="关闭"+name)
                    for key,name in sharing.OPTIONS.items()], profile=get("profile","日常搭档"), profiles=PROFILES,
            muted=get("muted",0)>ts, quiet=d.quiet(ts),summary=d.summary(db,ts),
            radar=d.radar.control(db,"事务状态",ts), counts=counts, regular=get("regular",True),
            jobs=None if jobs is None else [d.stamp(t) for t in jobs],
            deadline=get("deadline_only",False), topics={k:k in get("topics",[]) for k in d.TOPICS},
            focus=[dict(label=k,due=d.stamp(t)) for k,t in db.execute(
                "SELECT label,due FROM focus WHERE until>? ORDER BY due",(ts,)) if k in pulse.RULES],
            switches=[dict(label=label,on=get(key,key!="radar"),yes=yes,no=no)
                      for key,(label,yes,no) in SWITCHES.items()],
            checks=checks, history=history)

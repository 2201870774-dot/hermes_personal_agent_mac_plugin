"""Owner-scoped user model. References to existing records are resolved on demand."""
from contextlib import closing
from datetime import datetime
import json
import re
import sqlite3

from .core import TZ, day, digest, flag, setflag

DAY=86400


def notes(home,sc):
    """Only display the current local record. Never feed this view to a background model."""
    try:
        folder, = (home/"plugin-data").glob("agent-plugin-peliane-memory-*")
        main,guard=folder/"notes.db",folder/"withdrawals.db"
        if folder.is_symlink() or any(not f.is_file() or f.is_symlink() for f in (main,guard)):
            return []
        with closing(sqlite3.connect(main.as_uri()+"?mode=ro",uri=True,timeout=.2)) as db:
            db.execute("ATTACH DATABASE ? AS guard",(guard.as_uri()+"?mode=ro",))
            rows=db.execute("""SELECT id,kind,title,confirmed FROM notes n
                WHERE scope=? AND stage=0 AND kind IN ('偏好','置顶','待办')
                AND NOT EXISTS(SELECT 1 FROM guard.revoked r WHERE r.uid=n.uid)
                ORDER BY confirmed DESC LIMIT 20""",(sc,))
            return [dict(id=i,kind=k,title=t,date=day(at)) for i,k,t,at in rows]
    except (ValueError,OSError,sqlite3.Error,TypeError):
        return []


def relationship(db,sc,ts):
    from .experience import METHODS, trial
    rows=[]
    for task in METHODS:
        x=trial(db,sc,task,ts)
        if x:
            rows.append(dict(task=task,method=x["method"],refs=[x["first_id"],x["last_id"]],
                             until=day(x["until"])))
    return rows

SCHEMA="""
CREATE TABLE IF NOT EXISTS portrait_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT,axis TEXT,topic TEXT,value TEXT,
 at REAL,session TEXT,confirmed INTEGER);
CREATE INDEX IF NOT EXISTS portrait_scope ON portrait_events(scope,axis,topic,at);
CREATE TABLE IF NOT EXISTS portrait_reviews(
 scope TEXT,axis TEXT,topic TEXT,signature TEXT,decision TEXT,at REAL,
 PRIMARY KEY(scope,axis,topic));
CREATE TRIGGER IF NOT EXISTS portrait_forget AFTER DELETE ON portrait_events BEGIN
 DELETE FROM portrait_reviews WHERE scope=OLD.scope AND axis=OLD.axis AND topic=OLD.topic;
END;
CREATE TRIGGER IF NOT EXISTS portrait_change AFTER INSERT ON portrait_events BEGIN
 DELETE FROM portrait_reviews WHERE scope=NEW.scope AND axis=NEW.axis AND topic=NEW.topic;
END;
"""
VALUES={"兴趣":("感兴趣","不感兴趣"),"学习":("入门","进阶","熟练"),"目标":("了解","系统学习","实践","完成")}
TOPICS=("数学","物理","化学","生物","天文","航天","工程","编程","人工智能","机器人","能源",
        "材料","教育","历史","考古","哲学","文学","艺术","音乐","电影","阅读","散步","写作","英语","Python","数据分析")
TOPIC="("+"|".join(TOPICS)+")"
SET=re.compile(r"(?:设置|更正)画像[：:]\s*(兴趣|学习|目标)[· ]"+TOPIC+r"[=＝](\w{1,6})")
EDIT=re.compile(r"(确认画像|删除画像|撤回画像依据)#(\d{1,12})")
COMMANDS={"我的画像","她眼中的我","画像帮助","暂停画像","恢复画像","仅本地画像","恢复画像复核"}
HELP="可用「我的画像」「设置画像：兴趣·历史=感兴趣」「设置画像：学习·数学=入门」「设置画像：目标·编程=实践」「确认画像#编号」「删除画像#编号」「撤回画像依据#编号」「暂停画像」。领域有"+"、".join(TOPICS)+"。"


def accepts(q):
    return q in COMMANDS or q.startswith(("设置画像","更正画像","确认画像","删除画像","撤回画像依据"))


def paused(db):
    return bool(flag(db,"pause") or flag(db,"no_portrait"))


def expire(db,ts):
    db.execute("DELETE FROM portrait_events WHERE confirmed=0 AND at<?",(ts-90*DAY,))
    db.execute("DELETE FROM portrait_reviews WHERE at<?",(ts-30*DAY,))


def record(db,sc,axis,topic,value,ts,sid="",explicit=False):
    if topic not in TOPICS or value not in VALUES.get(axis,()):
        raise ValueError("unknown profile field")
    key=(sc,axis,topic)
    if explicit:
        db.execute("DELETE FROM portrait_events WHERE scope=? AND axis=? AND topic=?",key)
    else:
        if paused(db) or not sid:
            return
        prior=db.execute("""SELECT value,at,session FROM portrait_events WHERE scope=? AND axis=?
            AND topic=? ORDER BY id DESC LIMIT 1""",key).fetchone()
        if prior and prior[0]==value and day(prior[1])==day(ts) and prior[2]==digest(sid):
            return
    return db.execute("INSERT INTO portrait_events(scope,axis,topic,value,at,session,confirmed) VALUES(?,?,?,?,?,?,?)",
                      (*key,value,ts,digest(sid) if sid else "",int(explicit))).lastrowid


def cards(db,sc,ts):
    groups={}
    for r in db.execute("""SELECT * FROM portrait_events WHERE scope=? AND
            (confirmed=1 OR at>=?) ORDER BY id DESC""",(sc,ts-90*DAY)):
        if r["topic"] in TOPICS and r["value"] in VALUES.get(r["axis"],()):
            groups.setdefault((r["axis"],r["topic"]),[]).append(r)
    result=[]
    for (axis,topic),rows in groups.items():
        last=rows[0]
        dates={day(r["at"]) for r in rows}
        sessions={r["session"] for r in rows if r["session"]}
        conflict=len({r["value"] for r in rows})>1
        confirmed=any(r["confirmed"] for r in rows)
        status=("待核对" if conflict else "本人确认" if confirmed else
                "稳定偏好" if axis=="兴趣" and len(dates)>=3 and len(sessions)>=2 else
                "暂定判断" if len(dates)>=2 and len(sessions)>=2 else "待验证")
        sig=digest(str([r["id"] for r in rows]))
        review=db.execute("""SELECT decision FROM portrait_reviews WHERE scope=? AND axis=? AND topic=?
            AND signature=? AND at>=?""",(sc,axis,topic,sig,ts-30*DAY)).fetchone()
        decision=review[0] if review else ""
        result.append(dict(id=last["id"],axis=axis,topic=topic,value=last["value"],status=status,
            active=status in ("本人确认","稳定偏好") and (confirmed or decision!="建议核对") and not paused(db),
            signature=sig,review=decision,
            evidence=[dict(id=r["id"],date=day(r["at"]),value=r["value"],explicit=bool(r["confirmed"]),
                      expires="" if r["confirmed"] else day(r["at"]+90*DAY)) for r in rows]))
    return result


def command(db,sc,q,ts):
    if q in ("我的画像","她眼中的我"):
        rows=cards(db,sc,ts)
        styles = [x["method"] for x in relationship(db,sc,ts) if x["task"] == "闲聊"]
        voice = ("闲聊试调 · " + styles[0] + "，可查「反思依据」。" + chr(10)) if styles else ""
        return voice + ("画像已暂停。\n" if paused(db) else "")+("\n".join(
            f"#{x['id']} {x['axis']} · {x['topic']} · {x['value']}（{x['status']}，{len(x['evidence'])} 条依据）"
            for x in rows) or "本范围暂无领域画像。")+"\n查看完整依据请打开成长手记。可用「画像帮助」。"
    if q in ("暂停画像","恢复画像","仅本地画像","恢复画像复核"):
        setflag(db,"no_portrait" if q in ("暂停画像","恢复画像") else "portrait_local",
                "1" if q in ("暂停画像","仅本地画像") else "")
        setflag(db,"revision",str(ts))
        return "已设置「"+q+"」。保留成长总开关和其他模块设置。"
    m=SET.fullmatch(q)
    if m and m[3] in VALUES[m[1]]:
        i=record(db,sc,*m.groups(),ts,explicit=True)
        return f"已确认画像 #{i}，同领域同维度的旧依据已替换。"
    m=EDIT.fullmatch(q)
    if not m:
        return HELP
    op,i=m.groups()
    row=db.execute("SELECT * FROM portrait_events WHERE scope=? AND id=?",(sc,i)).fetchone()
    if not row:
        return "本范围没有此记录。"
    if op=="撤回画像依据":
        db.execute("DELETE FROM portrait_events WHERE id=?",(i,))
        return "已撤回单条依据并重算画像。"
    key=(sc,row["axis"],row["topic"])
    if not any(c["id"]==int(i) for c in cards(db,sc,ts)):
        return "该项已更新，请刷新后核对。"
    if op=="删除画像":
        db.execute("DELETE FROM portrait_events WHERE scope=? AND axis=? AND topic=?",key)
        return "已删除该画像项及全部关联依据。原聊天仍保留。"
    new=record(db,*key,row["value"],ts,explicit=True)
    return f"已确认当前值，替换旧依据，编号 #{new}。"


def review_packet(card):
    values=VALUES[card["axis"]]
    seq=card["evidence"][:12]
    # No topic, text, account, project, dates or globally stable identifiers.
    return {"类别":card["axis"],"取值序列":[values.index(x["value"]) for x in reversed(seq)],
            "不同日期数":len({x["date"] for x in seq}),"存在本人确认":any(x["explicit"] for x in seq),
            "规则冲突":card["status"]=="待核对"}


def review(home,ts,ask=None):
    from . import core,inquiry
    from typing import Literal
    from pydantic import ConfigDict, BaseModel
    class Decision(BaseModel):
        model_config=ConfigDict(strict=True,extra="forbid")
        decision: Literal["保留观察","建议核对"]

    def allowed(db):
        return not (paused(db) or flag(db,"reflect_local") or flag(db,"portrait_local")
                    or flag(db,"no_reflect")) and inquiry.binding(home,db)

    today=day(ts)
    with core.dbopen(home) as db:
        if not allowed(db):
            return
        options=[]
        for (sc,) in db.execute("SELECT DISTINCT scope FROM portrait_events"):
            for card in cards(db,sc,ts):
                if card["review"] or card["status"] in ("本人确认","待验证"):
                    continue
                options.append((card["status"]!="待核对",card["id"],sc,card))
        if not options or not inquiry.reserve(db,"portrait",today):
            return
        _,_,sc,card=min(options)
        origin=(flag(db,"revision"),flag(db,"owner"))
    prompt=("你只校验匿名分类序列是否前后冲突。相同整数代表相同选项。矛盾或仅单日有证据时"
            "返回建议核对，否则保留观察。只返回 JSON，唯一字段 decision。禁止生成用户事实。")
    counts=(0,0)
    try:
        obj,a,b=(ask or inquiry.flash)(home,prompt,review_packet(card))
        counts=(a,b)
        decision=Decision.model_validate(obj).decision
    except Exception:
        decision=None
    with core.dbopen(home) as db:
        valid=(allowed(db) and origin==(flag(db,"revision"),flag(db,"owner"))
               and any(c["signature"]==card["signature"] for c in cards(db,sc,ts)))
        status="discarded" if not valid else "ok" if decision else "failed"
        inquiry.finish(db,"portrait",today,status,counts)
        if valid:
            db.execute("INSERT OR REPLACE INTO portrait_reviews VALUES(?,?,?,?,?,?)",
                       (sc,card["axis"],card["topic"],card["signature"],decision or "本地规则",ts))

# Full matches only. No extraction from questions, quotes, assistant text or third parties.
STATEMENTS=(
    ("兴趣",re.compile("我(?:一直|最近|一向)?(喜欢|不喜欢)"+TOPIC)),
    ("兴趣",re.compile("我(?:一直|最近|现在)?对"+TOPIC+"(感兴趣|不感兴趣)")),
    ("学习",re.compile("我(?:的)?"+TOPIC+"(?:水平)?(?:是|处于)?(入门|进阶|熟练)(?:阶段)?")),
    ("学习",re.compile("我刚开始学(?:习)?"+TOPIC)),
    ("目标",re.compile("我(?:的长期目标是|计划|想要)(系统学习|实践|了解)"+TOPIC)),
)


def observe(db,sc,q,ts,sid):
    if paused(db):
        return
    for axis,pattern in STATEMENTS:
        m=pattern.fullmatch(q)
        if m:
            topic=next(v for v in m.groups() if v in TOPICS)
            value=next((v for v in m.groups() if v!=topic),"入门")
            value={"喜欢":"感兴趣","不喜欢":"不感兴趣"}.get(value,value)
            return record(db,sc,axis,topic,value,ts,sid)


def summary(db,sc,ts):
    # Relationships are reconstructed from live links; no secondary graph can drift.
    fields={}
    for c in cards(db,sc,ts):
        fields.setdefault(c["topic"],[]).append(c)
    return [dict(topic=k,items=v) for k,v in fields.items()]


def snapshot(home,db,sc,ts):
    return dict(groups=summary(db,sc,ts),notes=notes(home,sc),trials=relationship(db,sc,ts),
                paused=bool(flag(db,"no_portrait")),master=bool(flag(db,"pause")),
                local=bool(flag(db,"portrait_local")),reflectLocal=bool(flag(db,"reflect_local")),
                reviewPaused=bool(flag(db,"no_reflect")),topics=TOPICS,values=VALUES)


def conversation_hint(db, sc, text, ts):
    from .experience import voice_hint
    guidance = voice_hint(db, sc, ts)
    if not any(topic.casefold() in text.casefold() for topic in TOPICS):
        return guidance
    for card in cards(db, sc, ts):
        if (card["active"] and card["axis"] == "兴趣"
                and card["topic"].casefold() in text.casefold()):
            return guidance + ("对方对" + card["topic"] + "曾表示" + card["value"]
                               + "。由你判断这次是否相关，别据此猜测对方的心情或口吻。")
    return guidance


def hint(db,sc,q,ts):
    if paused(db) or len(q)>180 or not re.search(r"教我|讲解|怎么学|学习路线|讲讲|推荐|入门路线|介绍一下",q):
        return ""
    if re.search(r"这次|只要|先|别|不要|不用|不想|无需|忘记|忘掉|这回|朋友|他人|同学|假设|比如|如果|按|我是|从零|零基础|详细|简单|[「“\n]",q):
        return ""
    for group in summary(db,sc,ts):
        if group["topic"].casefold() not in q.casefold():
            continue
        active={c["axis"]:c["value"] for c in group["items"] if c["active"]}
        rules=[]
        if "学习" in active:
            rules.append({"入门":"解释关键术语，避免预设基础","进阶":"关注方法之间的联系",
                          "熟练":"侧重边界条件和例外"}[active["学习"]])
        if active.get("目标")=="实践":
            rules.append("可给一项小练习")
        if active.get("目标")=="系统学习":
            rules.append("可说明前置知识和后续路径")
        if active.get("兴趣")=="感兴趣" and "推荐" in q:
            rules.append("优先给同领域的延伸阅读")
        if rules:
            return "本轮可选建议，服从本人当轮要求及表达设置，不复述画像。"+"，".join(rules)+"。"
    return ""


def priority(db,ts):
    if paused(db):
        return {}
    return {c["topic"]:1 if c["value"]=="感兴趣" else -1 for c in cards(db,"personal",ts)
            if c["active"] and c["axis"]=="兴趣"}


def rank(topics,concept):
    hits=[v for k,v in topics.items() if k.casefold() in concept.casefold()]
    return min(hits,default=0)

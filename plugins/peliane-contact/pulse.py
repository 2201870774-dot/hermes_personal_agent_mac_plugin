"""Bounded owner follow-ups. Only fixed labels leave the local classifier."""
import re
import json
import httpx
from dotenv import dotenv_values
from .inbox import DAY,hashed

# label -> reason, activation phrase, safe fallback, earliest delay in hours
RULES={
 "课程开场":("实用",r"(?:开场|开头|导入|第一节课).{0,10}(?:难|没想好|没想清楚|纠结|没定|卡住)","第一节课的开场，试试先让大家猜一个结果，再一起找原因。你觉得这个方向合适吗？",18),
 "备课":("实用",r"备课|准备.{0,6}(?:新课|课件|课程|讲座)|做课件","备课时，有没有哪段你自己很喜欢，却还没想好怎么讲？",24),
 "演示":("风险",r"(?:准备|明天要|后天要).{0,6}(?:演示|答辩|汇报)","演示材料如果还在准备，可以顺手留一份离线副本，临场会从容些。",8),
 "出行":("风险",r"(?:打算|计划|准备|明天要|后天要).{0,6}(?:旅行|出差|坐飞机|出远门)","如果还没出发，可以把路上要用的凭证存一份离线副本。",8),
 "项目收尾":("实用",r"项目.{0,6}(?:收尾|验收|快做完)|准备.{0,4}(?:上线|发布版本)","项目收尾时，不妨挑一条最常用的流程，从头走一遍，看看有没有哪一步还费手。",18),
 "学习进度":("好奇",r"正在学|最近在学|开始学|自学","最近学的东西里，有没有哪个点忽然就想通了？",36),
 "忙碌":("关心",r"(?:最近|这几天|这周).{0,6}(?:加班|忙不过来|太忙|连轴转|忙得)","这几天节奏有缓一点吗？要是还忙着，这条不用回。",24),
 "读书":("好奇",r"在读|在看.{0,4}书|读小说|读书","最近读的书里，有没有哪句话让你多停了一会儿？",36),
 "音乐":("好奇",r"听歌|听音乐|单曲循环|听专辑","最近有没有一首歌，让你听完还想点回去？",24),
 "散步":("好奇",r"散步|逛公园","散步时，有没有发现一处平常总会错过的小风景？",24),
 "电影":("好奇",r"看电影|看了.{0,4}电影|看影片","最近看的电影里，哪个画面留在了你脑子里？",24)
}
TOPICS={"音乐","散步","电影","读书"}
COMMANDS={"查看关注","关注帮助","清空关注","关闭自动关注","恢复自动关注","少主动一点","恢复联系频率",
          "关闭智能文案","恢复智能文案","为什么没联系我"}
ACTION=re.compile(r"(持续关注|关注|取消关注|完成关注)[：: ]*("+"|".join(RULES)+")")
SENSITIVE=re.compile(r"隐私|保密|秘密|私事|医院|药|生病|诊断|病历|抑郁|伤害|住址|密码|验证码|银行|邮件|邮箱|电话|身份证|合同|薪资|机密|客户|不要记|不要提|不想聊|别记|别提|别问|别管|别跟进|不要跟进|不要提醒|暂时不用|假设|比如|例如|如果|模拟|测试|[0-9@#<>【】「」“”\n/]|https?",re.I)
REASONS={"busy":"当前有日程，暂缓跟进","quiet":"现在是静默时段","disabled":"问候和跟进已关闭","mail":"今天已有邮件或事务提醒",
         "waiting":"最近一轮对话可能还在等回复","recent":"刚有互动，或已经很久没有聊天",
         "budget":"最近的联系已达到频率限制","cooldown":"最近两次没有回应，先多留一点空间",
         "empty":"还没有到期的关注事项或合适的问候机会","ready":"预演已结束","off":"已停止主动联系",
         "preview":"最近一次候选已写入本机预演","sent":"最近一次已提交给 QQ","scan_failed":"最近一次巡检失败"}


def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS focus(label TEXT PRIMARY KEY,kind TEXT,created REAL,due REAL,until REAL,repeat INTEGER);
    CREATE TABLE IF NOT EXISTS wording(key TEXT PRIMARY KEY,body TEXT,source TEXT,answered INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS pulse_budget(day TEXT PRIMARY KEY);
    """)


def supported(text):
    return text in COMMANDS or ACTION.fullmatch(text) is not None


def drop(db,labels=None):
    from .desk import val,setv
    for label in labels if labels is not None else RULES:
        db.execute("DELETE FROM focus WHERE label=?",(label,))
        db.execute("""DELETE FROM wording WHERE key IN
            (SELECT key FROM events WHERE kind='social' AND thread=?)""",(label,))
        db.execute("UPDATE events SET thread='已撤回' WHERE kind='social' AND thread=?",(label,))
    db.execute("DELETE FROM reactions WHERE event IN (SELECT key FROM events WHERE thread='已撤回')")
    setv(db,seq=val(db,"seq",0)+1)


def track(db,label,ts,repeat=False):
    reason,_,_,hours=RULES[label]
    db.execute("INSERT OR REPLACE INTO focus VALUES(?,?,?,?,?,?)",
               (label,reason,ts,ts+hours*3600,ts+(30*DAY if repeat else (DAY if reason=="风险" else 5*DAY)),int(repeat)))


def command(db,text,ts):
    from .desk import val,setv,stamp,mode
    if text=="关注帮助":
        return ("可说「关注：备课」「持续关注：读书」「完成关注备课」「取消关注读书」「查看关注」"
                "「少主动一点」「关闭自动关注」「关闭智能文案」。允许的主题有"+"、".join(RULES)+"。")
    if text=="查看关注":
        rows=db.execute("SELECT * FROM focus WHERE until>? ORDER BY due",(ts,)).fetchall()
        return ("下一次可考虑跟进的时间，仍受静默、额度和推送开关限制。\n"+"\n".join(
            f"{r['kind']} · {r['label']} · {stamp(r['due'])} 起"+("（持续）" if r["repeat"] else "")
            for r in rows)) if rows else "暂无待跟进的关注事项。"
    if text=="为什么没联系我":
        state=mode(db,ts)
        reason=state if state in ("off","ready") else val(db,"why","empty")
        from .policy import REASONS
        return ("当前只在本机预演，不会发送。" if state=="preview" else "")+REASONS.get(reason,"请查看主动联系状态。")
    if text=="清空关注":
        drop(db)
        return "关注事项已清空，兴趣话题开关单独保留。"
    for pair,key in [(("关闭自动关注","恢复自动关注"),"auto"),(("少主动一点","恢复联系频率"),"regular"),
                     (("关闭智能文案","恢复智能文案"),"creative")]:
        if text in pair:
            setv(db,**{key:text==pair[1]},seq=val(db,"seq",0)+1)
            return "已设置「"+text+"」。正式推送开关未变。"
    m=ACTION.fullmatch(text)
    if m:
        action,label=m.groups()
        if label not in RULES:
            return "可用「关注帮助」查看支持的主题。没有添加记录。"
        if action in ("取消关注","完成关注"):
            drop(db,[label])
            return f"已停止跟进「{label}」。"
        if mode(db,ts) not in ("live","preview") or not val(db,"social"):
            return "当前未开放关注筛选。请先查看主动联系状态。"
        track(db,label,ts,action=="持续关注")
        return "已加入"+action+"「"+label+"」。到期只会评估是否合适，不保证定时发送。"


def observe(home,text,ts,qq):
    from .desk import connect,mode,val,setv,transport
    with connect(home) as db,db:
        db.execute("BEGIN IMMEDIATE")
        if val(db,"owner")!=transport.owner(home):
            return
        if len(text)<=90 and re.search(r"忘掉|忘记|别再提|不再提起|更正[：:]|纠正[：:]|别跟进|不要跟进|别再问",text):
            labels=[k for k in RULES if k in text or re.search(RULES[k][1],text)]
            if labels:
                drop(db,labels)
                setv(db,topics=[t for t in val(db,"topics",[]) if t not in labels])
            return
        if mode(db,ts) not in ("live","preview"):
            return
        setv(db,interacted=ts)
        if qq:
            db.execute("""UPDATE wording SET answered=1 WHERE key=(SELECT key FROM events
              WHERE kind='social' AND status='sent' AND at BETWEEN ? AND ? ORDER BY at DESC LIMIT 1)""",(ts-DAY,ts))
        if not val(db,"social") or len(text)>90 or SENSITIVE.search(text):
            return
        if re.search(r"已经.{0,8}(完成|结束|搞定|解决|取消|讲完)|不再|不用了|取消了|准备好了|搞定了|结束了|做完了|想好了",text):
            for label in RULES:
                if label in text or re.search(RULES[label][1],text):
                    db.execute("DELETE FROM focus WHERE label=?",(label,))
            return
        if not val(db,"follow",True) or not val(db,"auto",True) or not re.match(r"^(我|最近|这几天|这周|明天要|后天要|正在|准备|打算|计划)",text) or re.search(r"不想|没有要|不准备|不打算|[?？]|请你|帮我|你觉得|我朋友|我同事",text):
            return
        for label,(_,pattern,_,_) in RULES.items():
            if label in TOPICS and label not in val(db,"topics",[]):
                continue
            if label=="课程开场" and not re.search("课|讲座|教学",text):
                continue
            if re.search(pattern,text):
                if not db.execute("SELECT 1 FROM focus WHERE label=? AND until>?",(label,ts)).fetchone():
                    track(db,label,ts)
                    return {"context":f"本机已记下可跟进主题「{label}」，可用「取消关注{label}」撤回。不要承诺主动发送。"}
                return


def pick(db,ts,recent):
    rows=db.execute("""SELECT * FROM focus WHERE due<=? AND until>? ORDER BY
        CASE kind WHEN '风险' THEN 0 WHEN '实用' THEN 1 WHEN '关心' THEN 2 ELSE 3 END,due""",(ts,ts))
    return next((r["label"] for r in rows if r["label"] not in recent),None)


def consume(db,label,ts):
    db.execute("DELETE FROM focus WHERE label=? AND repeat=0",(label,))
    db.execute("UPDATE focus SET due=? WHERE label=?",(ts+14*DAY,label))


GREETINGS = {"早安", "晚上好", "午后"}


def draft(home,label,period):
    # No chat excerpts, private profile or arbitrary input. The only variable fields are enums.
    if label not in set(RULES)|GREETINGS or period not in ("早晨","白天","晚上"):
        raise ValueError("topic")
    kind=RULES[label][0] if label in RULES else "问候"
    key=dotenv_values(home/".env",interpolate=False).get("DEEPSEEK_API_KEY")
    if not key:
        raise ValueError("provider")
    system=("你是 Péliane，一位博学、体贴、有主见的长期搭档。写一条自然中文私聊，像熟悉的人随手发来的消息。"
          "仅按给定主题写一两句，最多六十字。可以偶尔俏皮，不说教，不索要回复，不自我介绍。"
          "第二项是写作动机，第三项才是话题。风险指替对方想到容易忽略的准备事项，例如演示前备份文件。实用或风险类给一个具体小建议，关心类温和留白，好奇类可以问一个有趣的小问题。"
          "你只知道主题，不知道用户有无课件、例题、行程或材料。不能说“那页”“那份”“你提过”等暗示已有具体信息的话。不虚构自己做过的事。不写时间数字、隐私、网址、引号、标题或行动承诺。只输出文案。")
    system += "像熟悉的搭档那样说话。标点、停顿和 emoji 由你根据意思和语气决定。不猜天气和作息。"
    with httpx.Client(timeout=9,trust_env=False,follow_redirects=False) as client:
        result=client.post("https://api.deepseek.com/chat/completions",
            headers={"Authorization":"Bearer "+key},
            json={"model":"deepseek-flash","max_tokens":140,"thinking":{"type":"disabled"},
                  "messages":[{"role":"system","content":system},{"role":"user","content":period+"，"+kind+"，"+label}]})
        result.raise_for_status()
        return result.json()["choices"][0]["message"]["content"].strip()


def valid(text, label=None):
    if not isinstance(text, str) or len(text) > 72:
        return False
    # Check the remaining words together, even when a symbol separates them.
    text = re.sub(r"[🌀-🫿☀-➿🇦-🇿️‍]", "", text)
    if label in GREETINGS and len(text) > 40:
        return False
    return bool(len(text.strip()) >= 6 and not text.rstrip().endswith("，") and
        re.fullmatch(r"[\u3400-\u9fff，。？！、…—～ ]+",text) and text.count("？")<=1 and
        not SENSITIVE.search(text) and not re.search("赶紧|必须|怎么不回|等你回|我帮你|我查|我发现|已经|刚刚|转账|联系我|提醒你|我会|我替你|加我|服用|吃药|你说过|提过|记得你|上次|前几天|之前|你那|昨天|明天|那[页道份篇张场节趟个本次段封位天家]|这[页道份篇张趟封位]|总算|终于|还在忙着",text))

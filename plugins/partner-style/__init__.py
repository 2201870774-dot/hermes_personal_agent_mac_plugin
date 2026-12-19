"""Conservative preference learning. Only fixed choices can be learned."""
from copy import deepcopy
from . import _tone
from hashlib import sha256
import re
import threading
import time

DAY = 86400
BASE = {
    "闲聊": {"详略": 1, "幽默": 1, "追问": 1, "句式": 0},
    "讲授": {"详略": 2, "幽默": 0, "追问": 1, "顺序": 0, "句式": 0},
    "项目": {"详略": 2, "幽默": 0, "追问": 0, "句式": 0},
}
WORDS = {
    "详略": ("只讲必要结论", "简短自然", "交代关键依据", "详细分步解释"),
    "幽默": ("不刻意开玩笑", "偶尔轻松一句", "适当多点幽默", "轻松活泼但看场合"),
    "追问": ("只在必要时提问", "偶尔问一个有关的问题", "适时追问一个细节", "多用互动问答"),
    "顺序": ("先举例", "先讲定义"),
    "句式": ("按内容安排长短句", "多用完整的短句，保留该讲的细节"),
}
# (dimension, relative step, explicit target). Full matches only.
RULES = [
    (r"(?:再|说|回答|回复)?(?:短点|短一点|简短点|简短一点|简洁点|简洁一点|精简点|精简一点|简短些|简洁些)|有点长|太长了|太啰嗦了", "详略",-1,1),
    (r"只(?:说|给|讲)结论", "详略",-1,0),
    (r"(?:再|说|讲)?(?:详细点|详细一点|详细些|展开点|展开讲)|太简略了|太短了", "详略",1,3),
    (r"(?:多|再多)开(?:点|些|一点)玩笑|幽默点|幽默一点|太严肃了", "幽默",1,2),
    (r"少开(?:点|些|一点)玩笑|别开玩笑|不要开玩笑|玩笑太多了", "幽默",-1,0),
    (r"少问(?:点|些|一点)|不要总是反问|别总反问|别老追问|追问太多了|别每次都追问", "追问",-1,0),
    (r"多问(?:点|些|一点)|多追问(?:点|些|一点)?|多互动", "追问",1,2),
    (r"先举(?:个)?例(?:子)?|先(?:说|给|讲)(?:个)?例子|例子优先", "顺序",-1,0),
    (r"先(?:说|讲|给)(?:出)?(?:定义|原理)|定义优先", "顺序",1,1),
    (r"(?:多用|多说|多写)(?:点|些|一点|一些)?短句|句子(?:再)?短(?:点|些|一点)|少用(?:长句|长难句)", "句式",1,1),
    (r"句子(?:可以|能)(?:再)?长(?:点|些|一点)|少用短句|按内容安排长短句", "句式",-1,0),
]
PREFIX = re.compile(r"(?P<when>以后|今后|往后|从现在起|这次|这回|本次)?[，,]?"
                    r"(?P<where>讲课|教学|讲题|讲授|聊天|闲聊|做项目|项目|编程|写代码)?"
                    r"(?:的时候|时)?(?:都)?(?:请)?(?P<what>.+)")
LOCK = threading.RLock()


def digest(s):
    return sha256(s.encode()).hexdigest()[:20]


def scene(text, previous="闲聊"):
    if re.search(r"没听懂|没懂|不太懂|没想通|没看懂|讲慢|再讲一遍|举个例子|换个讲法", text):
        return "讲授"
    if re.search(r"^(继续|我们继续|接着|上次|刚刚那|刚才那|还是那)",text) and not re.search("课程|项目|代码|讲解|函数",text):
        return previous
    if re.search(r"讲课|讲题|教我|讲解|讲透|推导|教学|课程|讲授|解释|怎么理解|为什么|什么是",text):
        return "讲授"
    if re.search(r"项目|编程|代码|脚本|函数|方案|调试|报错|架构|修复|实现|测试|bug|接口",text,re.I):
        return "项目"
    return "闲聊"


def parse(text, previous):
    if len(text)>55 or "\n" in text:
        return None
    m=PREFIX.fullmatch(text)
    if not m:
        return None
    for pattern,dim,step,value in RULES:
        if re.fullmatch(pattern,m["what"]):
            sc=scene(m["where"]) if m["where"] else previous
            if dim=="顺序":
                sc="讲授"
            mode = ("explicit" if m["when"] in ("以后","今后","往后","从现在起")
                    else "once" if m["when"] else "feedback")
            return mode,sc,dim,step,value


def describe(sc,dim,value):
    return {"项目":"做项目时","讲授":"讲解时","闲聊":"聊天时"}[sc]+"，"+WORDS[dim][value]


def cues(text, mode=None):
    """Transient response guidance only. No retrieval, scheduled task or inferred trait."""
    signals=[]
    if re.search(r"别再提|不要再提|不用记|不要记|别记|忘掉|忘了吧",text):
        return "尊重这次边界，不复述相关细节。区分停止引用和实际删除，不虚报存储操作。"
    if mode is None:
        mode = _tone.decide(text)
    if mode in _tone.HINTS:
        signals.append("仅本轮，结合原话和前文判断。"+_tone.HINTS[mode])
    if mode in ("task","listen","quiet","repair"):
        return "".join(signals)
    if mode!="external" and re.search(r"没听懂|没懂|没想通|没看懂|再讲一遍|换个讲法|不太懂|听不明白",text):
        signals.append("换个例子或视角，这次先讲透一个直觉。别猜对方原先怎么想，也别评价能力。")
    if re.search(r"上次|你记得|还记得|昨天.{0,8}说|接着|继续吧|接下来呢|做到哪",text):
        signals.append("先看本轮给出的记录。问旧事时只用已提供的历史检索，不用终端、文件或其他代理。若无可用工具或记录，直接说暂时无法确认，问一条线索。绝不输出模拟调用。已有依据时用上次确定的具体主题和目的接住停点，直接给出一个贴合主题的下一步成品或示例。不虚构新约定，不把示例当记忆。")
    return "".join(signals)


WORK_REQUEST = re.compile(r"帮我|请你|请写|写一|生成|拟一|整理|修改|分析|排查|解释|讲解|怎么做|怎么修|为什么|正式|公文|公告|报告|通知|合同|邮件|原样|逐字|代码块|只输出")
SOCIAL = {"thanks", "contrast", "quiet", "listen", "mixed", "care", "uncertain"}


def style(state, sc, override=None, text=""):
    if re.match(r"^(?:请)?(?:原样输出|原样返回|逐字照抄|逐字输出)", text):
        return "逐字符保留指定原文，包括末尾标点、全角半角、空格和换行。不要润色或添加说明。"
    mode = _tone.decide(text) if text else ""
    work = mode in ("task", "repair", "external") or bool(WORK_REQUEST.search(text))
    # Sharing a technical success is different from requesting a project update.
    if (not work and not mode and re.search(r"终于.{0,8}(?:好了|搞定|通过|完成|跑通|做完|过了|成功)|成功了", text)
            and not _tone.SETBACK.search(text) and not re.search(r"但|不过|可是|还要|接下来|下一步|[？?]", text)):
        mode = "thanks"
    social = not work and mode in SOCIAL
    if social:
        sc = "闲聊"
    values = BASE[sc] | state["values"][sc] | (override or {})
    if social and mode != "thanks":
        values.pop("详略", None)
    if mode in _tone.RESTRAINED or mode == "contrast" or (work and sc == "闲聊"):
        values.pop("幽默", None)
        values.pop("追问", None)
    guidance = "只写已知事实，缺失的安排留空或略去。" if re.search(r"通知|公告|公文|邮件", text) else ""
    preferences = []
    for key, value in values.items():
        if (sc == "闲聊" or key in ("幽默", "追问", "句式")) and value == BASE[sc][key] and key not in (override or {}):
            continue
        preferences.append(WORDS[key][value] + "。")
    return "".join(["以 SOUL.md 中的 Péliane 身份回答。", guidance, *preferences,
                    cues(text, mode), "当前要求和原样输出优先。不要复述设置。"])


def fresh():
    return dict(values=deepcopy(BASE),paused=False,trial=None,undo=[],log=[],votes=[],
                last_trial=None,recent={},seen=[])


def transition(st, text, sid, turn, now, master_pause=False):
    """Purely local, time injected for reproducible trial/expiry checks."""
    def notice(message):
        st["log"]=(st["log"]+[message])[-12:]
        return {"action":"block","message":message}

    def rollback(label):
        entry=st["undo"].pop()
        sc,dim,old=entry
        st["values"][sc][dim]=old
        st["trial"]=None
        st["votes"]=[]
        return notice(label+"，已恢复原来的习惯。"+describe(sc,dim,old)+"。")

    def change(sc,dim,value,trial):
        old=st["values"][sc].get(dim,BASE[sc][dim])
        st["undo"]=(st["undo"]+[[sc,dim,old]])[-12:]
        st["values"][sc][dim]=value
        st["votes"]=[]
        if trial:
            st["trial"]={"end":now+7*DAY, "scene":sc,"dim":dim}
            st["last_trial"]=now
            return notice("最近你提过几次，我想换个方式试七天。"+describe(sc,dim,value)+"。合适就告诉我“保留这次调整”，不合适随时说“改回去”。")
        return notice("我记住了。以后"+describe(sc,dim,value)+"。")

    if master_pause:
        st["votes"]=[]
        if st["trial"]:
            rollback("成长已暂停，结束试用")
    expired=bool(st["trial"] and now>=st["trial"]["end"])
    if expired:
        rollback("七天试用结束，没有收到保留指令")
    text=re.sub(r"^(?:[Pp][eé]liane)[,，、：:\s]+","",text.strip())
    utterance = text
    text=text.strip().rstrip("。！!？? ").replace(" ","")
    st["votes"]=[v for v in st["votes"] if 0 <= now-v[0] <= 14*DAY]
    key=digest(sid)
    tid=digest(sid+"|"+turn)
    if tid in st["seen"]:
        return {"context":style(st,scene(text),text=utterance)}
    st["seen"]=(st["seen"]+[tid])[-64:]
    if text in ("查看性格调整","查看表达偏好","查看性格设置","你最近改了哪些偏好") or (text=="你最近改了什么" and st["recent"].get(key)!="项目"):
        info=["偏好学习"+("已暂停" if st["paused"] else "已开启")]
        if master_pause: info.append("成长或偏好总开关已暂停，自动偏好学习暂不生效。")
        info += [sc+" · "+"，".join(WORDS[k][v] for k,v in (BASE[sc] | row).items())
                 for sc,row in st["values"].items()]
        if st["trial"]:
            info.append("试用中，剩余约 %d 小时"%((st["trial"]["end"]-now+3599)//3600))
        return {"action":"block","message":"\n".join(info+st["log"][-3:])}
    if text in ("暂停学习","暂停性格学习","恢复学习","恢复性格学习"):
        st["paused"]=text.startswith("暂停")
        st["votes"]=[]
        if st["paused"] and st["trial"]:
            rollback("暂停学习，结束试用")
        return notice("已暂停自动学习，明确设置仍可修改。" if st["paused"] else ("偏好开关已开启，成长总开关仍暂停。" if master_pause else "已恢复自动学习。"))
    if text in ("撤销上次性格调整","撤销这次调整","撤回上次性格调整") or (
            st["trial"] and text in ("不喜欢这次调整","改回去","还是原来好")):
        if expired:
            return {"action":"block","message":st["log"][-1]}
        return rollback("已经撤销") if st["undo"] else notice("目前没有可撤销的调整。")
    if text=="保留这次调整" or (st["trial"] and text in ("就保持这样","这次调整很好")):
        if not st["trial"]:
            return {"action":"block","message":"目前没有正在试用的调整。"}
        st["trial"]=None
        return notice("这次调整已经保留，仍可撤销。")
    parsed=parse(text,st["recent"].get(key,"闲聊"))
    if not parsed:
        sc=scene(text,st["recent"].get(key,"闲聊"))
        st["recent"].pop(key,None)
        st["recent"][key]=sc
        st["recent"]=dict(list(st["recent"].items())[-32:])
        return {"context":style(st,sc,text=utterance)}
    mode,sc,dim,step,target=parsed
    old=st["values"][sc].get(dim,BASE[sc][dim])
    if mode=="explicit":
        if st["trial"]:
            if st["trial"]["scene"]==sc and st["trial"]["dim"]==dim and target==old:
                st["trial"]=None
                return notice("已按你的明确要求保留"+describe(sc,dim,target)+"。")
            rollback("按明确设置结束之前的试用")
        st["votes"]=[]
        if st["values"][sc].get(dim,BASE[sc][dim])==target:
            return notice("好，我会继续这样做。"+describe(sc,dim,target)+"。")
        return change(sc,dim,target,False)
    if mode=="once":
        return {"context":style(st,sc,{dim:target})+"仅本轮生效。"}
    if st["trial"] and st["trial"]["scene"]==sc and st["trial"]["dim"]==dim:
        if (old-st["undo"][-1][2])*step<0:
            return rollback("收到反向反馈，结束试用")
    if not master_pause and not st["paused"] and not st["trial"]:
        st["votes"]=(st["votes"]+[[now,key,sc,dim,step]])[-60:]
        votes=[v for v in st["votes"] if v[2:4]==[sc,dim]]
        cool=st["last_trial"] is None or now-st["last_trial"]>=7*DAY
        if (cool and len(votes)>=3 and len({v[1] for v in votes})>=2 and
                all(v[4]==step for v in votes) and 0<=old+step<len(WORDS[dim])):
            return change(sc,dim,old+step,True)
    return {"context":style(st,sc,{dim:target})+"只调整本轮，未永久更改。"}


from ._owner import OwnerGate, message_body
from pathlib import Path
from contextlib import closing
import sqlite3


def growth_paused(ctx):
    folder = getattr(ctx.state, "data_dir", None)
    if not isinstance(folder, Path):
        return False
    path = folder.parent / "peliane-growth/growth.db"
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=0.2)) as db:
            flags = dict(db.execute("SELECT k,v FROM flags WHERE k IN ('pause','owner','no_style')"))
        return bool(flags.get("pause") or flags.get("no_style")) or flags.get("owner") != ctx.get_config("qq_owner_hash","")
    except sqlite3.Error:
        return True


def register(ctx):
    gate = OwnerGate(ctx)

    def before(session_id="", turn_id="", user_message="", platform="", parent_session_id="",
               sender_id="", **kwargs):
        if not gate.interactive(session_id, turn_id, parent_session_id, user_message):
            return
        receipt = gate.authorize(platform, sender_id, user_message, allow_gui=False)
        if not receipt:
            return
        if platform == "onebot":
            turn_id = receipt
            user_message = message_body(user_message, sender_id)
            if not user_message:
                return
        with LOCK:
            state=ctx.state.get("style_v1",None) or fresh()
            out=transition(state,user_message,session_id,turn_id,int(time.time()),growth_paused(ctx))
            ctx.state.set("style_v1",state)
            return out
    ctx.register_hook("pre_llm_call",before)

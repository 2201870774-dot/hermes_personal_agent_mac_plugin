"""Read-only, revocable social candidates and explicit, bounded delivery preferences."""
from contextlib import closing
from functools import lru_cache
import importlib.util
import json
import re
import sqlite3
import sys

from .inbox import DAY, hashed
from . import pulse

SCHEMA = """
CREATE TABLE IF NOT EXISTS reactions(
    id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT UNIQUE, category TEXT,
    vote TEXT DEFAULT '', changed REAL DEFAULT 0);
CREATE TRIGGER IF NOT EXISTS forget_reaction AFTER DELETE ON events BEGIN
    DELETE FROM reactions WHERE event=OLD.key;
END;
"""
OPTIONS = {"阅读":"阅读分享", "观点":"观点交流", "回顾":"共同经历回顾", "学习":"联系偏好学习"}
COMMANDS = {op+name:(key,op=="恢复") for key,name in OPTIONS.items() for op in ("关闭","恢复")}
VOTE = re.compile(r"(喜欢这类|少发这类|换个时段|撤销联系反馈|分享依据|展开分享)#(\d{1,10})")
LABELS = ("早晨","白天","晚上")


def enabled(db,key):
    from .desk import val
    return val(db,"share_"+key,key!="回顾")


@lru_cache(maxsize=2)
def growth(path):
    # Reuse the installed eligibility, trial and ownership checks without registering hooks.
    name=__package__+"._source_"+hashed(str(path))[:12]
    spec=importlib.util.spec_from_file_location(name,path/"__init__.py")
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
    return module


def sources(home,db,ts):
    from .desk import val
    path=home/"plugin-data/peliane-growth/growth.db"
    if not path.is_file() or path.is_symlink():
        return []
    try:
        g=growth(home/"plugins/peliane-growth")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.3)) as src:
            src.row_factory=sqlite3.Row
            src.execute("BEGIN")
            if (not g.inquiry.binding(home,src) or g.core.flag(src,"owner")!=val(db,"owner")
                    or g.core.flag(src,"pause")):
                return []
            return build(g,src,db,ts)
    except Exception:
        # A failed growth read must never stop an independent deadline reminder.
        return []


def build(g,src,db,ts):
    items=[]
    def add(kind,theme,body,refs,details=""):
        if len(body)>300 or not g.reading.study.safe(body):
            return
        token="share:"+hashed(json.dumps([kind,refs,body]))
        items.append(dict(kind=kind,body=body,refs=refs,thread=token,theme=hashed(theme),details=details))
    if enabled(db,"回顾") and not g.core.flag(src,"no_reflect"):
        for task in ("讲授", "项目"):
            trial=g.experience.trial(src,"personal",task,ts)
            if trial and trial["method"] in g.experience.METHODS[task]:
                method=trial["method"]
                add("回顾",task,"有两次"+task+"时，用到「"+method+"」后都收到了你的肯定。"
                    +"我还在试这种做法。下次你更想继续，还是换个方式？",
                    [trial["first_id"],trial["last_id"]])
    if g.core.flag(src,"no_read"):
        return items
    since=g.core.day(ts-6*DAY)
    texts=g.inquiry.candidates(src,ts)
    scores=dict(src.execute("SELECT id,score FROM reading"))
    books={b["id"]:b for b in texts if scores[b["id"]]>=0 and b["evidence"]}
    if enabled(db,"观点") and not g.core.flag(src,"no_goal"):
        for goal in src.execute("SELECT * FROM goals WHERE state!='本人叫停' ORDER BY id DESC"):
            v=src.execute("SELECT date,body FROM positions WHERE goal=? ORDER BY date DESC LIMIT 1",
                          (goal["id"],)).fetchone()
            if not v or v[0]<since or goal["seed"] not in books:
                continue
            ids={r[0] for r in src.execute("SELECT article FROM material WHERE goal=?",(goal["id"],))}
            pos=json.loads(v[1])
            refs=pos["support"]+pos["counter"]
            if not (len(set(refs))>=2 and set(refs)<=ids<=books.keys()):
                continue
            concept=books[goal["seed"]]["concept"]
            lead="有篇摘要给出了不同的结果。" if pos["counter"] else "几篇摘要提到了相近的结果。"
            details=[pos["why"],pos["confidence"]]
            for i in refs:
                role="对照" if i in pos["counter"] else "支持"
                details.append(f"{role} #{i} · "+books[i]["claim"]+" "+books[i]["limitation"])
            add("观点",concept,"关于"+concept+"，"+lead+"我暂时这样理解，"+pos["view"]+
                " 还需要核对这一点："+pos["missing"]+" 你会先看哪个条件？",refs,"\n".join(details))
    if enabled(db,"阅读"):
        for i,b in sorted(books.items(),key=lambda x:-scores[x[0]]):
            if b["day"]>=since:
                add("阅读",b["concept"],"最近读到一篇谈"+b["concept"]+"的摘要。"+b["claim"]+
                    " 我还想弄清楚，"+b["question"],[i],"摘要摘录 · "+b["evidence"]+"\n局限 · "+b["limitation"])
    if hasattr(g,"portrait"):
        topics=g.portrait.priority(src,ts)
        def order(item):
            if item["kind"]=="回顾":
                return 0
            return g.portrait.rank(topics,books[item["refs"][0]]["concept"])
        items.sort(key=order,reverse=True)
    return items


def period(ts):
    from .desk import local
    h=local(ts).hour
    return LABELS[0 if h<11 else 1 if h<18 else 2]


def preferences(db,ts):
    from .desk import local
    avoid,like,slots=set(),set(),set()
    days=set()
    if enabled(db,"学习"):
        rows=db.execute("""SELECT r.category,r.vote,e.at,r.changed FROM reactions r JOIN events e
            ON r.event=e.key WHERE r.changed>? AND e.status IN ('sent','preview')
            AND e.thread!='已撤回' ORDER BY r.changed DESC""",(ts-14*DAY,))
        for kind,vote,at,changed in rows:
            if vote=="换个时段" and changed>ts-7*DAY:
                slots.add(period(at))
            if vote=="少发这类":
                days.add(local(at).date())
            if kind not in avoid|like:
                if vote=="少发这类":
                    avoid.add(kind)
                if vote=="喜欢这类":
                    like.add(kind)
    return dict(avoid=sorted(avoid),like=sorted(like),slots=sorted(slots),low=len(days)>=2)


def suggest(home,db,ts):
    from .desk import val,mode
    if (mode(db,ts) not in ("preview","live") or not val(db,"social") or
            val(db,"profile") in ("专注工作","安静模式")):
        return None
    pref=preferences(db,ts)
    status="sent" if mode(db,ts)=="live" else "preview"
    themes={r[0] for r in db.execute("""SELECT source FROM wording JOIN events USING(key)
        WHERE status=? AND at>? AND source LIKE 'theme:%'""",(status,ts-14*DAY))}
    pool=[x for x in sources(home,db,ts) if x["kind"] not in pref["avoid"]
          and "theme:"+x["theme"] not in themes]
    return max(pool,key=lambda x:x["kind"] in pref["like"],default=None)


def current(home,db,ts,thread):
    return next((x for x in sources(home,db,ts) if x["thread"]==thread),None)


def describe(item):
    if not item:
        return "来源已撤回、暂停或过期。"
    if item["kind"]=="回顾":
        refs="【个人】反思依据 · "+"、".join("#"+str(i) for i in item["refs"])
    else:
        refs="、".join("阅读详情#"+str(i) for i in item["refs"])
    return item["body"]+"\n依据 · "+refs


def command(home,db,q,ts):
    from .desk import val,setv,stamp
    if q=="分享候选":
        item=suggest(home,db,ts)
        return describe(item) if item else "暂无符合条件的分享候选。"
    if q=="联系反馈":
        rows=db.execute("""SELECT r.id,r.category,r.vote,e.at FROM reactions r JOIN events e
            ON e.key=r.event WHERE e.status IN ('preview','sent') AND e.thread!='已撤回'
            ORDER BY e.at DESC LIMIT 10""")
        return "\n".join(f"#{i} {stamp(at)} · {kind} · {vote or '未反馈'}" for i,kind,vote,at in rows) or "暂无可反馈的社交记录。"
    if q in COMMANDS:
        key,on=COMMANDS[q]
        setv(db,**{"share_"+key:on})
    else:
        op,num=VOTE.fullmatch(q).groups()
        row=db.execute("""SELECT e.thread FROM reactions r JOIN events e ON r.event=e.key
            WHERE r.id=? AND e.status IN ('preview','sent') AND e.thread!='已撤回'""",(num,)).fetchone()
        if not row:
            return "没有这条有效社交记录。"
        if op in ("分享依据","展开分享"):
            item=current(home,db,ts,row[0])
            extra="\n"+item["details"] if item and item["details"] and op=="展开分享" else ""
            return describe(item)+extra
        db.execute("UPDATE reactions SET vote=?,changed=? WHERE id=?",
                   ("" if op=="撤销联系反馈" else op,ts,num))
    setv(db,seq=val(db,"seq",0)+1)
    return "已设置「"+q+"」。不改变正式投递开关。"


def accepts(q):
    return q in COMMANDS or q in ("分享候选","联系反馈") or bool(VOTE.fullmatch(q))

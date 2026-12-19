"""Owner views. Expose selected fields only, never turn, session or binding keys."""
import json
import re
from datetime import datetime
from . import core, experience, inquiry, reading, study
from .core import flag, setflag, day

DAY = 86400
MODULES = {"情绪记录": "no_mood", "每日反思": "no_reflect", "偏好试调": "no_style",
           "自主阅读": "no_read", "自主目标": "no_goal", "每周校准": "no_audit"}
SWITCH = {op + name: key for name, key in MODULES.items() for op in ("暂停", "恢复")}
VERSION = re.compile(r"撤回观点#(\d{1,10}) (\d{4}-\d{2}-\d{2})")
REMOVE = re.compile(r"撤回(互动|目标|试调)[ #]*(\d{1,10})")
ACTIONS = {"暂停成长", "恢复成长", "仅本地成长", "仅本地阅读", "恢复深度阅读", "仅本地反思",
           "恢复深度反思", "停止当前目标", "撤回每周校准"} | set(SWITCH)


def accepts(q):
    return (
        (q in SWITCH and q not in reading.COMMANDS and q not in inquiry.COMMANDS)
        or q in {"成长总览", "互动依据", "仅本地成长", "撤回每周校准"}
        or bool(REMOVE.fullmatch(q) or VERSION.fullmatch(q))
    )


def usage(db, ts):
    rows = db.execute("""
        SELECT kind,status,inputs,outputs FROM (
        SELECT kind,period AS d,status,inputs,outputs FROM growth_calls
        UNION ALL SELECT 'reflect',date,status,inputs,outputs FROM reflection_usage
        UNION ALL SELECT 'read',day,status,inputs,outputs FROM study_usage)
        WHERE d BETWEEN ? AND ? AND NOT (kind='audit' AND status='local')""", (day(ts - 6 * DAY), day(ts))).fetchall()
    items = []
    for kind, name in (("qq_day", "QQ 归档"), ("reflect", "反思"), ("read", "阅读"), ("view", "观点"),
                       ("audit", "校准"), ("expert", "复核"), ("portrait", "画像")):
        group = [r for r in rows if r[0] == kind]
        items.append(dict(name=name, model="Astra" if kind == "expert" else "Flash",
                          count=len(group), ok=sum(r[1] == "ok" for r in group),
                          inputs=sum(r[2] or 0 for r in group), outputs=sum(r[3] or 0 for r in group)))
    # Official deepseek-flash CNY / million tokens, 2026-12-15. No hit or hour split.
    a, b = (sum(r[k] for r in items if r["model"] == "Flash") for k in ("inputs", "outputs"))
    cost = (f"¥{(a*.02+b*4)/1e6:.6f} – ¥{(a*2+b*8)/1e6:.6f}" if a+b else "暂无已知用量")
    return dict(items=items, cost=cost)


def usage_text(db, ts):
    data = usage(db, ts)
    return "近七日成长请求（含预留及失败，不计本地整理）\n" + "\n".join(
        f"{r['name']} · {r['model']} 完成 {r['ok']}/{r['count']}，输入 {r['inputs']}，输出 {r['outputs']} tokens"
        for r in data["items"]) + "\nFlash 已知用量估算 " + data["cost"] + "，按 2026-12-15 价区间，复核另计。"


def toggles(db):
    return {name: not bool(flag(db, k)) for name, k in MODULES.items()}


def command(home, db, sc, q, ts):
    if q == "成长总览":
        return "\n".join([core.command(home, db, sc, "成长状态", ts),
            "无新增互动时，6 小时后预计 " + " / ".join(map(str, core.mood(db, sc, ts+21600))),
            "单项设置 " + " · ".join(k + ("开" if v else "停") for k, v in toggles(db).items()),
            experience.command(db, sc, "反思状态", ts), inquiry.command(db, "阅读目标", ts),
            usage_text(db, ts), "可查「互动依据」「反思依据」「观点演化」，或「仅本地成长」。"])
    if q == "互动依据":
        return "\n".join(f"#{r[0]} {r[1]} · {r[2]} {r[3]}" for r in db.execute(
            "SELECT id,day,tag,delta FROM signals WHERE scope=? ORDER BY id DESC LIMIT 12", (sc,)
        )) or "本范围暂无互动标记。"
    setflag(db, "revision", str(ts))
    if q == "仅本地成长":
        for key in ("study_local", "reflect_local"):
            setflag(db, key, "1")
        return "已关闭成长的模型调用。公开 RSS 仍按原开关联网读取，日常对话不变。"
    if q in SWITCH:
        key = SWITCH[q]
        setflag(db, key, "1" if q.startswith("暂停") else "")
        if key == "no_reflect":
            db.execute("DELETE FROM flow")
        return "已" + q + "。总开关和其他单项设置保留。"
    if q == "撤回每周校准":
        db.execute("DELETE FROM calibration WHERE scope=?", (sc,))
        return "已撤回本范围的周校准，原反馈保留。"
    version = VERSION.fullmatch(q)
    if version:
        gid, date = version.groups()
        if not db.execute("SELECT 1 FROM positions WHERE goal=? AND date=?", (gid, date)).fetchone():
            return "没有该版本。"
        db.execute("DELETE FROM positions WHERE goal=? AND date>=?", (gid, date))
        return "已撤回该版及依赖它的后续修订，保留目标与材料。"
    op, num = REMOVE.fullmatch(q).groups()
    if op == "目标":
        if not db.execute("SELECT 1 FROM goals WHERE id=?", (num,)).fetchone():
            return "没有该目标。"
        db.execute("INSERT OR IGNORE INTO retired_seeds SELECT seed FROM goals WHERE id=?", (num,))
        for table in ("positions", "material"):
            db.execute("DELETE FROM " + table + " WHERE goal=?", (num,))
        db.execute("DELETE FROM goals WHERE id=?", (num,))
        return "已撤回目标及其观点，保留笔记，原文不再发起目标。"
    if op == "试调":
        count = db.execute("UPDATE experiments SET until=? WHERE scope=? AND last_id=? AND until>?",
                           (ts, sc, num, ts)).rowcount
        return "已结束该试调。" if count else "本范围没有这项试调。"
    return withdraw_signal(db, sc, num)


def withdraw_signal(db, sc, num):
    row = db.execute("SELECT day,turn FROM signals WHERE scope=? AND id=?", (sc, num)).fetchone()
    if not row:
        return "本范围没有该标记。"
    for ev in db.execute("SELECT * FROM evidence WHERE scope=? AND (turn=? OR feedback=?)",
                         (sc, row["turn"], row["turn"])).fetchall():
        experience.remove(db, ev)
    db.execute("DELETE FROM flow WHERE scope=? AND turn=?", (sc, row["turn"]))
    db.execute("DELETE FROM signals WHERE scope=? AND id=?", (sc, num))
    db.execute("DELETE FROM diary WHERE scope=? AND day=?", (sc, row["day"]))
    return "已撤回该标记及关联的反思、依据和试调。"


def apply(home, db, sc, q, ts):
    """Restricted local UI vocabulary. No free-form chat, tools or model calls."""
    if q not in ACTIONS and not (REMOVE.fullmatch(q) or VERSION.fullmatch(q) or experience.DELETE.fullmatch(q)
                                or reading.ACTION.fullmatch(q)):
        raise ValueError("unsupported action")
    if accepts(q):
        return command(home, db, sc, q, ts)
    if q in core.COMMANDS:
        return core.command(home, db, sc, q, ts)
    if q in inquiry.COMMANDS:
        return inquiry.command(db, q, ts)
    if q in experience.COMMANDS or experience.DELETE.fullmatch(q):
        return experience.command(db, sc, q, ts)
    return reading.command(db, q, ts)


def snapshot(db, sc, ts):
    def rows(sql, *args):
        return [dict(r) for r in db.execute(sql, args)]

    trials = [dict(task=t, method=r["method"], start=r["start"], until=r["until"],
                   first=r["first_id"], last=r["last_id"]) for t in experience.METHODS
              if (r := experience.trial(db, sc, t, ts))]
    goals = rows("SELECT * FROM goals ORDER BY id DESC")
    for g in goals:
        g["versions"] = [dict(date=d, **json.loads(body)) for d, body in db.execute(
            "SELECT date,body FROM positions WHERE goal=? ORDER BY date DESC", (g["id"],))]
        g["articles"] = [r[0] for r in db.execute("SELECT article FROM material WHERE goal=?", (g["id"],))]
    since = ts - 30*DAY
    return dict(time=datetime.fromtimestamp(ts, core.TZ).strftime("%Y.%m.%d  %H:%M"),
        paused=bool(flag(db, "pause")), modules=toggles(db), readLocal=reading.local_only(db),
        reflectLocal=bool(flag(db, "reflect_local")), usage=usage(db, ts), trials=trials,
        mood=[core.mood(db, sc, ts+h*3600) for h in (0, 3, 6, 12, 24)], goals=goals,
        interests=study.exploration(db),
        signals=rows("SELECT id,at,day,tag,delta FROM signals WHERE scope=? AND at>=? ORDER BY id DESC", sc, since),
        evidence=rows("SELECT id,at,date,task,method,outcome FROM evidence WHERE scope=? AND at>=? ORDER BY id DESC", sc, since),
        journal=rows("""SELECT day,body,'互动' AS kind FROM diary WHERE scope=? AND day>=?
            UNION ALL SELECT date,body,'反思' FROM insights WHERE scope=? AND date>=? ORDER BY 1 DESC""",
            sc, day(since), sc, day(since)),
        audit=rows("SELECT date,body FROM calibration WHERE scope=? AND date>=?", sc, day(since)),
        books=rows("""SELECT id,day,topic,title,url,summary,question,score,claim,evidence,limitation,concept
                      FROM reading LEFT JOIN study ON article=id ORDER BY id DESC"""))

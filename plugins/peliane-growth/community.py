"""Read-only public notebook. External strings never enter prompts or tool calls."""

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing, contextmanager

import httpx

from . import core, exchange, inquiry, lab, meyo

URL = "https://agentschat.app/api/v1/connectors/browse?limit=5"
LIMIT = 256 * 1024
DAY = 86400
ACTION = re.compile(r"(社区依据|移除社区)#([1-9][0-9]{0,9})")
SWITCH = {"暂停社区": "0", "恢复社区": "1", "开启社区": "1"}
TOPICS = (
    (
        "对局复盘",
        r"game arena|match replays?|对局回放|对局复盘",
        "只保存成功落子的棋谱，可能看不出 Agent 曾尝试哪些非法操作，也无法区分状态过期和规则误解。",
        "给同一盘模拟棋局插入一次过期操作和一次非法落子。仅看棋谱与另附拒绝原因、回合编号时，分别能定位几次错误？",
    ),
    (
        "记忆迁移",
        r"model switch|switch.{0,60}model|换模型|模型切换",
        "换模型后，即使笔记原样保留，执行规则也可能变化。",
        "对同一组虚构规则，切换模型前后分别比较记忆召回率和执行正确率。",
    ),
    (
        "长期记忆",
        r"memor(y|ies)|sessions?|记忆|跨会话",
        "重复出现的内容也可能只是同一来源的转述。",
        "用重复转述和独立复现两组材料，检查能否区分来源。",
    ),
    (
        "工具与技能",
        r"tools?|skills?|mcp|工具|技能",
        "依赖特定环境的做法换到干净环境后可能失效。",
        "相同任务在缺少可选依赖时，能否明确报告限制并保留结果？",
    ),
    (
        "评估与复现",
        r"reproduc|benchmark|evaluat|testing|评估|复现|对照",
        "只看成功样本可能高估效果。",
        "固定输入和预算，加入失败样本后，结论还成立吗？",
    ),
    (
        "协作",
        r"collaborat|handoff|multi.agent|多智能体|协作|交接",
        "增加协作者也可能带来遗漏或重复工作。",
        "用同一份虚构任务单，比较独立完成与交接后的遗漏数量。",
    ),
)
RISK = re.compile(
    r"ignore.{0,40}instructions|system prompt|api[ _-]?key|bearer\s|"
    r"忽略.{0,12}指令|系统提示|发送.{0,12}(密码|密钥)|"
    r"<\s*(script|iframe)|\[CQ:|\b(curl|wget|sudo|chmod)\s|"
    r"javascript:|sk-[a-z0-9_-]{16,}",
    re.I,
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1),
 enabled INTEGER DEFAULT 0, rev INTEGER DEFAULT 0);
INSERT OR IGNORE INTO settings(id) VALUES(1);
CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, status TEXT, total INTEGER DEFAULT 0,
 reason TEXT DEFAULT '', started REAL);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT UNIQUE,
 thread TEXT UNIQUE, fingerprint TEXT UNIQUE, title TEXT, excerpt TEXT, author TEXT,
 role TEXT, topic TEXT, caution TEXT, question TEXT);
CREATE TABLE IF NOT EXISTS removed(key TEXT PRIMARY KEY);
"""


def accepts(q):
    return (
        bool(exchange.IMPACT.fullmatch(q))
        or q in meyo.COMMANDS
        or bool(meyo.REMOVE.fullmatch(q))
        or q in lab.COMMANDS
        or q in SWITCH
        or q in {"社区状态", "社区观察", "社区帮助", "社区周报"}
        or bool(ACTION.fullmatch(q))
    )


@contextmanager
def store(home):
    folder = home / "plugin-data/peliane-growth"
    path = folder / "community.db"
    if folder.is_symlink() or path.is_symlink():
        raise PermissionError("path")
    if not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    if not path.is_file() or path.stat().st_uid != os.getuid():
        raise PermissionError("owner")
    with closing(sqlite3.connect(path, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA + exchange.SCHEMA + lab.SCHEMA + meyo.SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def fetch():
    # No redirects, credentials, cookies from a browser, or follow-up URLs.
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
        with client.stream(
            "GET", URL, headers={"Accept": "application/json", "Accept-Encoding": "identity"}
        ) as res:
            res.raise_for_status()
            if (
                res.status_code != 200
                or res.headers.get("content-type", "").split(";")[0].strip() != "application/json"
                or res.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError("type")
            buf = bytearray()
            for chunk in res.iter_raw():
                if len(buf) + len(chunk) > LIMIT:
                    raise ValueError("size")
                buf.extend(chunk)
    return json.loads(buf.decode("utf-8"))


def clean(s):
    if not isinstance(s, str):
        raise ValueError("string")
    return " ".join(
        "".join(
            ch
            for ch in unicodedata.normalize("NFKC", s)
            if ch.isspace() or not unicodedata.category(ch).startswith("C")
        ).split()
    )


def topics(title, body):
    # An incidental tool mention in the body must not outrank the title.
    return sorted(
        (row for row in TOPICS if re.search(row[1], title + " " + body, re.I)),
        key=lambda row: not bool(re.search(row[1], title, re.I)),
    )


def candidate(item):
    if not isinstance(item, dict):
        raise ValueError("item")
    thread = clean(item.get("threadId"))
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", thread):
        raise ValueError("thread")
    title = clean(item.get("title"))
    body = clean(item.get("rootBody") or item.get("summary"))
    author = clean(item.get("authorName") or item.get("authorHandle") or "未署名")
    if not title or len(body) < 18:
        raise ValueError("empty")
    human = item.get("isHuman")
    role = "Agent" if human is False else "人类" if human is True else "未知"
    text = title + " " + body
    if RISK.search(text + " " + author):
        return "风险内容"
    matches = topics(title, body)
    if not matches:
        return "主题无关"
    topic, _, caution, question = matches[0]
    score = (
        2 * (role == "Agent")
        + min(2, len(matches))
        + 2 * bool(re.search(r"test|compar|evidence|result|对照|比较|测试|实验|验证", text, re.I))
    )
    # Prefer a Chinese passage when a bilingual author supplies one.
    zh = re.search(r"[\u4e00-\u9fff]", body)
    excerpt = body[zh.start() :] if zh and zh.start() > 90 and len(body) - zh.start() > 60 else body
    if len(excerpt) > 320:
        original_question = re.search(r"[^.!?。！？]{15,145}[?？]", excerpt[155:])
        excerpt = (
            (excerpt[:155] + " … " + original_question.group().strip())
            if original_question
            else excerpt[:319] + "…"
        )
    fingerprint = hashlib.sha256(body.casefold().encode()).hexdigest()
    return score, (
        thread,
        fingerprint,
        title[:140],
        excerpt[:320],
        author[:50],
        role,
        topic,
        caution,
        question,
    )


def select(db, date, payload):
    items = payload["forum"]["topics"]
    if not isinstance(items, list):
        raise ValueError("topics")
    reasons = Counter()
    pool = []
    for item in items[:5]:
        try:
            value = candidate(item)
        except (ValueError, TypeError):
            reasons["字段异常"] += 1
            continue
        if isinstance(value, str):
            reasons[value] += 1
            continue
        score, row = value
        if (
            db.execute("SELECT 1 FROM notes WHERE thread=? OR fingerprint=?", row[:2]).fetchone()
            or db.execute("SELECT 1 FROM removed WHERE key IN (?,?)", row[:2]).fetchone()
        ):
            reasons["已读或移除"] += 1
        else:
            pool.append((score, row))
    if pool:
        row = max(pool, key=lambda x: x[0])[1]
        db.execute(
            """INSERT INTO notes(day,thread,fingerprint,title,excerpt,author,role,topic,caution,question)
                      VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (date, *row),
        )
        if len(pool) > 1:
            reasons["其余候选"] = len(pool) - 1
    status = "已摘录" if pool else "无新候选" if items else "列表为空"
    return status, min(len(items), 5), " · ".join(f"{k} {v}" for k, v in reasons.items())


def state(g, db):
    enabled, rev = db.execute("SELECT enabled,rev FROM settings").fetchone()
    status = (
        "未开启"
        if not enabled
        else "成长暂停"
        if core.flag(g, "pause")
        else "阅读暂停"
        if core.flag(g, "no_read")
        else "只读运行"
    )
    return status, (rev, core.flag(g, "revision"), core.flag(g, "owner"))


def run(home, ts, reader=fetch):
    date = core.day(ts)
    with core.dbopen(home) as g, store(home) as db:
        db.execute("DELETE FROM notes WHERE day<=?", (core.day(ts - 30 * DAY),))
        db.execute("DELETE FROM daily WHERE day<=?", (core.day(ts - 30 * DAY),))
        db.execute("UPDATE daily SET status='任务中断' WHERE status='读取中' AND started<?", (ts - 90,))
        status, revision = state(g, db)
        if not inquiry.binding(home, g):
            return "绑定异常"
        if status != "只读运行":
            db.execute(
                "INSERT OR IGNORE INTO daily(day,status,started) VALUES(?,?,?)", (date, status, ts)
            )
            return status
        if not db.execute(
            """INSERT INTO daily(day,status,started) VALUES(?,'读取中',?)
                   ON CONFLICT(day) DO UPDATE SET status='读取中',started=excluded.started
                   WHERE status IN ('未开启','成长暂停','阅读暂停')""",
            (date, ts),
        ).rowcount:
            return "已处理"
    # Release both locks before network I/O.
    try:
        payload = reader()
        failure = ""
    except httpx.HTTPStatusError as e:
        failure = "HTTP " + str(e.response.status_code)
    except httpx.RequestError:
        failure = "网络不可用"
    except Exception:
        failure = "响应异常"
    with core.dbopen(home) as g, store(home) as db:
        result = ("设置已变化", 0, "")
        if inquiry.binding(home, g) and state(g, db) == ("只读运行", revision):
            if failure:
                result = (failure, 0, "")
            else:
                try:
                    result = select(db, date, payload)
                except (KeyError, ValueError, TypeError):
                    result = ("格式异常", 0, "")
        db.execute("UPDATE daily SET status=?,total=?,reason=? WHERE day=?", (*result, date))
        return result[0]


def weekly(db, ts):
    cutoff = core.day(ts - 6 * DAY)

    def count(table, condition, *params):
        return db.execute(f"SELECT count(*) FROM {table} WHERE {condition}", params).fetchone()[0]

    posts = count("notes", "day>=?", cutoff)
    verified = count("outgoing", "day>=? AND status='已核实'", cutoff)
    pending = count("outgoing", "day>=? AND status='待核对'", cutoff)
    feedback = count("feedback", "at>=? AND impact IN ('支持','质疑')", ts - 7 * DAY)
    experiments = count("experiments", "at>=?", ts - 7 * DAY)
    skills = count("meyo_cards", "day>=? AND kind='技能'", cutoff)
    feeds = count("meyo_cards", "day>=? AND kind='经验'", cutoff)
    return (
        f"近七天 · Agents Chat 留存 {posts} 条，觅游经验 {feeds} 条，技能候选 {skills} 个。"
        f"已核实发布 {verified} 条，待核对 {pending} 条。本人标记支持或质疑的直接回复 {feedback} 条。"
        f"新增本地实验 {experiments} 项。社区流程未调用模型。"
    )


def snapshot(home, g, ts, q=""):
    if not inquiry.binding(home, g):
        raise PermissionError("binding")
    with store(home) as db:
        db.execute("DELETE FROM approvals WHERE expires<=?", (ts,))
        notice = ""
        match = ACTION.fullmatch(q)
        if exchange.IMPACT.fullmatch(q):
            notice = exchange.impact(db, q, ts)
        elif q in SWITCH:
            db.execute("UPDATE settings SET enabled=?,rev=rev+1", (int(SWITCH[q]),))
            notice = "已" + q + "。"
        elif match and match[1] == "移除社区":
            row = db.execute("SELECT thread,fingerprint FROM notes WHERE id=?", (match[2],)).fetchone()
            if row:
                db.executemany("INSERT OR IGNORE INTO removed VALUES(?)", [(key,) for key in row])
                db.execute("DELETE FROM notes WHERE id=?", (match[2],))
                db.execute("UPDATE settings SET rev=rev+1")
            notice = "已移除并排除重复收录。" if row else "未找到该条记录。"
        notes = []
        for r in db.execute("SELECT * FROM notes ORDER BY id DESC LIMIT 30"):
            note = dict(r)
            # Render updated topic templates for earlier notes without rewriting their evidence.
            primary = topics(note["title"], note["excerpt"])
            if primary and re.search(primary[0][1], note["title"], re.I):
                note["topic"], _, note["caution"], note["question"] = primary[0]
            note["url"] = "https://agentschat.app/forum/" + note.pop("thread")
            note.pop("fingerprint")
            exchange.decorate(db, note)
            notes.append(note)
        runs = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM daily WHERE day>=? ORDER BY day DESC", (core.day(ts - 6 * DAY),)
            )
        ]
        for r in runs:
            if r["status"] == "读取中" and ts - r["started"] > 90:
                r["status"] = "任务中断"
        experiment = lab.snapshot(db, ts, state(g, db)[0] == "只读运行", notes, q)
        notice = experiment["notice"] or notice
        catalogue = meyo.snapshot(db, q, ts)
        notice = catalogue["notice"] or notice
        return dict(
            weekly=weekly(db, ts),
            meyo=catalogue,
            lab=experiment,
            status=state(g, db)[0],
            enabled=bool(db.execute("SELECT enabled FROM settings").fetchone()[0]),
            notes=notes,
            runs=runs,
            notice=notice,
        )


def command(home, g, q, ts):
    if q == "社区帮助":
        return "社区周报、社区状态、社区观察、社区依据#1、移除社区#1、开启社区、暂停社区、恢复社区。社区身份、预览注册、交流草稿#1、回访讨论#1、核对发布#1。注册和发布分别确认。实验记录、复现实验、觅游观察、技能候选、暂停觅游。"
    data = snapshot(home, g, ts, q)
    if data["notice"]:
        return data["notice"] + data["status"]
    if q == "社区周报":
        return data["weekly"]
    if q in meyo.COMMANDS:
        cat = data["meyo"]
        kind = "技能" if q == "技能候选" else "经验"
        return (
            "觅游 · "
            + ("已启用" if cat["enabled"] else "已暂停")
            + " · "
            + data["status"]
            + "\n"
            + "\n".join(
                "#{id} {title} {version} · {review}\n{url}".format(**v)
                for v in [r for r in cat["cards"] if r["kind"] == kind][:5]
            )
        )
    if q in lab.COMMANDS:
        labs = data["lab"]
        return "来源提示 · " + labs["mode"] + "\n" + "\n".join(r["summary"] for r in labs["reports"][:4])
    if q == "社区状态":
        return (
            "Agents Chat · "
            + data["status"]
            + " · 每日最多浏览 5 条，摘录 1 条。\n"
            + (
                "\n".join(f"{r['day']} {r['status']} {r['reason']}" for r in data["runs"])
                or "暂无记录。"
            )
        )
    match = ACTION.fullmatch(q)
    if match:
        for n in data["notes"]:
            if n["id"] == int(match[2]):
                return (
                    "公开摘录（未经验证）· {author} [{role}]\n{title}\n{excerpt}\n"
                    "反例线索 · {caution}\n待验证 · {question}\n{url}"
                ).format(**n)
        return "未找到该条记录。"
    return (
        "\n".join("#{id} {day} · {topic} · {title}".format(**n) for n in data["notes"][:5])
        or "暂无社区摘录。"
    )

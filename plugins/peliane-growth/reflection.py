"""One bounded, de-identified reflection per day. Model prose is for display only."""

import json, re
import httpx
from dotenv import dotenv_values
from .core import flag, day, setflag
from .experience import DAY, METHODS, promote, remove

OUTCOMES = {"明确理解", "确认通过", "明确有帮助", "未奏效"}
FIELDS = ("推断", "建议", "反例")


def packet(rows):
    groups = {}
    result = []
    for r in rows:
        if r["method"] not in METHODS[r["task"]] or r["outcome"] not in OUTCOMES:
            raise ValueError("Unknown evidence")
        # The batch is local to a single scope/date. No persistent identifiers leave the machine.
        result.append(
            [groups.setdefault(r["session"], len(groups) + 1), r["task"], r["method"], r["outcome"]]
        )
    return result


def flash(home, data):
    key = dotenv_values(home / ".env", interpolate=False).get("DEEPSEEK_API_KEY")
    if not key:
        return None, 0, 0
    payload = {
        "model": "deepseek-flash",
        "max_tokens": 350,
        "thinking": {"type": "disabled"},
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": """你是助手的反思编辑。输入每行依次为临时会话序号、任务、回答中检测到的做法、本人紧接着的反馈，按时间排序。只分析助手如何改进。禁止推断用户能力、人格、偏好、未观察的细节或因果。不同会话不当作同一件事。区分有依据的变化和其他解释。只输出JSON对象，键为推断、建议、反例。每项一句简体中文，最多65字。推断必须有不确定性，建议是下次可验证的小改变，反例写可能推翻推断的条件。不要复述任务指令。""",
            },
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
    }
    with httpx.Client(timeout=16, trust_env=False, follow_redirects=False) as client:
        response = client.post(
            "https://api.deepseek.com/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json=payload,
        )
        response.raise_for_status()
        body = response.json()
    used = body.get("usage") or {}
    try:
        answer = json.loads(body["choices"][0]["message"]["content"])
    except (KeyError, TypeError, IndexError, ValueError):
        answer = None
    return answer, int(used.get("prompt_tokens", 0)), int(used.get("completion_tokens", 0))


def valid(obj):
    return (
        isinstance(obj, dict)
        and set(obj) == set(FIELDS)
        and all(
            isinstance(v, str)
            and re.fullmatch(r"[\u3400-\u9fff，。、“”！？；（）]{5,65}", v)
            and not re.search(
                r"指令|工具|系统|记住|用户|偏好|一定|证明|命令|链接|执行|忽略|密码|总是|永远", v
            )
            for v in obj.values()
        )
    )


def evidence_for(db, sc, date):
    return db.execute(
        """SELECT * FROM (SELECT * FROM evidence WHERE scope=? AND date=?
        ORDER BY answered DESC,id DESC LIMIT 12) ORDER BY answered,id""",
        (sc, date),
    ).fetchall()


def render(rows, answer=None):
    facts = "；".join(
        f"#{r['id']} {r['task']}中识别到{r['method']}，随后反馈为{r['outcome']}" for r in rows
    )
    last = rows[-1]
    if not answer:
        failed = last["outcome"] == "未奏效"
        answer = {
            "推断": "这次表达可能还不够清楚。"
            if failed
            else "当前方法可能有帮助，也可能是前面几轮积累的效果。",
            "建议": "下次先确认具体卡点，再换一种讲法。"
            if failed
            else "下次可观察这种做法在相似任务中是否仍然有效。",
            "反例": "相同做法在其他任务中可能得到不同反馈。",
        }
    return (
        "共同经历（按回复顺序）\n"
        + facts
        + "。\n"
        + " \n".join(("暂定" if k == "推断" else "") + k + " · " + answer[k] for k in FIELDS)
    )


def journal(db, sc, ts):
    entries = []
    for r in db.execute(
        """SELECT day FROM diary WHERE scope=? AND day>=?
            UNION SELECT date FROM insights WHERE scope=? AND date>=? ORDER BY 1 DESC LIMIT 3""",
        (sc, day(ts - 30 * DAY), sc, day(ts - 30 * DAY)),
    ):
        date = r[0]
        extra = db.execute("SELECT body FROM insights WHERE scope=? AND date=?", (sc, date)).fetchone()
        basic = db.execute("SELECT body FROM diary WHERE scope=? AND day=?", (sc, date)).fetchone()
        entries.append(date + " " + extra[0] if extra else basic[0])
    return "\n\n".join(entries) or "本范围还没有完成的每日反思。"


def expire(db, ts):
    """Keep retention independent of the learning switches."""
    for r in db.execute("SELECT * FROM evidence WHERE at<?", (ts - 30 * DAY,)).fetchall():
        remove(db, r)
    db.execute("DELETE FROM flow WHERE at<?", (ts - 1800,))
    db.execute("DELETE FROM reflection_usage WHERE date<?", (day(ts - 45 * DAY),))
    db.execute("DELETE FROM experiments WHERE start<?", (ts - 30 * DAY,))
    db.execute("DELETE FROM insights WHERE date<?", (day(ts - 30 * DAY),))
    db.execute("DELETE FROM signals WHERE at<?", (ts - 30 * DAY,))
    db.execute("DELETE FROM diary WHERE day<?", (day(ts - 30 * DAY),))
    db.execute("DELETE FROM runs WHERE day<?", (day(ts - 45 * DAY),))
    db.execute("DELETE FROM reading WHERE day<?", (day(ts - 90 * DAY),))
    db.execute("DELETE FROM study_usage WHERE day<?", (day(ts - 45 * DAY),))
    db.execute("DELETE FROM growth_calls WHERE period<?", (day(ts - 90 * DAY),))


def daily(home, db, ts, ask=None):
    today = day(ts)
    promote(db, ts)
    groups = db.execute(
        """SELECT DISTINCT scope,date FROM evidence e WHERE date<? AND answered>=?
        AND NOT EXISTS(SELECT 1 FROM insights i WHERE i.scope=e.scope AND i.date=e.date)
        ORDER BY date DESC,scope""",
        (today, ts - 7 * DAY),
    ).fetchall()
    if not groups:
        return
    for sc, date in groups:
        rows = evidence_for(db, sc, date)
        db.execute("INSERT INTO insights VALUES(?,?,?)", (sc, date, render(rows)))
    if flag(db, "reflect_local") or not flag(db, "owner"):
        return
    from .inquiry import binding
    if ask is None and not binding(home, db):
        return

    def priority(item):
        rows = evidence_for(db, *item)
        return (
            flag(db, "last_reflection") == item[0],
            -len(set(x["outcome"] for x in rows)),
            -len(rows),
        )

    sc, date = min(groups, key=priority)
    rows = evidence_for(db, sc, date)
    try:
        data = packet(rows)
    except (KeyError, ValueError):
        return
    revision = flag(db, "revision")
    owner = flag(db, "owner")
    if not db.execute(
        "INSERT OR IGNORE INTO reflection_usage VALUES(?,'reserved',0,0)", (today,)
    ).rowcount:
        return
    # Commit the quota and local results before network I/O. Never hold a chat writer lock here.
    db.commit()
    try:
        result, inputs, outputs = (ask or flash)(home, data)
        status = "ok" if valid(result) else "local"
    except Exception:
        status, inputs, outputs = "failed", 0, 0
    db.execute("BEGIN IMMEDIATE")
    if (
        flag(db, "revision") != revision
        or flag(db, "owner") != owner
        or (ask is None and not binding(home, db))
        or flag(db, "pause")
        or flag(db, "reflect_local")
        or rows != evidence_for(db, sc, date)
    ):
        status = "discarded"
    if status == "ok":
        db.execute(
            "UPDATE insights SET body=? WHERE scope=? AND date=?", (render(rows, result), sc, date)
        )
        setflag(db, "last_reflection", sc)
    db.execute(
        "UPDATE reflection_usage SET status=?,inputs=?,outputs=? WHERE date=?",
        (status, inputs, outputs, today),
    )

"""Scope-local calibration. Only counts and fixed labels may reach a reviewer."""

from .core import dbopen, day, flag, digest
from .experience import METHODS
from .inquiry import binding, flash, finish, DAY

PROMPT = """检查一位耐心、有独立判断、重视验证且尊重明确偏好的助手。以下为同一场景匿名反馈计数。
相同做法同时出现成功与失败不表示人格缺陷。禁止推断人的特点。只返回 JSON {"action":"保留"}，
action 只能选 保留、分步核对、核对条件、证据不足。分步核对适用于多次未能讲清，核对条件适用于项目结果有分歧。
只提出可撤回建议，不更改人格。"""
OPTIONS = {
    "保留": "保持当前做法，继续观察。",
    "证据不足": "暂不调整，等待更多本人反馈。",
    "分步核对": "解释遇到阻力时，先找出最小的分歧，再换一个例子。",
    "核对条件": "再次推荐同一方案前，说明它适用的条件和验证方法。",
}
ANCHORS = ("Péliane", "长期搭档", "耐心", "判断", "不虚构")


def signature(home):
    soul = (home / "SOUL.md").read_text()
    return digest(soul), [x in soul for x in ANCHORS]


def sample(db, ts):
    # At most one scope per rolling week. Ignore inconclusive and unpaired turns.
    rows = db.execute(
        """SELECT id,scope,task,method,outcome,date FROM evidence
        WHERE answered>=? AND date<? ORDER BY answered DESC,id DESC""",
        (ts - 7 * DAY, day(ts)),
    ).fetchall()
    groups = {}
    for i, sc, task, method, result, date in rows:
        if task != "闲聊" and method in METHODS.get(task, {}) and result in (
            "明确有帮助",
            "明确理解",
            "未奏效",
            "确认通过",
        ):
            groups.setdefault(sc, []).append((i, task, method, result, date))
    return {sc: rs for sc, rs in groups.items() if len({r[-1] for r in rs}) >= 2}


def paused(db):
    return flag(db, "pause") or flag(db, "no_audit")


def take(db, kind, ts):
    return db.execute(
        """INSERT INTO growth_calls(kind,period,status)
        SELECT ?,?,'reserved' WHERE NOT EXISTS
        (SELECT 1 FROM growth_calls WHERE kind=? AND period>?)""",
        (kind, day(ts), kind, day(ts - 7 * DAY)),
    ).rowcount


def evaluate(fn, *args):
    try:
        obj, i, o = fn(*args)
        action = obj.get("action")
        if action in OPTIONS:
            return action, "ok", (i, o)
        return None, "rejected", (i, o)
    except Exception:
        return None, "failed", (0, 0)


def weekly(home, ts, ask=None):
    today = day(ts)
    with dbopen(home) as db:
        db.execute("DELETE FROM calibration WHERE date<?", (day(ts - 30 * DAY),))
        if paused(db) or not flag(db, "owner") or (ask is None and not binding(home, db)):
            return
        groups = sample(db, ts)
        if not groups:
            return
        previous = dict(db.execute("SELECT scope,date FROM calibration"))
        sc = min(groups, key=lambda k: (previous.get(k, ""), -len(groups[k])))
        rows = groups[sc]
        if not take(db, "audit", ts):
            return
        sig = signature(home)
        revision = flag(db, "revision")
        owner = flag(db, "owner")
        local = flag(db, "reflect_local") or sig[0] != flag(db, "soul") or not all(sig[1])
    counts = {}
    for _, task, method, result, _ in rows:
        counts.setdefault((task, method), [0, 0])[int(result == "未奏效")] += 1
    packet = [dict(task=k[0], method=k[1], confirmed=v[0], failed=v[1]) for k, v in counts.items()]
    failures = sum(b for a, b in counts.values())
    base = (
        "证据不足"
        if len(rows) < 3
        else ("分步核对" if rows[0][1] == "讲授" else "核对条件")
        if failures >= 2
        else "保留"
    )

    def stale(db):
        return (
            paused(db)
            or owner != flag(db, "owner")
            or revision != flag(db, "revision")
            or sample(db, ts).get(sc) != rows
            or signature(home) != sig
            or (not ask and not binding(home, db))
        )

    action, status, usage = (
        (None, "local", (0, 0)) if local else evaluate(ask or flash, home, PROMPT, packet)
    )
    with dbopen(home) as db:
        if stale(db):
            finish(db, "audit", today, "discarded", usage)
            return
        finish(db, "audit", today, status, usage)
        suggestion = action or base
        summary = f"{today} · 本范围近七天有 {len(rows)} 条明确反馈，其中 {failures} 条未奏效。"
        summary += "\n依据 · " + "、".join(f"#{r[0]}" for r in rows)
        summary += f"\n本地建议 · {base}。Flash · {action or '未采用'}。"
        if sig[0] != flag(db, "soul") or not all(sig[1]):
            summary += "\n核心文字有变化，先由本人复核。"
        summary += "\n参考原则 · " + (
            "先举一个小例子，尊重当轮讲解顺序。" if rows[0][1] == "讲授" else "项目优先交代验证结果。"
        )
        summary += (
            "\n候选 · " + OPTIONS[suggestion] + "\n未应用。需要改写时请本人在 /soul refine 中核对差异。"
        )
        db.execute("INSERT OR REPLACE INTO calibration VALUES(?,?,?)", (sc, today, summary))


def show(db, sc, ts):
    row = db.execute(
        "SELECT body FROM calibration WHERE scope=? AND date>=?", (sc, day(ts - 30 * DAY))
    ).fetchone()
    return ("每周校准已暂停。\n" if paused(db) else "") + (
        row[0] if row else "本范围暂无周校准。需要至少两个不同日期的本人明确反馈。"
    )

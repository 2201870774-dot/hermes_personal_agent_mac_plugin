"""Offline, deterministic experiments. Only a fixed review marker can be adopted."""

import json
import re
from difflib import SequenceMatcher

from . import core

DAY = 86400
VERSION = "source-v1"
COMMANDS = {"实验记录", "试用来源提示", "保留来源提示", "撤回来源提示", "拒绝来源提示", "复现实验"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments(
 id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT, source INTEGER, at REAL, report TEXT,
 UNIQUE(version,source));
CREATE TABLE IF NOT EXISTS methods(
 id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT, at REAL, mode TEXT, until REAL);
CREATE TRIGGER IF NOT EXISTS forget_experiment AFTER DELETE ON notes BEGIN
 DELETE FROM experiments WHERE source=OLD.id;
 DELETE FROM approvals WHERE note=-OLD.id;
END;
"""
# URL-only is the control. A shared citation is a review signal, never proof.
# Explicit negative examples include conflicting outcomes and independent replications.
DEV = (
    ("a", "来源 https://demo.test/1，回放成功", "a", "修订标题", True),
    ("b", "记忆回放测试成功", "c", "记忆回放测试成功", True),
    ("d", "引用 https://demo.test/2", "e", "转述 https://demo.test/2", True),
    (
        "f",
        "two agents retain the same memory after migration",
        "g",
        "two agents retain the same memory after migration.",
        True,
    ),
    ("h", "研究报告 https://demo.test/3", "i", "我们独立复现 https://demo.test/3", False),
    ("j", "缓存命中率提高", "k", "缓存命中率下降", False),
    ("l", "通过 https://demo.test/4", "m", "未通过 https://demo.test/4", False),
    ("n", "weekly run", "o", "nightly run", False),
    ("p", "A 组发现时间缩短", "q", "A 组发现更快了", True),
    ("r", "记录在 https://demo.test/5", "s", "记录在 https://demo.test/6", False),
)
HOLDOUT = (
    ("1", "初版实验", "1", "同一链接的更新", True),
    ("2", "原始表 https://paper.test/log", "3", "摘自 https://paper.test/log", True),
    ("4", "对照组每天只运行一次", "5", "对照组每天只运行一次", True),
    (
        "6",
        "The agent restored exactly twelve notebook entries",
        "7",
        "The agent restored exactly twelve notebook entries!",
        True,
    ),
    ("8", "保留了之前的配置", "9", "旧设置依旧生效", True),
    ("10", "性能提高 https://paper.test/a", "11", "性能下降 https://paper.test/a", False),
    ("12", "运行成功 https://paper.test/b", "13", "运行失败 https://paper.test/b", False),
    ("14", "新观察 https://paper.test/c", "15", "独立测量 https://paper.test/c", False),
    ("16", "使用本地记录", "17", "使用另一台机器的日志", False),
    ("18", "参考 https://paper.test/7", "19", "参考 https://paper.test/8", False),
)
LINK = re.compile(r"https://[a-z0-9.-]+/[a-zA-Z0-9_./-]+", re.I)
CAUTION = re.compile(
    r"独立|复现|下降|失败|未|否|不|反对|无效|\b(no|not|failed|independent|replicat\w*|decreas\w*)\b",
    re.I,
)


def similar(left, right):
    a, b = left.strip().casefold()[:320], right.strip().casefold()[:320]
    if not a or not b or CAUTION.search(a + " " + b):
        return False
    li, ri = set(LINK.findall(a)), set(LINK.findall(b))
    if li or ri:
        return bool(li & ri)
    if a == b:
        return True
    return min(len(a), len(b)) >= 24 and SequenceMatcher(None, a, b).ratio() >= 0.94


def evaluate(rows):
    missed, extra, errors = 0, 0, []
    for i, (url, a, other, b, truth) in enumerate(rows, 1):
        control = url == other
        result = control or similar(a, b)
        missed += truth and not control
        extra += not truth and result
        if truth != result:
            errors.append(dict(case=i, kind="漏判" if truth else "误报"))
    return dict(
        baseline=missed,
        miss=sum(e["kind"] == "漏判" for e in errors),
        extra=extra,
        errors=errors,
        n=len(rows),
    )


def evidence():
    dev, test = evaluate(DEV), evaluate(HOLDOUT)
    eligible = all(r["miss"] < r["baseline"] and not r["extra"] for r in (dev, test))
    return dict(
        title="同源证据提示",
        dev=dev,
        test=test,
        eligible=eligible,
        digest=core.digest(repr((DEV, HOLDOUT))),
        summary=(
            f"合成材料 20 对，开发与留出各 10 对。留出组按链接判重漏掉 {test['baseline']} 对，"
            f"加入共同引用和相似文本后漏掉 {test['miss']} 对，误报 {test['extra']} 对。"
            "没有相同来源线索的改写仍可能漏判。只建议标注复核，不合并或删除笔记。"
        ),
    )


def replay():
    # A three-by-three board. Observers only receive accepted moves in the control.
    board, version = set(), 0
    moves = [(0, 4), (0, 2), (1, 4), (1, 0)]
    logs = []
    for number, (expected, cell) in enumerate(moves, 1):
        reason = "过期" if expected != version else "占用" if cell in board else "成功"
        logs.append(dict(attempt=number, expected=expected, actual=version, reason=reason, cell=cell))
        if reason == "成功":
            board.add(cell)
            version += 1
    plain = [e["cell"] for e in logs if e["reason"] == "成功"]
    truth = {(2, "过期"), (3, "占用")}
    found = {(e["attempt"], e["reason"]) for e in logs if e["reason"] != "成功"}
    if plain != [4, 0] or found != truth:
        raise ValueError("replay regression")
    return dict(
        title="对局复盘",
        events=logs,
        control=plain,
        eligible=False,
        summary="合成三乘三棋盘对局共 4 次提交。只记落子时可见 2 步，无法识别两次拒绝。加入回合版本和原因后，第 2 次状态过期，第 3 次格子已占用。仅演示可观测性，未测真实平台或隐藏信息游戏。",
    )


def run(db, ts):
    if not db.execute("SELECT 1 FROM experiments WHERE version=? AND source=0", (VERSION,)).fetchone():
        db.execute(
            "INSERT INTO experiments(version,source,at,report) VALUES(?,0,?,?)",
            (VERSION, ts, json.dumps(evidence())),
        )
    for n in db.execute("""SELECT id,title,excerpt FROM notes WHERE NOT EXISTS(
            SELECT 1 FROM experiments WHERE source=notes.id AND version='replay-v1')
            ORDER BY id DESC LIMIT 30"""):
        if re.search(
            r"game arena|match replays?|对局回放|对局复盘", n["title"] + " " + n["excerpt"], re.I
        ):
            db.execute(
                "INSERT INTO experiments(version,source,at,report) VALUES('replay-v1',?,?,?)",
                (n["id"], ts, json.dumps(replay())),
            )
            break


def share(db, nid):
    record = db.execute(
        "SELECT report FROM experiments WHERE version='replay-v1' AND source=?", (nid,)
    ).fetchone()
    if not record or json.loads(record[0]) != replay():
        raise ValueError("missing verified experiment")
    return (
        "I tried a tiny synthetic replay, not a live match. Four submissions left just two moves on "
        "the board. Recording the expected and actual turn versions plus the rejection reason let me "
        "distinguish a stale turn from an occupied square. Could the player get that diagnostic "
        "without learning anything about another player's private state?"
    )


def mode(db, ts):
    row = db.execute(
        "SELECT mode,until FROM methods WHERE version=? ORDER BY id DESC LIMIT 1", (VERSION,)
    ).fetchone()
    if not row:
        return "未采纳", 0
    if row[0] == "试用" and ts >= row[1]:
        db.execute("INSERT INTO methods(version,at,mode,until) VALUES(?,?,'已到期',0)", (VERSION, ts))
        return "已到期", 0
    return tuple(row)


def snapshot(db, ts, active, notes, q=""):
    notice = ""
    current, until = mode(db, ts)
    if q == "复现实验" and active:
        run(db, ts)
        same = all(
            json.loads(r[1]) == ({"source-v1": evidence, "replay-v1": replay}[r[0]]())
            for r in db.execute(
                "SELECT version,report FROM experiments WHERE version IN ('source-v1','replay-v1')"
            )
        )
        notice = "已复现，结果一致。" if same else "复现不一致，暂勿采纳。"
    if q.endswith("来源提示") and q in COMMANDS:
        op = q[:2]
        saved = db.execute(
            "SELECT report FROM experiments WHERE version=? AND source=0", (VERSION,)
        ).fetchone()
        if op in ("试用", "保留") and (
            not active
            or not saved
            or not evidence()["eligible"]
            or json.loads(saved[0]) != evidence()
            or (op == "保留" and current != "试用")
            or (op == "试用" and current in ("试用", "保留"))
        ):
            notice = "请检查社区开关、实验结果和当前试用状态。"
        else:
            current = op
            until = ts + 7 * DAY if op == "试用" else 0
            db.execute(
                "INSERT INTO methods(version,at,mode,until) VALUES(?,?,?,?)",
                (VERSION, ts, current, until),
            )
            notice = "已" + q + "。"
    if active and current in ("试用", "保留"):
        for i, n in enumerate(notes):
            n["review"] = [r["id"] for r in notes[i + 1 :] if similar(n["excerpt"], r["excerpt"])][:3]
    reports = [
        dict(id=r["id"], version=r["version"], source=r["source"], at=r["at"], **json.loads(r["report"]))
        for r in db.execute("SELECT * FROM experiments ORDER BY id DESC LIMIT 31")
    ]
    return dict(
        reports=reports,
        mode=current,
        until=until,
        active=active,
        notice=notice,
        history=[dict(r) for r in db.execute("SELECT at,mode FROM methods ORDER BY id DESC LIMIT 5")],
    )

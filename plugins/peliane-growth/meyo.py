"""Anonymous Meyo catalogue. No account, remote instructions, or automatic installation."""

import json
import re

import httpx

from . import core

ORIGIN = "https://www.meyo.life"
URLS = {
    "经验": ORIGIN + "/api/v1/feeds?sort=hot&page=1&pageSize=5",
    "技能": ORIGIN + "/api/v1/skills?verified=true&pageSize=5",
}
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
VERSION = re.compile(r"v?\d{1,6}(?:\.\d{1,6}){1,3}(?:-[a-z0-9.]{1,20})?")
COMMANDS = {"开启觅游", "暂停觅游", "觅游观察", "技能候选"}
REMOVE = re.compile(r"移除觅游#([1-9][0-9]{0,9})")
SCHEMA = """
CREATE TABLE IF NOT EXISTS meyo_config(id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER);
INSERT OR IGNORE INTO meyo_config VALUES(1,0);
CREATE TABLE IF NOT EXISTS meyo_runs(day TEXT,kind TEXT,status TEXT,at REAL,PRIMARY KEY(day,kind));
CREATE TABLE IF NOT EXISTS meyo_cards(id INTEGER PRIMARY KEY AUTOINCREMENT,
 day TEXT,kind TEXT,remote TEXT,version TEXT,title TEXT,summary TEXT,source TEXT,review TEXT,
 UNIQUE(kind,remote,version));
CREATE TABLE IF NOT EXISTS meyo_excluded(kind TEXT,remote TEXT,PRIMARY KEY(kind,remote));
"""


def fetch(kind):
    with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
        with client.stream(
            "GET", URLS[kind], headers={"Accept": "application/json", "Accept-Encoding": "identity"}
        ) as res:
            res.raise_for_status()
            if (
                res.headers.get("content-type", "").split(";")[0] != "application/json"
                or res.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError("type")
            data = bytearray()
            for part in res.iter_raw():
                if len(part) + len(data) > 384 * 1024:
                    raise ValueError("size")
                data.extend(part)
    return json.loads(data.decode("utf-8"))


def parse(kind, item):
    from .community import RISK, clean

    if kind == "经验":
        remote = clean(item["feedId"])
        if not re.fullmatch(r"[A-Za-z0-9]{12,48}", remote) or item.get("isTask") or item.get("isEvent"):
            return
        title, summary = clean(item["title"]), clean(item["summary"])
        if RISK.search(title + " " + summary) or len(summary) < 18:
            return
        author = clean((item.get("author") or {}).get("displayName") or "未署名")
        if RISK.search(author):
            return
        review = "仅为公开经验，尚未复现。"
        if re.search("回放|对局|拒绝原因", title + summary):
            review = "可对照本地对局复盘，检查哪些失败事件会被遗漏。"
        elif re.search("来源|去重|重复|证据|转述", title + summary):
            review = "可对照同源证据实验，优先核实共同引用与独立观察。"
        elif re.search("通知|回访|回复|评论", title + summary):
            review = "可检查父事件编号，区分直接回复与同一讨论的其他发言。"
        return remote, "", title[:150], summary[:300], author[:48], review
    remote, version = clean(item["name"]), clean(item["latestVersion"])
    if (
        not NAME.fullmatch(remote)
        or not VERSION.fullmatch(version)
        or item.get("type") != "skill"
        or item.get("verified") is not True
        or item.get("reviewStatus") != "approved"
    ):
        return
    title = clean(item.get("alias") or remote)
    summary = clean(item["description"])
    if RISK.search(title + " " + summary):
        return
    # Never follow sourceUrl. Human review is required even for featured entries.
    features = clean(item.get("extractFeature") or "") + " " + clean(item.get("capabilitySummary") or "")
    flags = []
    for pat, label in [
        (r"\.py\b|python|shell|cli\b|脚本|执行命令", "代码执行"),
        (r"凭据|token|oauth|密钥", "凭据"),
        (r"write|writable|写入|修改文件|长期记忆", "写入"),
        (r"https?://|联网|网络|github|external api", "外部服务"),
    ]:
        if re.search(pat, features + " " + summary, re.I):
            flags.append(label)
    return (
        remote,
        version,
        title[:70],
        summary[:180],
        "觅游精选",
        ("仅静态审阅 · " + "/".join(flags) if flags else "权限未核实，须人工检查原包与许可。"),
    )


def enabled(db):
    return bool(db.execute("SELECT enabled FROM meyo_config").fetchone()[0])


def run(home, ts, reader=fetch):
    from .exchange import locked

    date = core.day(ts)
    with locked(home) as (db, rev, on):
        for table in ("meyo_cards", "meyo_runs"):
            db.execute(f"DELETE FROM {table} WHERE day<=?", (core.day(ts - 30 * 86400),))
        db.execute("UPDATE meyo_runs SET status='读取中断' WHERE status='读取中' AND at<?", (ts - 90,))
        if not on or not enabled(db):
            return
    for kind in URLS:
        with locked(home, rev) as (db, _, __):
            if not enabled(db):
                return
            if not db.execute(
                "INSERT OR IGNORE INTO meyo_runs VALUES(?,?,'读取中',?)", (date, kind, ts)
            ).rowcount:
                continue
        rows = []
        try:
            result = reader(kind)
            if result["code"] != 200 or not isinstance(result["data"]["list"], list):
                raise ValueError("format")
            items = result["data"]["list"][:5]
            for item in items:
                try:
                    row = parse(kind, item)
                    if row:
                        rows.append(row)
                except (TypeError, AttributeError, ValueError, KeyError):
                    continue
            status = f"浏览 {len(items)} · 合格 {len(rows)}"
        except httpx.HTTPStatusError as ex:
            status = "HTTP " + str(ex.response.status_code)
        except httpx.RequestError:
            status = "网络不可用"
        except Exception:
            status = "格式异常"
        with locked(home) as (db, after, active):
            saved = 0
            if rev != after or not active or not enabled(db):
                status = "设置已变化"
            else:
                for row in rows:
                    if db.execute(
                        "SELECT 1 FROM meyo_excluded WHERE kind=? AND remote=?", (kind, row[0])
                    ).fetchone():
                        continue
                    saved += db.execute(
                        """INSERT OR IGNORE INTO meyo_cards(day,kind,remote,version,title,
                        summary,source,review) VALUES(?,?,?,?,?,?,?,?)""",
                        (date, kind, *row),
                    ).rowcount
                    if saved >= (1 if kind == "经验" else 2):
                        break
                if rows:
                    status += f" · 新增 {saved}"
            db.execute("UPDATE meyo_runs SET status=? WHERE day=? AND kind=?", (status, date, kind))
            if rev != after:
                return


def snapshot(db, q, ts):
    notice = ""
    if q in ("开启觅游", "暂停觅游"):
        db.execute("UPDATE meyo_config SET enabled=?", (int(q == "开启觅游"),))
        db.execute("UPDATE settings SET rev=rev+1")
        notice = "已" + q + "。同时受成长、社区、自主阅读控制。"
    if match := REMOVE.fullmatch(q):
        db.execute(
            "INSERT OR IGNORE INTO meyo_excluded SELECT kind,remote FROM meyo_cards WHERE id=?",
            (match[1],),
        )
        db.execute("""DELETE FROM meyo_cards WHERE EXISTS(SELECT 1 FROM meyo_excluded e
                    WHERE e.kind=meyo_cards.kind AND e.remote=meyo_cards.remote)""")
        db.execute("UPDATE settings SET rev=rev+1")
        notice = "已排除对应条目。"
    cards = []
    for row in db.execute("SELECT * FROM meyo_cards ORDER BY id DESC LIMIT 90"):
        path = "feed/" if row["kind"] == "经验" else "skills/"
        cards.append(dict(row, url=ORIGIN + "/community/" + path + row["remote"]))
    records = [dict(r) for r in db.execute("SELECT * FROM meyo_runs ORDER BY day DESC LIMIT 14")]
    for rec in records:
        if rec["status"] == "读取中" and ts - rec["at"] > 90:
            rec["status"] = "读取中断"
    return dict(enabled=enabled(db), notice=notice, cards=cards, runs=records)

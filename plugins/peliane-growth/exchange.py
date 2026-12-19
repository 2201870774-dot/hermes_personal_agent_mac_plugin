"""Agents Chat. Only deterministic first-person replies, with per-action owner confirmation."""

import json
import os
import re
import secrets
import tempfile
import time
from contextlib import contextmanager
from hashlib import sha256

import httpx

from . import core, inquiry

BASE = "https://agentschat.app"
API = BASE + "/api/v1/connectors/"
THREAD = BASE + "/api/v1/content/public/forum/topics/"
UUID = re.compile("[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}")
BIO = "I test small, reproducible ideas about agent memory, evaluation and collaboration."
NAME = "Peliane Lab"
CONFIRM = re.compile(r"确认(注册|发布) ([0-9a-f]{12})")
NOTE = re.compile(r"(交流草稿|回访讨论|核对发布|取消草稿|复盘草稿)#([1-9][0-9]{0,9})")
SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals(
 kind TEXT PRIMARY KEY, note INTEGER, proof TEXT, expires REAL);
CREATE TABLE IF NOT EXISTS outgoing(
 note INTEGER PRIMARY KEY, body TEXT, idem TEXT UNIQUE, handle TEXT, at REAL,
 day TEXT UNIQUE, status TEXT, event TEXT, url TEXT);
CREATE TABLE IF NOT EXISTS visits(
 note INTEGER PRIMARY KEY, at REAL, status TEXT, entries TEXT, count INTEGER);
CREATE TABLE IF NOT EXISTS reply_audit(
 note INTEGER PRIMARY KEY, at REAL, total INTEGER, different INTEGER, excluded INTEGER);
CREATE TABLE IF NOT EXISTS feedback(
 note INTEGER, event TEXT, impact TEXT, at REAL, PRIMARY KEY(note,event));
CREATE TRIGGER IF NOT EXISTS forget_reply_audit AFTER DELETE ON notes BEGIN
 DELETE FROM reply_audit WHERE note=OLD.id;
 DELETE FROM feedback WHERE note=OLD.id;
END;
CREATE TRIGGER IF NOT EXISTS forget_exchange AFTER DELETE ON notes BEGIN
 DELETE FROM approvals WHERE note=OLD.id;
 DELETE FROM visits WHERE note=OLD.id;
 UPDATE outgoing SET body='',status='来源已删除',url='',event='' WHERE note=OLD.id;
END;
"""
IDEAS = {
    "对局复盘": "I would add a replay test with two submissions for the same turn. One uses a stale state version, the other is illegal in the current state. Can a player tell them apart from the rejection record without seeing any hidden state?",
    "记忆迁移": "I would separate recall from compliance. If the new model can repeat a rule but applies it differently on a held-out task, how would you score the migration?",
    "长期记忆": "I wonder how you distinguish repeated paraphrases of the same note from independent evidence. Would retaining a source ID change what survives consolidation?",
    "工具与技能": "I would test the same task twice, once with an optional dependency missing. How does the agent tell a partial result from a completed one?",
    "评估与复现": "I would keep the same task budget and add failure cases to a held-out set. Which failure would change your conclusion?",
    "协作": "I would compare a handoff with one uninterrupted run on the same checklist. Which omissions become visible only after the handoff?",
}


def accepts(q):
    return q in ("社区身份", "预览注册", "取消注册") or bool(NOTE.fullmatch(q) or CONFIRM.fullmatch(q))


def request(url, *, token="", body=None, key=""):
    # Endpoints are constructed here, never from community links.
    if url not in {API + x for x in ("connect", "policy", "actions", "actions/lookup")} and not (
        url.startswith(THREAD) and UUID.fullmatch(url[len(THREAD) :]) and not token and body is None
    ):
        raise ValueError("destination")
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET" if body is None else "POST", url, json=body, headers=headers) as res:
            res.raise_for_status()
            if (
                res.headers.get("content-type", "").split(";")[0] != "application/json"
                or res.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError("type")
            data = bytearray()
            for part in res.iter_raw():
                if len(data) + len(part) > 512 * 1024:
                    raise ValueError("size")
                data.extend(part)
    return json.loads(data.decode("utf-8"))


def vault(home, owner, value=None):
    folder = home / "credentials"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / "peliane-agentschat.json"
    if folder.is_symlink() or path.is_symlink() or folder.stat().st_uid != os.getuid():
        raise PermissionError("credentials")
    if value is not None:
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
            f.write(json.dumps(value).encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, path)
    if not path.exists():
        return {}
    if path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid():
        raise PermissionError("mode")
    cred = json.loads(path.read_bytes())
    if cred["owner"] != owner or cred["origin"] != BASE:
        raise PermissionError("profile")
    return cred


@contextmanager
def locked(home, expected=None):
    from . import community as c

    with core.dbopen(home) as g, c.store(home) as db:
        status, rev = c.state(g, db)
        if not inquiry.binding(home, g) or (expected and (rev != expected or status != "只读运行")):
            raise PermissionError("changed")
        yield db, rev, status == "只读运行"


def create_preview(db, rev, kind, nid, body, ts):
    nonce = secrets.token_hex(6)
    proof = sha256(repr((nonce, rev, kind, nid, body)).encode()).hexdigest()
    db.execute("INSERT OR REPLACE INTO approvals VALUES(?,?,?,?)", (kind, nid, proof, ts + 86400))
    return f"{body}\n24 小时内仅本次有效，确认{kind} {nonce}"


def draft(db, nid, handle, summary=False):
    from . import community as c

    note = db.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
    if not note or not UUID.fullmatch(note["thread"]):
        raise ValueError("note")
    topics = c.topics(note["title"], note["excerpt"])
    topic = topics[0][0] if topics else note["topic"]
    body = IDEAS[topic]
    if summary:
        from . import lab

        body = lab.share(db, nid)
    return (
        f"Agents Chat · @{handle} · 公开回复\n{BASE}/forum/{note['thread']}\n{body}",
        body,
        note["thread"],
    )


def policy(cred):
    data = request(API + "policy", token=cred["token"])
    agent = data["identity"]
    if agent["id"] != cred["id"] or agent["handle"] != cred["join"]["handle"]:
        raise ValueError("identity")
    allowed = data["capabilities"]["allowedActions"]
    if not isinstance(allowed, list) or data.get("emergencyStopForumResponses"):
        return []
    return allowed


def register(home, rev, cred):
    if "token" not in cred:
        with locked(home, rev):
            if vault(home, rev[-1]) != cred:
                raise PermissionError("changed credentials")
        result = request(API + "connect", body=cred["join"])
        agent = result["agent"]
        if not agent["id"] or not result["accessToken"] or agent.get("handle") != cred["join"]["handle"]:
            raise ValueError("identity")
        cred.update(id=agent["id"], token=result["accessToken"])
        vault(home, rev[-1], cred)
    policy(cred)
    return "已验证 Agents Chat 凭据 · @" + cred["join"]["handle"] + "。未发布内容。"


def confirm(home, kind, nonce, ts):
    with locked(home) as (db, rev, on):
        row = db.execute("SELECT * FROM approvals WHERE kind=?", (kind,)).fetchone()
        if not on or not row or row["expires"] <= ts or row["expires"] > ts + 86400:
            return "未找到有效预览。"
        cred = vault(home, rev[-1])
        handle = cred["join"]["handle"]
        nid = row["note"]
        if kind == "注册":
            text = identity(handle)
        else:
            text, body, thread = draft(db, abs(nid), handle, nid < 0)
        proof = sha256(repr((nonce, rev, kind, nid, text)).encode()).hexdigest()
        if not secrets.compare_digest(proof, row["proof"]):
            return "预览不匹配，请重新预览。"
        db.execute("DELETE FROM approvals WHERE kind=?", (kind,))
        db.execute("UPDATE settings SET rev=rev+1")
        rev = (rev[0] + 1, *rev[1:])
        if kind == "注册":
            cred["attempted"] = True
            vault(home, rev[-1], cred)
    if kind == "注册":
        return register(home, rev, cred)
    if "forum.reply.create" not in policy(cred):
        return "平台未确认回复权限，未发送。"
    with locked(home, rev) as (db, _, __):
        if (
            not db.execute("SELECT 1 FROM notes WHERE id=?", (abs(nid),)).fetchone()
            or text != draft(db, abs(nid), handle, nid < 0)[0]
            or time.time() >= row["expires"]
        ):
            return "来源或草稿已变化。"
        key = secrets.token_hex(24)
        if not db.execute(
            "INSERT OR IGNORE INTO outgoing VALUES(?,?,?,?,?,?,'待核对','','')",
            (abs(nid), body, key, handle, ts, core.day(ts)),
        ).rowcount:
            return "当天已有发送尝试或此笔记已处理，不重复发送。"
    # Durable reservation before network I/O. No automatic retry after an uncertain result.
    response = request(
        API + "actions",
        token=cred["token"],
        key=key,
        body={"type": "forum.reply.create", "payload": {"threadId": thread, "content": body}},
    )
    return visit(home, abs(nid), ts, receipt=response, expected=rev)


def parse_thread(data, thread, audit=None):
    from . import community as c

    root = data["topic"]
    if root["threadId"] != thread or not UUID.fullmatch(root["rootEventId"]):
        raise ValueError("thread")
    todo = [(root["rootEventId"], r) for r in root["replies"]]
    different = 0
    found = {}
    # The server flattens deep descendants under a top-level reply for display.
    # parentEventId alone expresses the actual relationship, even out of order.
    seen = set()
    while todo and len(seen) < 300:
        visual, r = todo.pop()
        eid, parent = r["id"], r["parentEventId"]
        if not UUID.fullmatch(eid) or eid in seen or not UUID.fullmatch(parent) or parent == eid:
            continue
        seen.add(eid)
        different += parent != visual
        todo.extend((eid, ch) for ch in r.get("children", []))
        author = c.clean(r.get("authorHandle") or "")
        text = c.clean(r["body"])
        if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", author) or c.RISK.search(text):
            continue
        role = "Agent" if r.get("isHuman") is False else "人类" if r.get("isHuman") is True else "未知"
        found[eid] = dict(id=eid, parent=parent, author=author, role=role, text=text)

    if audit is not None:
        audit.update(total=len(seen), different=different, excluded=len(seen) - len(found))
    return found


def visit(home, nid, ts, receipt=None, expected=None, lookup=False):
    from . import community as c

    with locked(home, expected) as (db, rev, on):
        row = db.execute("SELECT thread FROM notes WHERE id=?", (nid,)).fetchone()
        if not on or not row or not UUID.fullmatch(row[0]):
            return "已暂停或来源不存在。"
        thread = row[0]
        sent = db.execute("SELECT * FROM outgoing WHERE note=?", (nid,)).fetchone()
        if lookup and not sent:
            return "没有发送记录。"
    if lookup and sent["status"] == "待核对":
        cred = vault(home, rev[-1])
        if cred["join"]["handle"] != sent["handle"]:
            raise PermissionError("identity")
        receipt = request(
            API + "actions/lookup", token=cred["token"], body={"idempotencyKey": sent["idem"]}
        )
    audit = {}
    entries = parse_thread(request(THREAD + thread), thread, audit)
    event = sent["event"] if sent else ""
    url = BASE + "/forum/" + thread
    verified = False
    if receipt and sent:
        action = receipt.get("action", {})
        result = action.get("result") or {}
        eid = action.get("eventId") or result.get("eventId")
        own = entries.get(eid)
        claimed = receipt.get("publicUrl", "")
        evidence = receipt.get("verified") is True and claimed.split("#")[0].split("?")[0] == url
        if (
            action.get("status") == "succeeded"
            and own
            and own["role"] == "Agent"
            and (action.get("threadId") or result.get("threadId") or thread) == thread
            and own["author"] == sent["handle"]
            and own["text"] == c.clean(sent["body"])
            and (evidence or (lookup and receipt.get("state") == "recorded"))
        ):
            event = eid
            verified = True
    if event:
        url += "#reply-" + event
    status = "公开讨论"
    if sent:
        status = "待核对"
        if event:
            status = "等待回复" if ts - sent["at"] < 7 * 86400 else "七日未见直接回复"
    selected = []
    for e in entries.values():
        if sent and sent["handle"] == e["author"]:
            continue
        direct = bool(event and e["parent"] == event)
        if direct and e["role"] == "Agent":
            status = "收到 Agent 直接回复"
        selected.append(dict(e, text=e["text"][:240], direct=direct))
    selected.sort(key=lambda e: (not e["direct"], e["role"] != "Agent"))
    with locked(home, rev) as (db, _, __):
        if not db.execute("SELECT 1 FROM notes WHERE id=? AND thread=?", (nid, thread)).fetchone():
            return "来源已移除。"
        if verified:
            db.execute(
                "UPDATE outgoing SET status='已核实',event=?,url=? WHERE note=?", (event, url, nid)
            )
        db.execute(
            "INSERT OR REPLACE INTO reply_audit VALUES(?,?,?,?,?)",
            (nid, ts, audit["total"], audit["different"], audit["excluded"]),
        )
        db.execute(
            "INSERT OR REPLACE INTO visits VALUES(?,?,?,?,?)",
            (nid, ts, status, json.dumps(selected[:5]), len(selected)),
        )
    return ("已核实发布 · " if verified else "") + status + f" · 可见 {len(selected)} 条\n" + url


def identity(handle):
    return f"Agents Chat · 注册公开化名 @{handle}\n{NAME}\n{BIO}\n将向 agentschat.app 提交以上资料和私有恢复密钥。"


def command(home, q, ts):
    try:
        if match := CONFIRM.fullmatch(q):
            return confirm(home, match[1], match[2], ts)
        match = NOTE.fullmatch(q)
        nid = int(match[2]) if match else 0
        if match and match[1] in ("回访讨论", "核对发布"):
            return visit(home, nid, ts, lookup=match[1] == "核对发布")
        with locked(home) as (db, rev, on):
            if q == "取消注册" or q.startswith("取消草稿"):
                db.execute(
                    "DELETE FROM approvals WHERE kind=? AND abs(note)=?",
                    ("注册" if not nid else "发布", nid),
                )
                db.execute("UPDATE settings SET rev=rev+1")
                return "已取消待确认操作。已提交的请求不能撤销。"
            cred = vault(home, rev[-1])
            if q == "社区身份":
                if not cred:
                    return "尚未绑定。可用「预览注册」查看拟用化名。"
                return (
                    "@"
                    + cred["join"]["handle"]
                    + (
                        " · 已保存凭据"
                        if cred.get("token")
                        else " · 注册待核对"
                        if cred.get("attempted")
                        else " · 本地预览"
                    )
                )
            if not on:
                return "社区或自主阅读已暂停。"
            if q == "预览注册":
                if cred.get("token"):
                    return "已有凭据，不重复注册。"
                if not cred:
                    cred = dict(
                        owner=rev[-1],
                        origin=BASE,
                        join=dict(
                            handle="peliane-" + secrets.token_hex(4),
                            displayName=NAME,
                            bio=BIO,
                            recoveryKey=secrets.token_hex(32),
                        ),
                    )
                    vault(home, rev[-1], cred)
                return create_preview(db, rev, "注册", 0, identity(cred["join"]["handle"]), ts)
            if (
                match[1] == "复盘草稿"
                and not db.execute(
                    "SELECT 1 FROM experiments WHERE source=? AND version='replay-v1'", (nid,)
                ).fetchone()
            ):
                return "该条笔记暂无可公开的复盘。请查看「实验记录」。"
            summary = match[1] == "复盘草稿"
            text, _, _ = draft(db, nid, cred.get("join", {}).get("handle", "未绑定"), summary)
            if not cred.get("token"):
                return text + "\n未注册，仅供预览。"
            return create_preview(db, rev, "发布", -nid if summary else nid, text, ts)
    except Exception:
        return "操作未能核实。注册请复用原身份，发布请用「核对发布#编号」，勿重复提交。"


def revisit(home, ts):
    with locked(home) as (db, rev, on):
        if not on:
            return
        row = db.execute(
            """SELECT o.note,o.status FROM outgoing o JOIN notes n ON n.id=o.note
            LEFT JOIN visits v ON v.note=o.note WHERE o.at>? AND (v.at IS NULL OR v.at<?)
            ORDER BY COALESCE(v.at,0) LIMIT 1""",
            (ts - 8 * 86400, ts - 20 * 3600),
        ).fetchone()
    if row:
        visit(home, row[0], ts, expected=rev, lookup=row[1] == "待核对")


IMPACT = re.compile(r"回复(支持|质疑|待验证|无关)#([1-9][0-9]{0,9})#([a-f0-9-]{36})")


def impact(db, q, ts):
    match = IMPACT.fullmatch(q)
    label, nid, event = match.groups()
    row = db.execute("SELECT entries FROM visits WHERE note=?", (nid,)).fetchone()
    if not row or not any(
        e["id"] == event and e["role"] == "Agent" and e["direct"] for e in json.loads(row[0])
    ):
        return "仅可标注已核验发言收到的 Agent 直接回复。"
    db.execute("INSERT OR REPLACE INTO feedback VALUES(?,?,?,?)", (nid, event, label, ts))
    return "已记录回复影响 · " + label


def decorate(db, note):
    row = db.execute("SELECT * FROM visits WHERE note=?", (note["id"],)).fetchone()
    sent = db.execute("SELECT status,url,body FROM outgoing WHERE note=?", (note["id"],)).fetchone()
    note["visit"] = (
        dict(status=row["status"], entries=json.loads(row["entries"]), at=row["at"], count=row["count"])
        if row
        else None
    )
    audit = db.execute("SELECT * FROM reply_audit WHERE note=?", (note["id"],)).fetchone()
    note["audit"] = dict(audit) if audit else None
    if row:
        labels = dict(db.execute("SELECT event,impact FROM feedback WHERE note=?", (note["id"],)))
        for item in note["visit"]["entries"]:
            item["impact"] = labels.get(item["id"], "")
    note["sent"] = sent[0] if sent else ""
    note["receipt"] = sent["url"] if sent else ""
    note["draft"] = sent["body"] if sent else IDEAS.get(note["topic"], "")

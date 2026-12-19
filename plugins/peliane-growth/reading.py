"""Bounded RSS ingestion. The optional model sees only public feed cards, never profile data."""

import re, html, concurrent.futures
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
import httpx
from defusedxml import ElementTree as ET
from . import study, inquiry, calibration
from .core import digest, dbopen, flag, setflag, day

FEEDS = {
    "工程": "https://news.mit.edu/rss/topic/mechanical-engineering",
    "系统": "https://spectrum.ieee.org/feeds/feed.rss",
    "能源": "https://news.mit.edu/rss/topic/energy",
    "历史": "https://www.smithsonianmag.com/rss/history/",
    "人文": "https://daily.jstor.org/feed/",
    "教育": "https://news.mit.edu/rss/topic/education",
    "科学": "https://www.quantamagazine.org/feed/",
    "航天": "https://www.nasa.gov/feed/",
    "技术": "https://www.solidot.org/index.rss",
}
COMMANDS = {"阅读笔记", "兴趣列表", "暂停自主阅读", "恢复自主阅读", "仅本地阅读", "恢复阅读提问"}
ACTION = re.compile(r"(多读|少读|移除阅读|阅读详情|撤销阅读反馈)[：: #]*(\d{1,10})")
BAD = study.BAD
COMMANDS.update(
    (
        "最近在读什么",
        "你最近对什么感兴趣",
        "阅读状态",
        "恢复深度阅读",
        "每天读三篇",
        "每天读四篇",
        "每天读五篇",
    )
)
SEARCH = re.compile(r"阅读检索[ ：:]+([\w\- ]{2,32})")


def clean(s, n):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(s or "")).split())[:n]


def fetch(topic, ts):
    url = FEEDS[topic]
    with httpx.stream("GET", url, timeout=6, trust_env=False, follow_redirects=False) as response:
        response.raise_for_status()
        raw = bytearray()
        for piece in response.iter_bytes():
            raw.extend(piece)
            if len(raw) > 1600000:
                raise ValueError("large")
    cards = []
    for item in ET.fromstring(bytes(raw)).findall(".//item")[:20]:
        link = (item.findtext("link") or "").strip()
        title = clean(item.findtext("title"), 120)
        summary = clean(item.findtext("description"), 640)
        try:
            published = parsedate_to_datetime(item.findtext("pubDate")).timestamp()
        except Exception:
            continue
        if (
            not 0 <= ts - published < 45 * 86400
            or not title
            or len(summary) < 20
            or not study.safe(title + " " + summary)
            or study.NOISE.search(title)
            or BAD.search(link)
            or len(link) > 400
            or not re.fullmatch(r"https://[^\s<>]+", link)
            or urlsplit(link).netloc != urlsplit(url).netloc
        ):
            continue
        cards.append((topic, title, link, summary))
    return cards


def ranking(db):
    data = {x: [0, "", 0] for x in FEEDS}
    for r in db.execute("SELECT topic,max(day),sum(score),count(*) FROM reading GROUP BY topic"):
        if r[0] in data:
            data[r[0]] = [r[2], r[1], r[3]]
    return data


def choose(db, feeds, ts):
    target = inquiry.focus(db, ts)
    weights = ranking(db)
    previous = [tuple(r) for r in db.execute("SELECT topic,title,url,summary FROM reading")]
    blocked = {x[0] for x in db.execute("SELECT hash FROM excluded")}
    recent = study.exploration(db)
    follow = set().union(*(study.concepts(x) for x in recent)) if recent else set()
    # Revisit a specific question only from another publisher. Do not count mentions as votes.
    history = [
        (urlsplit(row[0]).netloc, study.terms(row[1] + " " + row[2]))
        for row in db.execute(
            "SELECT url,title,question FROM reading JOIN study ON article=reading.id ORDER BY id DESC LIMIT 12"
        )
    ]
    limit = max(3, min(5, int(flag(db, "read_limit", "3"))))
    chosen = []

    def rank(card):
        k, title, _, summary = card
        score, last, count = weights[k]
        topical = title + " " + summary
        shared = study.terms(title)
        overlap = max(
            (len(shared & words) for domain, words in history if domain != urlsplit(card[2]).netloc),
            default=0,
        )
        affinity = int(bool(study.concepts(topical) & follow)) + int(overlap >= 2)
        # Rotate among sources, favour a follow-up in engineering and novelty elsewhere.
        novelty = (
            affinity if k in study.APPLIED else -affinity if k in study.SCIENCE else int(overlap >= 2)
        )
        focus = int(
            bool(
                re.search(
                    r"electric|energ|semiconductor|manufactur|automat|supply chain|sensor|grid|battery|robot|industrial|computing|数学|自动化|制造|计算机|电网|电池|基础设施|半导体|科学史|技术史",
                    title,
                    re.I,
                )
            )
        )
        return (
            not (target is not None and score >= 0 and inquiry.same_topic(target, title, summary)),
            target is not None and urlsplit(card[2]).netloc == urlsplit(target["url"]).netloc,
            last >= day(ts - 86400),
            -max(-2, min(2, score)),
            last,
            count,
            -novelty,
            -focus,
            -int(bool(study.BRIDGE.search(title))),
            digest(day(ts) + title),
        )

    candidates = sorted(
        (
            c
            for k in FEEDS
            for c in feeds.get(k, [])
            if c[0] == k
            and study.safe(c[1] + " " + c[3])
            and not study.NOISE.search(c[1])
            and digest(c[2]) not in blocked
            and digest(str(study.canonical(c[2]))) not in blocked
        ),
        key=rank,
    )

    def pick(group):
        for c in candidates:
            if c[0] not in group or any(x[0] == c[0] for x in chosen):
                continue
            if any(study.duplicate(c, x) for x in chosen + previous):
                continue
            chosen.append(c)
            return

    for group in study.SLOTS:
        pick(group)
    while len(chosen) < limit:
        size = len(chosen)
        pick(FEEDS)
        if len(chosen) == size:
            break
    return chosen


def local_only(db):
    # Keep the legacy switch intact for a rollback to the questions-only reader.
    return bool(flag(db, "study_local", flag(db, "local")))


def study_today(home, ts, ask=None):
    today = day(ts)
    with dbopen(home) as db:
        if flag(db, "pause") or flag(db, "no_read") or local_only(db):
            return "local"
        owner = flag(db, "owner")
        if not owner:
            return "unbound"
        if ask is None and not inquiry.binding(home, db):
            return "unbound"
        rows = db.execute("SELECT * FROM reading WHERE day=? ORDER BY id LIMIT 5", (today,)).fetchall()
        rows = [
            r
            for r in rows
            if r["topic"] in FEEDS
            and (ask is not None or urlsplit(r["url"]).netloc == urlsplit(FEEDS[r["topic"]]).netloc)
            and study.safe(r["title"] + " " + r["summary"])
        ]
        if not rows:
            return "empty"
        if not db.execute(
            "INSERT OR IGNORE INTO study_usage(day,status) VALUES(?,'reserved')", (today,)
        ).rowcount:
            return "done"
        rev = flag(db, "revision")
        cards = [(r["topic"], r["title"], r["url"], r["summary"]) for r in rows]
    try:
        notes, inputs, outputs = (ask or study.analyze)(home, cards)
        status = (
            "ok" if all(notes) and len(notes) == len(cards) else "partial" if any(notes) else "local"
        )
    except Exception:
        status, notes, inputs, outputs = "failed", [], 0, 0
    with dbopen(home) as db:
        if (
            rev != flag(db, "revision")
            or owner != flag(db, "owner")
            or (ask is None and not inquiry.binding(home, db))
            or flag(db, "pause")
            or flag(db, "no_read")
            or local_only(db)
        ):
            status = "discarded"
        else:
            for row, note in zip(rows, notes):
                if (
                    not note
                    or not db.execute(
                        "SELECT 1 FROM reading WHERE id=? AND url=?", (row["id"], row["url"])
                    ).fetchone()
                ):
                    continue
                claim, quote, limit, question, concept = note
                db.execute(
                    "INSERT OR REPLACE INTO study VALUES(?,?,?,?,?)",
                    (row["id"], claim, quote, limit, concept),
                )
                db.execute("UPDATE reading SET question=? WHERE id=?", (question, row["id"]))
        db.execute(
            "UPDATE study_usage SET status=?,inputs=?,outputs=? WHERE day=?",
            (status, inputs, outputs, today),
        )
    return status


def run(home, ts, reader=fetch, ask=None):
    status = _read(home, ts, reader, ask)
    if reader is fetch and ask is None and status != "done":
        from . import portrait
        for job in (inquiry.advance, calibration.weekly, portrait.review):
            try:
                job(home, ts)
            except Exception:
                with dbopen(home) as db:
                    db.execute(
                        "INSERT OR IGNORE INTO runs VALUES(?,?,?)", (day(ts), job.__name__, "failed")
                    )
    return status


def _read(home, ts, reader, ask):
    today = day(ts)
    with dbopen(home) as db:
        if flag(db, "pause") or flag(db, "no_read"):
            return "paused"
        if not db.execute("INSERT OR IGNORE INTO runs VALUES(?,'rss','reserved')", (today,)).rowcount:
            return "done"
        rev = flag(db, "revision")
    feeds = {}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        futures = {k: pool.submit(reader, k, ts) for k in FEEDS}
        for k, f in futures.items():
            try:
                feeds[k] = f.result()
            except Exception:
                continue
    with dbopen(home) as db:
        if rev != flag(db, "revision"):
            return "changed"
        cards = choose(db, feeds, ts)
        for c in cards:
            db.execute(
                "INSERT OR IGNORE INTO reading(day,topic,title,url,summary,question) VALUES(?,?,?,?,?,?)",
                (today, *c, ""),
            )
        status = f"{len(feeds)}源 {len(cards)}篇" if feeds else "unavailable"
        db.execute("UPDATE runs SET status=? WHERE day=? AND kind='rss'", (status, today))
    if cards:
        study_today(home, ts, ask)
    return status


def insight(db, q):
    # Only topic identifiers from the fixed vocabulary can enter the ordinary chat prompt.
    if (
        len(q) > 150
        or not study.interests_match(q)
        or flag(db, "pause")
        or flag(db, "no_read")
        or re.search(r"邮件|日历|忘掉|忘记|别提|不要|别再|隐私|删除|代码|密钥|凭据|@|https?:", q)
    ):
        return ""
    tags = study.concepts(q)
    if not tags:
        return ""
    for row in db.execute(
        "SELECT r.id,r.title,r.summary,s.concept FROM reading r JOIN study s ON r.id=s.article ORDER BY r.id DESC LIMIT 60"
    ):
        common = tags & study.concepts(row["title"] + " " + row["summary"] + " " + row["concept"])
        if common:
            return f"本人询及阅读时可提及「{sorted(common)[0]}」有一条相关的公开摘要，编号 #{row['id']}。如需核查，可用「阅读详情#{row['id']}」。未核对全文，勿推断其内容。"
    return ""


def listing(rows):
    return (
        "\n\n".join(
            f"#{r['id']} · {r['topic']} · {r['day']} · 仅摘要\n{r['title']}\n{r['question']}\n{r['url']}"
            for r in rows
        )
        or "没有匹配的阅读笔记。"
    )


def command(db, q, ts):
    if q in ("兴趣列表", "你最近对什么感兴趣"):
        return (
            study.interests(db)
            + "\n"
            + "\n".join(f"{k}　{v[2]} 篇，反馈 {v[0]:+d}" for k, v in ranking(db).items())
        )
    if q == "阅读状态":
        used = db.execute("SELECT * FROM study_usage ORDER BY day DESC LIMIT 1").fetchone()
        mode = (
            "暂停"
            if flag(db, "pause") or flag(db, "no_read")
            else "仅本地"
            if local_only(db)
            else "Flash 每日最多一批"
        )
        label = (
            {
                "ok": "完成",
                "partial": "部分完成",
                "local": "保留摘要",
                "failed": "失败，保留摘要",
                "reserved": "已预留",
                "discarded": "已丢弃",
            }.get(used["status"], "待核对")
            if used
            else ""
        )
        return (
            mode
            + "，每日最多 "
            + flag(db, "read_limit", "3")
            + " 篇。"
            + (
                f"\n{used['day']} · {label}，输入 {used['inputs']} / 输出 {used['outputs']} tokens"
                if used
                else ""
            )
        )
    if q.startswith("每天读"):
        setflag(db, "read_limit", {"三": "3", "四": "4", "五": "5"}[q[3]])
        return "已调整下一批阅读上限。"
    if q == "最近在读什么":
        rows = db.execute(
            "SELECT r.*,s.* FROM reading r JOIN study s ON s.article=r.id ORDER BY r.id DESC LIMIT 3"
        ).fetchall()
        if rows:
            return "最近读了几篇公开摘要，有几个问题想继续查证。\n\n" + "\n\n".join(
                f"#{x['id']} · {x['concept']}（{urlsplit(x['url']).netloc}）\n{x['claim']}\n{x['question']}"
                for x in rows
            )
    if q in ("阅读笔记", "最近在读什么"):
        return listing(db.execute("SELECT * FROM reading ORDER BY id DESC LIMIT 5"))
    search = SEARCH.fullmatch(q)
    if search:
        word = search[1].strip().lower()
        if len(word) < 2:
            return "请提供至少两个字的关键词。"
        return listing(
            db.execute(
                """SELECT r.* FROM reading r LEFT JOIN study s ON r.id=s.article
            WHERE instr(lower(r.title||r.topic||r.summary||coalesce(s.claim,'')||coalesce(s.concept,'')),?)>0
            ORDER BY r.id DESC LIMIT 5""",
                (word,),
            )
        )
    m = ACTION.fullmatch(q)
    if m:
        op, i = m.groups()
        row = db.execute(
            "SELECT r.*,s.* FROM reading r LEFT JOIN study s ON r.id=s.article WHERE r.id=?", (i,)
        ).fetchone()
        if not row:
            return "没有这个阅读编号。"
        if op == "阅读详情":
            header = f"#{row['id']} · {row['day']} · 仅阅读公开摘要，尚未核对全文。\n{row['title']}\n"
            if not row["claim"]:
                return header + row["summary"] + "\n" + row["question"] + "\n" + row["url"]
            return (
                header
                + f"摘要主张 · {row['claim']}\n原文依据 · {row['evidence'] or '摘要没有可核实的证据片段'}"
                + f"\n局限 · {row['limitation']}\n我还想了解 · {row['question']}"
                + study.related(db, row)
                + "\n"
                + row["url"]
            )
        if op == "移除阅读":
            db.execute("INSERT OR IGNORE INTO excluded VALUES(?)", (digest(row["url"]),))
            db.execute(
                "INSERT OR IGNORE INTO excluded VALUES(?)", (digest(str(study.canonical(row["url"]))),)
            )
            db.execute("DELETE FROM reading WHERE id=?", (i,))
            setflag(db, "revision", str(ts))
            return "笔记与反馈已移除，不再选取同一链接。"
        db.execute(
            "UPDATE reading SET score=? WHERE id=?", ({"多读": 1, "少读": -1, "撤销阅读反馈": 0}[op], i)
        )
        return "已调整该领域的探索优先级。"
    if q not in COMMANDS:
        raise ValueError("Unknown reading command")
    setflag(db, "revision", str(ts))
    setflag(
        db, "no_read" if "自主阅读" in q else "study_local", "1" if q.startswith(("暂停", "仅")) else ""
    )
    return "已设置「" + q + "」。"

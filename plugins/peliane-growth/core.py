"""Owner-only, revocable evidence. Never store chat text, model replies or tool traffic."""

import hashlib, json, re, sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from pathlib import Path
from functools import lru_cache
import importlib.util
from . import _tone

TZ = ZoneInfo("Asia/Shanghai")
BASE = (55, 75, 95, 80)
LIMITS = ((35, 80), (60, 90), (85, 100), (50, 100))
TAGS = {
    "求知": "教我|怎么理解|为什么|没懂|举例|推导",
    "项目": "项目|实现|编程|修复|部署|代码",
    "肯定": "谢谢|喜欢这个|讲得好|有帮助|验收通过",
    "纠偏": "理解错|说错|不对|再解释|没懂|算错",
    "轻松": "哈哈|开玩笑|有趣|好玩",
    "放慢": "累了|很累|加班|想休息|没精神",
}


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def day(ts):
    return datetime.fromtimestamp(ts, TZ).date().isoformat()


def scope(text, cwd):
    m = re.match(r"^【([\w .+-]{1,40})】\s*", text)
    if m:
        label = m[1].strip().casefold()
        return ("personal" if label == "个人" else "name:" + digest(label)), text[m.end() :]
    if cwd and Path(cwd).is_absolute() and Path(cwd) not in (Path.home(), Path("/")):
        return "path:" + digest(str(Path(cwd).resolve())), text
    return "personal", text


@contextmanager
def dbopen(home):
    p = home / "plugin-data/peliane-growth"
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    p.chmod(0o700)
    path = p / "growth.db"
    if not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    try:
        from . import experience, study, inquiry, portrait

        db.executescript(
            experience.SCHEMA
            + """
        CREATE TABLE IF NOT EXISTS flags(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT,at REAL,day TEXT,turn TEXT UNIQUE,tag TEXT,delta TEXT);
        CREATE INDEX IF NOT EXISTS recent ON signals(scope,at);
        CREATE TABLE IF NOT EXISTS diary(scope TEXT,day TEXT,tag TEXT,body TEXT,PRIMARY KEY(scope,day));
        CREATE TABLE IF NOT EXISTS runs(day TEXT,kind TEXT,status TEXT,PRIMARY KEY(day,kind));
        CREATE TABLE IF NOT EXISTS reading(id INTEGER PRIMARY KEY AUTOINCREMENT,day TEXT,topic TEXT,title TEXT,url TEXT UNIQUE,summary TEXT,question TEXT,score INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS excluded(hash TEXT PRIMARY KEY);
        """
        )
        db.executescript(study.SCHEMA + inquiry.SCHEMA + portrait.SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def flag(db, k, default=""):
    r = db.execute("SELECT v FROM flags WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def setflag(db, k, v):
    db.execute("INSERT OR REPLACE INTO flags VALUES(?,?)", (k, v))


@lru_cache(maxsize=8)
def component(home, relative):
    # Load pure helpers only. Neither register() nor the plugins' original schedulers run.
    p = home / "plugins" / relative
    approved = json.loads(Path(__file__).with_name("versions.json").read_text())
    if hashlib.sha256(p.read_bytes()).hexdigest() != approved[relative]:
        raise ValueError("Recheck upstream plugin version")
    spec = importlib.util.spec_from_file_location("growth_" + p.parent.name.replace("-", "_"), p)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mood(db, sc, ts):
    scores = list(BASE)
    for row in db.execute(
        "SELECT at,delta FROM signals WHERE scope=? AND at>? ORDER BY at", (sc, ts - 86400)
    ):
        decay = 2 ** (-max(0, ts - row["at"]) / 10800)
        for i, d in enumerate(json.loads(row["delta"])):
            scores[i] += decay * d
    return [round(min(hi, max(lo, x))) for x, (lo, hi) in zip(scores, LIMITS)]


def clear(db, sc):
    from .experience import purge

    purge(db, sc)
    db.execute("DELETE FROM calibration WHERE scope=?", (sc,))
    db.execute("DELETE FROM signals WHERE scope=?", (sc,))
    db.execute("DELETE FROM diary WHERE scope=?", (sc,))


def observe(home, db, sc, text, turn, ts, *, qq=False):
    if re.match(r"^(?:请帮我|请|帮我)?(?:忘掉|忘记|别再提|不再提起|更正[：: ]|纠正[：: ])", text):
        clear(db, sc)
        return
    if (
        flag(db, "pause")
        or flag(db, "no_mood")
        or not text
        or len(text) > 320
        or re.search(
            r"密码|验证码|邮件|邮箱|身份证|密钥|电话|银行卡|病历|日历|https?://|[@<>\n]|\d{8}|^(?:记住|待办|关注|长期记住|项目进度|/|\[)",
            text,
        )
    ):
        return
    mode = _tone.decide(text)
    # Ambiguous, quoted or conflicting language never becomes a daily signal.
    if mode in ("external", "contrast", "uncertain", "mixed", "task", "repair", "listen", "quiet"):
        return
    tag = next(
        (k for k in ("纠偏", "放慢", "求知", "项目", "轻松", "肯定") if re.search(TAGS[k], text)), None
    )
    if mode == "care":
        tag = "放慢"
    elif mode == "thanks" and tag == "轻松":
        tag = "肯定"
    if not tag:
        return
    hints = component(home, "mood-engine/__init__.py").evaluate_heuristic_deltas(text)
    delta = {
        "纠偏": [0, 2, 3, 7],
        "放慢": [-9, 5, 2, -2],
        "求知": [3, 1, 2, 5],
        "项目": [1, 0, 0, 8],
        "肯定": [4, 5, 1, 0],
        "轻松": [6, 4, 0, -10],
    }[tag]
    for i, k in enumerate(("e_delta", "w_delta", "p_delta", "f_delta")):
        delta[i] += 2 * max(0, hints[k])
    db.execute(
        "INSERT OR IGNORE INTO signals(scope,at,day,turn,tag,delta) VALUES(?,?,?,?,?,?)",
        (sc, ts, day(ts - 3 * 3600 if qq else ts), digest(turn), tag, json.dumps(delta)),
    )
    if mode:
        return  # partner-style supplies the single transient cue.
    energy, warmth, patience, focus = mood(db, sc, ts)
    hint = (
        "语气放缓，少问一句。"
        if energy < 50
        else "保持轻松自然。"
        if focus < 75
        else "专注具体证据，简洁交代结果。"
        if focus > 85
        else "语气温暖克制。"
        if warmth >= 80
        else ""
    )
    if hint:
        return {"context": "Péliane 表达建议，仅本轮，服从用户当前要求。" + hint}


def reflect(home, db, ts, ask=None):
    from .reflection import expire, daily

    today = day(ts)
    from . import portrait
    portrait.expire(db, ts)
    expire(db, ts)
    if flag(db, "pause") or flag(db, "no_reflect"):
        return
    if db.execute("SELECT 1 FROM runs WHERE day=? AND kind='reflect'", (today,)).fetchone():
        return
    rows = db.execute(
        """SELECT scope,day,tag,count(*) AS n FROM signals WHERE day<? AND at>=? AND NOT EXISTS (SELECT 1 FROM diary d WHERE d.scope=signals.scope AND d.day=signals.day)
         GROUP BY scope,day,tag ORDER BY n DESC,tag""",
        (today, ts - 7 * 86400),
    ).fetchall()
    groups = {}
    for row in rows:
        groups.setdefault((row["scope"], row["day"]), {})[row["tag"]] = row["n"]
    for (sc, date), counts in groups.items():
        tag = "纠偏" if counts.get("纠偏", 0) >= 2 else next(iter(counts))
        state = component(home, "dreamer/dream_engine.py").measured_mood(
            dict(
                message_count=sum(counts.values()),
                sentiment={"thanks": counts.get("肯定", 0), "problems": counts.get("纠偏", 0)},
            )
        )
        detail = "、".join(f"{k} {v} 次" for k, v in counts.items())
        feel = (
            "交流较顺畅"
            if state.startswith("flowing")
            else "需要再核对"
            if "纠偏" in counts
            else "节奏平稳"
        )
        body = f"{date} 共同经历（仅按表达标记统计）\n{detail}。\n暂定判断为{feel}。没有明确结果，暂不调整。"
        db.execute("INSERT OR IGNORE INTO diary VALUES(?,?,?,?)", (sc, date, tag, body))
    db.execute("INSERT INTO runs VALUES(?,?,?)", (today, "reflect", str(len(groups))))
    daily(home, db, ts, ask)


COMMANDS = {
    "自我认知",
    "成长状态",
    "查看心情",
    "成长日记",
    "查看反思",
    "撤销上次成长",
    "清空成长记录",
    "暂停成长",
    "恢复成长",
    "人格校准",
    "成长帮助",
}


def command(home, db, sc, q, ts):
    if q == "自我认知":
        intro = "我是 Péliane，你的长期搭档。我会耐心解释，也会说明自己的判断和疑虑。"
        top = db.execute(
            "SELECT tag,count(*) AS n FROM signals WHERE scope=? AND at>=? GROUP BY tag ORDER BY n DESC,max(at) DESC LIMIT 1",
            (sc, ts - 30 * 86400),
        ).fetchone()
        if not top or top[1] < 2:
            return intro + "还没有足够的重复线索来调整表达。"
        return (
            intro
            + f"本范围近 30 天出现过 {top[1]} 次「{top[0]}」线索。仅作观察，实际试调请查看「反思状态」。"
        )
    if q == "成长帮助":
        return "可用「成长总览」「互动依据」「撤回互动#编号」「仅本地成长」「反思状态」「反思依据」「撤回反思依据#编号」「仅本地反思」「自我认知」「查看心情」「成长日记」「阅读目标」「当前观点」「观点依据」「观点演化」「成长用量」「每周校准」「人格校准」「撤销上次成长」「清空成长记录」「阅读笔记」「兴趣列表」「暂停成长」。项目用【项目名】前缀。"
    if q in ("暂停成长", "恢复成长"):
        db.execute("DELETE FROM flow")
        setflag(db, "pause", "1" if q == "暂停成长" else "")
        setflag(db, "revision", str(ts))
        return "已" + q + "（全局）。不会改变主动推送开关。"
    if q == "清空成长记录":
        clear(db, sc)
        return "本范围的互动标记和反思已清空。阅读笔记、原聊天与长期记忆各自保留。"
    if q == "撤销上次成长":
        r = db.execute(
            "SELECT id,day,at FROM signals WHERE scope=? ORDER BY id DESC LIMIT 1", (sc,)
        ).fetchone()
        from .experience import remove

        event = db.execute(
            "SELECT *,COALESCE(answered,at) AS latest FROM evidence WHERE scope=? ORDER BY latest DESC,id DESC LIMIT 1",
            (sc,),
        ).fetchone()
        if event and (not r or event["latest"] >= r["at"]):
            remove(db, event)
            return "已撤销最近的反思依据及关联试调。"
        if not r:
            return "本范围没有可撤销的互动标记。"
        from .panel import withdraw_signal
        withdraw_signal(db, sc, r[0])
        return "已撤销最近一次互动标记及其当日反思。"
    if q == "人格校准":
        text = (home / "SOUL.md").read_text()
        checks = ["Péliane", "长期搭档", "耐心", "判断", "不虚构"]
        missing = [s for s in checks if s not in text]
        return (
            (
                "核心文件与启用时一致。"
                if digest(text) == flag(db, "soul")
                else "核心文件与启用时有差异。"
            )
            + ("建议人工复核这些锚点：" + "、".join(missing) if missing else "五项文字锚点齐全。")
            + "仅检查，未改写。"
        )
    if q in ("成长日记", "查看反思"):
        from .reflection import journal

        return journal(db, sc, ts)
    scores = mood(db, sc, ts)
    return (
        ("成长已暂停。" if flag(db, "pause") else "成长运行中。")
        + "当前表达状态（模拟）\n"
        + "，".join(f"{a} {b}" for a, b in zip(["活跃", "亲切", "耐心", "专注"], scores))
        + "。\n"
        + str(db.execute("SELECT count(*) FROM signals WHERE scope=?", (sc,)).fetchone()[0])
        + " 条近期互动标记。"
    )

"""Match an observed answer to the owner's next explicit reply, without retaining either."""

import re
from .core import digest, day, flag, setflag
from . import _tone

DAY = 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS flow(session TEXT PRIMARY KEY,turn TEXT,scope TEXT,task TEXT,at REAL,ready INTEGER);
CREATE TABLE IF NOT EXISTS evidence(
 id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT, session TEXT, turn TEXT UNIQUE,
 task TEXT, method TEXT, at REAL, outcome TEXT DEFAULT '', feedback TEXT UNIQUE, answered REAL, date TEXT);
CREATE INDEX IF NOT EXISTS evdates ON evidence(scope,date);
CREATE TABLE IF NOT EXISTS experiments(scope TEXT,task TEXT,method TEXT,first_id INTEGER,last_id INTEGER,
 start REAL,until REAL,PRIMARY KEY(scope,task));
CREATE TABLE IF NOT EXISTS insights(scope TEXT,date TEXT,body TEXT,PRIMARY KEY(scope,date));
CREATE TABLE IF NOT EXISTS reflection_usage(date TEXT PRIMARY KEY,status TEXT,inputs INTEGER,outputs INTEGER);
"""
# Only observations, never a list of formats the model must choose from.
VOICE = {"、".join((length, ending, decoration))
         for length in ("短回应", "展开回应")
         for ending in ("自然停顿", "句号收尾", "其他标点")
         for decoration in ("配表情", "纯文字")}
METHODS = {
    "闲聊": dict.fromkeys(VOICE),
    "讲授": {
        "例子": r"举(?:个|一个)?(?:具体的|简单的)?例子|比如|例如|举例|假设你",
        "定义": r"定义[为是指：:]|定义如下|按定义|所谓.{1,15}是指",
        "类比": r"打个比方|就像|类比|想象一下",
        "推导": r"推导[：:如过]|由此可得|代入.{0,8}得",
    },
    "项目": {
        "验证": r"测试结果|验证结果|回归测试|测试通过|验证通过",
        "步骤": r"第一步|步骤一|步骤 1|^1[.、] .{1,48}\n2[.、] ",
        "对比": r"方案一|方案 A|对比结果|优缺点",
    },
}
GUIDANCE = {
    "例子": "讲解中配一个短例子。",
    "定义": "讲清关键定义。",
    "类比": "用一个贴切的类比。",
    "推导": "保留关键推导步骤。",
    "验证": "交代验证方法和结果。",
    "步骤": "按操作顺序分步说明。",
    "对比": "简短比较可选方案的取舍。",
}
PRIVATE = re.compile(
    r"密码|验证码|邮件|邮箱|身份证|密钥|电话|银行卡|病历|日历|https?://|[@<>\n]|\d{8}|^(?:记住|待办|关注|长期记住|项目进度|/|\[)"
)
COMMANDS = {"反思依据", "反思状态", "仅本地反思", "恢复深度反思", "停止反思试调"}
DELETE = re.compile(r"撤回反思依据[ #]*(\d{1,10})")


def voice_enabled(db):
    return not any(flag(db, key) for key in ("pause", "no_reflect", "no_portrait", "no_style"))


def voice_sample(answer):
    if not isinstance(answer, str) or len(answer) > 240 or PRIVATE.search(answer.replace("\n", " ")):
        return ""
    plain = _tone.PICTOGRAPH.sub("", answer).replace("\ufe0f", "").replace("\u200d", "").strip()
    if not plain or re.search(r"[「“`]|https?://|^#|^>|^[-*] ", plain, re.M):
        return ""
    length = "短回应" if len(plain) <= 24 else "展开回应"
    ending = "自然停顿"
    if plain.endswith(("。", ".")):
        ending = "句号收尾"
    elif plain.endswith(tuple("？！?!…～~，,")):
        ending = "其他标点"
    return "、".join((length, ending, "配表情" if _tone.PICTOGRAPH.search(answer) else "纯文字"))


def voice_feedback(text):
    q = re.sub(r"[，,。！! ]", "", text)
    if re.fullmatch(r"(?:我)?(?:很|挺)?喜欢(?:你)?(?:刚才|这次)?(?:这样|这么|这种)(?:说话|说|聊|回|回复|的语气|语气|的说法|的表达|的回复|的风格)", q):
        return "明确有帮助"
    if re.fullmatch(r"(?:刚才|这次|这样|这么|刚才这样)(?:说话|说|回复|回|聊|的语气|的表达|的说法|的回复)(?:就|很|更|挺|好)?(?:自然|舒服|好听|合适|很好|好|不错)了?", q):
        return "明确有帮助"
    if re.fullmatch(
        r"(?:你刚才|你|刚才|这次|这样|这么)?(?:说话|说|回|回复|语气|的语气|的回复|的说法|听起来)"
        r"(?:还是|有点|太|很|挺)?(?:生硬|僵硬|像客服|不自然|正式|刻意|机械|别扭)了?"
        r"|我?不喜欢你?(?:这样|这么|这种)(?:说话|说|回|回复|语气|的语气|的说法)", q
    ):
        return "未奏效"
    return ""


def casual(text):
    return (len(text) <= 120 and _tone.decide(text) in ("", "thanks", "quiet", "uncertain")
            and not re.search(r"帮我|请写|正式|写一|原样|逐字|分析|整理|翻译|只输出|设置|画像|撤回|指令|表情|标点|句号|emoji|短点|详细点|多用|少用|以后|这次|别用|不要|不能|必须", text, re.I))


def voice_hint(db, sc, ts):
    current = trial(db, sc, "闲聊", ts)
    if current and current["method"] in VOICE:
        return ("你有几次在闲聊中得到肯定，当时的表达特点是" + current["method"]
                + "。原因还不确定。结合眼下的语境自由尝试，也可以换一种说法。明确偏好优先。")
    return ""


def classify(text):
    if re.search(r"教我|讲解|怎么理解|为什么|没懂|举例|例子|推导|定义|解释一下|讲一下|打个比方", text):
        return "讲授"
    if re.search(r"项目|实现|编程|修复|部署|代码|测试|调试", text):
        return "项目"
    return ""


def strategy(task, answer):
    if not isinstance(answer, str) or re.search(r"验证码|密钥|邮件原文|私人日历", answer):
        return ""
    if task == "闲聊":
        return voice_sample(answer)
    clean = re.sub(r"\x60{3}[\s\S]*?\x60{3}|^>.*$", "", answer[:3000], flags=re.M)
    hits = []
    for name, pattern in METHODS.get(task, {}).items():
        m = re.search(pattern, clean, re.M)
        if m and not re.search(
            r"不|没有|不用|无需|别|跳过|如果|下次", clean[max(0, m.start() - 5) : m.start()]
        ):
            hits.append((m.start(), name))
    return hits[0][1] if len(hits) == 1 else ""


def response(text, task, method):
    # Only a direct, affirmative or corrective owner reply can supply an outcome.
    q = re.sub(r"[，,。！! ]", "", text)
    if (
        re.fullmatch(
            r"(?:我|这次|现在|这下|这回|终于|真的|已经|完全|总算)*(?:听懂了|看懂了|明白了|理解了|懂了)(?:谢谢你?)?",
            q,
        )
        and task == "讲授"
    ):
        return "明确理解"
    if (
        re.fullmatch(r"(?:这次|现在|已经)?(?:测试通过了?|验收通过了?|问题解决了|修好了|跑通了)", q)
        and task == "项目"
    ):
        return "确认通过"
    if re.fullmatch(
        r"(?:我|这次|还是|仍然|依然|完全)*(?:没懂|没听懂|没看懂|不明白|不理解|没理解|没解决|不对|没用|不管用|测试失败了?|没通过)(?:请?(?:再讲一次|换个说法|换个例子|举个例子|再解释一下))?",
        q,
    ):
        return "未奏效"
    if re.fullmatch(
        r"(?:这个|这种|这次的)?" + method + r"(?:很有帮助|有帮助|很清楚|讲得好|让我明白了)", q
    ):
        return "明确有帮助"
    if re.fullmatch(r"(?:这个|这种|这次的)?" + method + r"(?:没用|不好|没帮助|不合适|没看懂)", q):
        return "未奏效"
    return ""


def invalidate(db, sc, date, evidence_id):
    if date:
        db.execute("DELETE FROM insights WHERE scope=? AND date=?", (sc, date))
    db.execute("DELETE FROM experiments WHERE scope=? AND (first_id=? OR last_id=?)",
               (sc, evidence_id, evidence_id))


def remove(db, row):
    invalidate(db, row["scope"], row["date"], row["id"])
    for key in (row["turn"], row["feedback"]):
        r = db.execute(
            "SELECT day FROM signals WHERE scope=? AND turn=?", (row["scope"], key)
        ).fetchone()
        if r:
            db.execute("DELETE FROM diary WHERE scope=? AND day=?", (row["scope"], r[0]))
            db.execute("DELETE FROM signals WHERE turn=?", (key,))
    db.execute("DELETE FROM evidence WHERE id=?", (row["id"],))
    db.execute("DELETE FROM flow WHERE session=? AND turn=?", (row["session"], row["turn"]))


def purge(db, sc):
    for table in ("flow", "evidence", "experiments", "insights"):
        db.execute("DELETE FROM " + table + " WHERE scope=?", (sc,))


def begin(db, sc, sid, turn, text, ts, command=False, *, qq=False):
    session, key = digest(sid), digest(sid + "|" + turn)
    prev = db.execute("SELECT * FROM flow WHERE session=?", (session,)).fetchone()
    if prev and prev["turn"] == key:
        return None
    db.execute("DELETE FROM flow WHERE session=? OR at<?", (session, ts - 1800))
    if command or flag(db, "pause") or flag(db, "no_reflect") or not text or len(text) > 320 or PRIVATE.search(text):
        return None
    feedback = voice_feedback(text)
    task = classify(text)
    if not feedback and casual(text) and voice_enabled(db):
        if not task or (task == "项目" and _tone.SUCCESS.search(text)
                        and not re.search(r"下一步|接下来|怎么|[?？]|修复|部署|实现", text)):
            task = "闲聊"
    if prev and prev["scope"] == sc and prev["ready"] and 0 <= ts - prev["at"] <= 1800:
        # For casual turns only the pending descriptor lives in flow for 30 minutes.
        # Persist an observation only when the owner actually comments on the wording.
        if prev["task"] in VOICE and feedback and voice_enabled(db):
            db.execute("""INSERT OR IGNORE INTO evidence(scope,session,turn,task,method,at,
                outcome,feedback,answered,date) VALUES(?,?,?,'闲聊',?,?,?,?,?,?)""",
                (sc, session, prev["turn"], prev["task"], prev["at"], feedback, key, ts, day(ts - 3 * 3600 if qq else ts)))
            if feedback == "未奏效":
                db.execute("UPDATE experiments SET until=? WHERE scope=? AND task='闲聊' AND until>?",
                           (ts, sc, ts))
            return None
        row = db.execute(
            "SELECT * FROM evidence WHERE turn=? AND feedback IS NULL", (prev["turn"],)
        ).fetchone()
        if row:
            outcome = response(text, row["task"], row["method"])
            if outcome:
                db.execute(
                    "UPDATE evidence SET feedback=?,outcome=?,answered=?,date=? WHERE id=?",
                    (key, outcome, ts, day(ts - 3 * 3600 if qq else ts), row["id"]),
                )
                if outcome == "未奏效":
                    task = row["task"]
                    db.execute(
                        "UPDATE experiments SET until=? WHERE scope=? AND task=? AND until>?",
                        (ts, sc, task, ts),
                    )
                else:
                    task = ""
    if not task or re.match(
        r"^(?:以后|今后|从现在起|请记住|别记|不要记|查看|暂停|恢复|停止|清空|撤销|开启)", text
    ):
        return None
    db.execute("INSERT INTO flow VALUES(?,?,?,?,?,0)", (session, key, sc, task, ts))
    if re.search(
        r"举例|例子|定义|推导|类比|验证|步骤|对比|先|不要|别|只|这次|以后|必须|换|没懂|没理解|不对|不明白|不理解|用.{0,8}(?:方式|方法)",
        text,
    ):
        return None
    if task == "闲聊":
        from .portrait import conversation_hint
        return conversation_hint(db, sc, text, ts) or None
    active = trial(db, sc, task, ts)
    if active:
        return "仅在符合本人当前要求和已确认偏好时尝试，若冲突则忽略。" + GUIDANCE[active["method"]]


def finish(db, sid, turn, answer, ts):
    key = digest(sid + "|" + turn)
    row = db.execute(
        "SELECT * FROM flow WHERE session=? AND turn=? AND ready=0", (digest(sid), key)
    ).fetchone()
    if not row or flag(db, "pause") or flag(db, "no_reflect") or not 0 <= ts - row["at"] <= 1800:
        return
    method = strategy(row["task"], answer)
    if row["task"] == "闲聊":
        if method and voice_enabled(db):
            db.execute("UPDATE flow SET ready=1,task=?,at=? WHERE turn=?", (method, ts, key))
        else:
            db.execute("DELETE FROM flow WHERE turn=?", (key,))
        return
    db.execute("UPDATE flow SET ready=1,at=? WHERE turn=?", (ts, key))
    if method:
        db.execute(
            "INSERT OR IGNORE INTO evidence(scope,session,turn,task,method,at) VALUES(?,?,?,?,?,?)",
            (row["scope"], row["session"], key, row["task"], method, ts),
        )


def trial(db, sc, task, ts):
    if task == "闲聊" and not voice_enabled(db):
        return None
    return db.execute(
        """SELECT x.* FROM experiments x JOIN evidence a ON a.id=x.first_id
        JOIN evidence b ON b.id=x.last_id WHERE x.scope=? AND x.task=? AND x.start<=? AND x.until>?
        AND a.at>=? AND b.at>=? AND a.date!=b.date""",
        (sc, task, ts, ts, ts - 30 * DAY, ts - 30 * DAY),
    ).fetchone()


def promote(db, ts):
    seen = {}
    for row in db.execute(
        """SELECT * FROM evidence WHERE date<? AND answered>=?
                AND outcome IN ('未奏效','明确理解','明确有帮助','确认通过')
                ORDER BY answered DESC,id DESC""",
        (day(ts), ts - 14 * DAY),
    ):
        sc, task, method = row["scope"], row["task"], row["method"]
        if task == "闲聊" and not voice_enabled(db):
            continue
        key = (sc, task)
        if key in seen and seen[key] is None:
            continue
        if row["outcome"] == "未奏效":
            seen[key] = None
            continue
        latest = seen.setdefault(key, row)
        if latest["method"] != method or latest["date"] == row["date"]:
            continue
        seen[key] = None
        prior = db.execute("SELECT start FROM experiments WHERE scope=? AND task=?", key).fetchone()
        if prior and (ts - prior[0] < 7 * DAY or row["answered"] <= prior[0]):
            continue
        # Even replies received earlier today can veto a pending trial.
        if db.execute(
            "SELECT 1 FROM evidence WHERE scope=? AND task=? AND outcome='未奏效' AND answered>=?",
            (sc, task, row["answered"]),
        ).fetchone():
            continue
        db.execute(
            "INSERT OR REPLACE INTO experiments VALUES(?,?,?,?,?,?,?)",
            (sc, task, method, row["id"], latest["id"], ts, ts + 7 * DAY),
        )


def command(db, sc, q, ts):
    match = DELETE.fullmatch(q)
    if match:
        row = db.execute("SELECT * FROM evidence WHERE scope=? AND id=?", (sc, match[1])).fetchone()
        if not row:
            return "本范围没有这条依据。"
        remove(db, row)
        return "已撤回这条依据及其关联反思和试调。"
    if q == "反思依据":
        return (
            "\n".join(
                f"#{r['id']} {day(r['at'])} {r['task']} · {r['method']} · {r['outcome'] or '未确认'}"
                for r in db.execute(
                    "SELECT * FROM evidence WHERE scope=? AND at>=? ORDER BY id DESC LIMIT 8",
                    (sc, ts - 30 * DAY),
                )
            )
            or "暂无可核对的反思依据。"
        )
    if q == "停止反思试调":
        for task in METHODS:
            db.execute(
                "INSERT OR REPLACE INTO experiments VALUES(?,?,?,0,0,?,?)", (sc, task, "", ts, ts)
            )
        return "本范围的反思试调已停止，原偏好不变。"
    if q in ("仅本地反思", "恢复深度反思"):
        setflag(db, "reflect_local", "1" if q == "仅本地反思" else "")
        setflag(db, "revision", str(ts))
        return "已设置「" + q + "」，不改变阅读和总开关。"
    items = [
        f"{task} · {x['method']}，依据 #{x['first_id']}、#{x['last_id']}，至 {day(x['until'])}"
        for task in METHODS
        if (x := trial(db, sc, task, ts))
    ]
    usage = db.execute("SELECT * FROM reflection_usage ORDER BY date DESC LIMIT 1").fetchone()
    meter = ""
    if usage:
        state = {
            "ok": "完成",
            "failed": "失败，已本地整理",
            "local": "已本地整理",
            "reserved": "已预留",
            "discarded": "结果已丢弃",
        }[usage["status"]]
        meter = f"\n{usage['date']} {state}。已知用量为输入 {usage['inputs']}、输出 {usage['outputs']} tokens。"
    return (
        (
            "已暂停"
            if flag(db, "pause") or flag(db, "no_reflect")
            else "仅本地反思"
            if flag(db, "reflect_local")
            else "每日最多一次 Flash 脱敏反思"
        )
        + "。\n"
        + ("\n".join(items) or "本范围没有反思试调。")
        + meter
    )

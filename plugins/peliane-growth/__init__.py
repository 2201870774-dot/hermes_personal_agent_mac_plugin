"""The authenticated chat adapter. No background thread and no outbound tool."""

import re, time, threading
from . import qq_day, core, reading, experience, _tone, inquiry, calibration, panel, portrait, community, exchange, storage, profile_card, agent_profile


from ._owner import OwnerGate, message_body


def register(ctx):
    gate = OwnerGate(ctx)

    def boundary(event, gateway, session_store, **kw):
        qq_day.rotate(event, gateway, session_store, gate.owner, time.time())

    ctx.register_hook("pre_gateway_dispatch", boundary)
    pending = {}
    q_streaks = {}
    lock = threading.Lock()

    def before(
        session_id="", turn_id="", platform="", user_message="", parent_session_id="", sender_id="", **kw
    ):
        if not gate.interactive(session_id, turn_id, parent_session_id, user_message):
            return
        wire = user_message.strip()
        text = message_body(wire, sender_id) if platform == "onebot" else wire
        if not text:
            return
        clean = re.sub(r"^p[eé]liane[,，、：:\s]+", "", text, flags=re.I)
        ok = gate.authorize(platform, sender_id, wire)
        sc, q = core.scope(clean, ctx.session_cwd() if ok and platform not in ("onebot", "feishu") else "")
        q = q.rstrip("。！!").strip()
        if q.rstrip("？?") in ("最近在读什么", "你最近对什么感兴趣", "你在研究什么"):
            q = q.rstrip("？?")
        special = q in experience.COMMANDS or experience.DELETE.fullmatch(q)
        cmd = (
            special
            or exchange.accepts(q)
            or community.accepts(q)
            or portrait.accepts(q)
            or panel.accepts(q)
            or q in inquiry.COMMANDS
            or q in core.COMMANDS
            or q in reading.COMMANDS
            or reading.ACTION.fullmatch(q)
            or reading.SEARCH.fullmatch(q)
        )
        if not ok:
            if cmd:
                return {"action": "block", "message": "成长设置仅供本人交互会话使用。"}
            return
        home = ctx.state.data_dir.parent.parent
        ts = time.time()
        try:
            if exchange.accepts(q):
                with core.dbopen(home) as db:
                    if not gate.owner or core.flag(db,"owner")!=gate.owner:
                        raise PermissionError("owner")
                return {"action":"block","message":exchange.command(home,q,ts)}
            with core.dbopen(home) as db:
                if core.flag(db, "owner") != ctx.get_config("qq_owner_hash", "") or not core.flag(
                    db, "owner"
                ):
                    raise ValueError("binding")
                if community.accepts(q):
                    return {"action": "block", "message": community.command(home, db, q, ts)}
                mode = _tone.decide(q)
                transient = mode in (
                    "external",
                    "uncertain",
                    "mixed",
                    "listen",
                    "quiet",
                    "contrast",
                    "care",
                )
                hint = experience.begin(
                    db, sc, session_id, turn_id, q, ts, cmd or (transient and mode not in ("uncertain", "quiet")),
                    qq=platform in ("onebot", "feishu"),
                )
                if portrait.accepts(q):
                    return {"action":"block","message":portrait.command(db,sc,q,ts)}
                if panel.accepts(q):
                    return {"action": "block", "message": panel.command(home, db, sc, q, ts)}
                if q in inquiry.COMMANDS:
                    output = (
                        calibration.show(db, sc, ts) if q == "每周校准" else inquiry.command(db, q, ts)
                    )
                    return {"action": "block", "message": output}
                if special:
                    return {"action": "block", "message": experience.command(db, sc, q, ts)}
                if not cmd:
                    if db.execute(
                        "SELECT 1 FROM flow WHERE turn=? AND ready=0",
                        (core.digest(session_id + "|" + turn_id),),
                    ).fetchone():
                        with lock:
                            if len(pending) >= 128:
                                pending.pop(next(iter(pending)))
                            pending[(session_id, turn_id)] = time.monotonic()
                    portrait.observe(db,sc,q,ts,session_id)
                    out = core.observe(home, db, sc, q, session_id + "|" + turn_id, ts, qq=platform in ("onebot", "feishu"))
                    if not transient and mode not in ("task", "repair"):
                        hint = (hint or "") + reading.insight(db, q) + portrait.hint(db,sc,q,ts)
                    elif mode not in ("quiet", "uncertain"):
                        hint = ""
                    if mode not in ("task", "repair") and session_id:
                        with lock:
                            q_streak = q_streaks.get(session_id, 0)
                        if q_streak > 0:
                            hint = (hint or "") + _tone.question_cooldown_hint(q_streak)
                    if hint:
                        return {"context": (out or {}).get("context", "") + hint}
                    return out
                output = (
                    core.command(home, db, sc, q, ts)
                    if q in core.COMMANDS
                    else reading.command(db, q, ts)
                )
                if q in ("暂停成长", "恢复成长"):
                    output += " 同时控制自动偏好学习，保留单项开关。"
                if q == "成长状态":
                    output += "\n反思 · " + experience.command(db, sc, "反思状态", ts)
                    output += (
                        "\n自主阅读"
                        + ("暂停" if core.flag(db, "pause") or core.flag(db, "no_read") else "开启")
                        + "，"
                        + ("本地模式。" if reading.local_only(db) else "公开摘要可用于 Flash 研读。")
                    )
        except Exception:
            if not cmd:
                return
            output = "成长模块未确认改动，请检查插件版本和身份绑定。"
        return {"action": "block", "message": output}

    def after(session_id="", turn_id="", assistant_response="", **kw):
        with lock:
            started = pending.pop((session_id, turn_id), None)
            if session_id and assistant_response:
                if _tone.has_question(assistant_response):
                    if len(q_streaks) >= 128 and session_id not in q_streaks:
                        q_streaks.pop(next(iter(q_streaks)))
                    q_streaks[session_id] = min(4, q_streaks.get(session_id, 0) + 1)
                else:
                    q_streaks.pop(session_id, None)
        if started is None or time.monotonic() - started > 1800 or not assistant_response:
            return
        try:
            with core.dbopen(ctx.state.data_dir.parent.parent) as db:
                if core.flag(db, "owner") and core.flag(db, "owner") == gate.owner:
                    experience.finish(db, session_id, turn_id, assistant_response, time.time())
        except Exception:
            return

    def guard(tool_name="", args=None, **kw):
        if tool_name.startswith("dream_") or re.search(
            r"plugin-data[/\\]peliane-growth|peliane-agentschat|peliane-meyo\.key|community_skills\.py", str(args), re.I
        ):
            return {"action": "block", "message": "请用本人限定的成长命令。"}

    ctx.register_hook("pre_llm_call", before)
    ctx.register_hook("post_llm_call", after)
    ctx.register_hook("pre_tool_call", guard)

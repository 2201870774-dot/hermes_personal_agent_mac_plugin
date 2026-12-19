"""Owner-only proactive contact settings. No scheduler or network in chat hooks."""
from . import desk,pulse
import re
import time


from ._owner import OwnerGate, message_body


def register(ctx):
    gate = OwnerGate(ctx)

    def before(session_id="",turn_id="",platform="",sender_id="",parent_session_id="",user_message="",**kw):
        if not gate.interactive(session_id, turn_id, parent_session_id, user_message):
            return
        wire = user_message.strip()
        text = message_body(wire, sender_id) if platform == "onebot" else wire
        if not text:
            return
        cmd=re.sub(r"^p[eé]liane[，,、：:\s]+","",text,flags=re.I).rstrip("。！!").strip()
        operation=desk.operation(cmd)
        safe = cmd in ("事务状态","查看事务","查看项目进度","事务帮助","主动联系状态","查看主动预演",
                       "分享候选","联系反馈","查看提醒摘要","主动联系帮助","查看关注","关注帮助","为什么没联系我",
                       "今天别打扰我","别再主动找我","暂停主动联系")
        allowed = gate.authorize(platform,sender_id,wire,allow_empty=safe)
        if not operation:
            if allowed and cmd:
                try:
                    return pulse.observe(ctx.state.data_dir.parent.parent,cmd,time.time(),platform in ("onebot","feishu"))
                except Exception:
                    return None
            return None
        reply="这项设置只在本人私聊或本机交互会话开放。"
        if allowed:
            try:
                home=ctx.state.data_dir.parent.parent
                reply=desk.control(home,cmd,time.time())
            except Exception:
                reply="本次设置未确认。请稍后用「主动联系状态」核对。"
        return {"action":"block","message":reply}

    def guard(tool_name="",args=None,**kw):
        if re.search(r"plugin-data[/\\]peliane-contact",str(args),re.I):
            return {"action":"block","message":"请通过主动联系设置管理私聊授权和本地预演。"}
    ctx.register_hook("pre_tool_call",guard)
    ctx.register_hook("pre_llm_call",before)

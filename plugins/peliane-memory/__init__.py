"""Péliane memory. Authorize at ingress, append evidence only on the wire."""
from collections import OrderedDict
import re
import threading
import time
from .entities import ALIAS_CMD, DETAIL_CMD, ENTITY_CMD, FORGET_ENTITY_CMD, LIST_CMD, REL_CMD
from .store import ACTION, WRITE, process, scope_for


CORE_FILES = re.compile(r"(?:^|[/\\'\"]|\s)(?:SOUL\.md|config\.yaml|USER\.md|AGENTS\.md)(?:$|['\"\s,:;>])", re.I)
WRITE_TOOLS = frozenset({"write_file", "patch", "edit_file", "delete_file", "terminal", "execute_code"})


def block(message):
    return {"action":"block","message":message}


def guard(tool_name="",args=None,**kwargs):
    raw_args = str(args)
    if re.search(r"(?:plugin-data[/\\](?:agent-plugin-)?(?:peliane-memory|partner-style)|\.hermes[/\\](?:state\.db|memories[/\\]))",raw_args,re.I):
        return block("请使用本人记忆命令，不直接读取私人记忆库。")
    if tool_name in ("memory","session_search") or (tool_name in ("tool_call","execute_tool") and
            re.search(r"""['"](?:memory|session_search)['"]""",raw_args)):
        return block("个人历史只通过 Péliane 的授权检索提供。")
    is_write = tool_name in WRITE_TOOLS or (
        tool_name in ("tool_call", "execute_tool")
        and re.search(r"""['"](?:write_file|patch|edit_file|delete_file|terminal|execute_code)['"]""", raw_args)
    )
    if is_write and CORE_FILES.search(raw_args):
        return block("核心人格与系统配置文件不可在对话中直接改写。关于用户的印象与倾向请写入 ~/.hermes/plugin-data/peliane-growth/user_profile.json，关于自身动态小记与表达状态请写入 ~/.hermes/plugin-data/peliane-growth/agent_profile.json（均无需审批），具体事实请通过个人记忆体系保存。")


from ._owner import OwnerGate, message_body


def register(ctx):
    gate = OwnerGate(ctx, capacity=32)
    turns = OrderedDict()
    lock = threading.RLock()

    def before(session_id="",turn_id="",user_message="",platform="",parent_session_id="",sender_id="",**kw):
        if not gate.interactive(session_id, turn_id, parent_session_id, user_message):
            return
        wire = user_message.strip()
        text = message_body(wire, sender_id) if platform == "onebot" else wire
        if not text:
            return
        _,cmd=scope_for(text,"")
        operation=(
            WRITE.match(cmd) or ACTION.match(cmd) or ENTITY_CMD.match(cmd)
            or ALIAS_CMD.match(cmd) or REL_CMD.match(cmd) or LIST_CMD.match(cmd)
            or DETAIL_CMD.match(cmd) or FORGET_ENTITY_CMD.match(cmd)
            or re.fullmatch(r"(?:确认候选|忽略候选)#\d{1,15}", cmd)
            or cmd in ("记忆列表","查看记忆","记忆清单","记忆帮助","候选列表","查看候选","待确认记忆")
        )
        owner = gate.owner
        allowed = gate.authorize(platform,sender_id,wire)
        if not allowed:
            return block("当前会话未启用私人记忆。") if operation else None
        try:
            cwd="" if platform in ("onebot","feishu") else ctx.session_cwd()
            response,evidence,boundary=process(ctx.state.data_dir,session_id,text,cwd,owner,cross_scope=platform in ("onebot","feishu"))
        except Exception as exc:
            if operation:
                return block("记忆库暂不可用，未确认改动。"+type(exc).__name__)
            return {"context":"本轮记忆不可用，请仅依据当前对话，不要翻查私人文件。"}
        if response:
            if response.startswith(("已更正","这条记忆已停止")):
                with lock:
                    turns.clear()
            return block(response)
        if evidence or boundary:
            marker="〔记忆更新 "+boundary+"〕" if boundary else ""
            with lock:
                while turns and time.monotonic()-next(iter(turns.values()))[2]>1800:
                    turns.popitem(last=False)
                turns[session_id,turn_id]=(evidence,marker,time.monotonic())
                if len(turns)>64:
                    turns.popitem(last=False)
            if marker:
                return {"context":marker}

    def prepare(request,session_id="",turn_id="",**kw):
        with lock:
            item=turns.get((session_id,turn_id))
        messages=request.get("messages")
        if not item or not messages or time.monotonic()-item[2]>1800:
            return
        evidence,marker,_=item
        users=[i for i,m in enumerate(messages) if m.get("role")=="user"]
        if not users:
            return
        if marker:
            # Drop pre-withdrawal turns in the outgoing copy. Preserve the current tool chain.
            start=next((i for i in users if marker in str(messages[i].get("content"))),users[-1])
            messages=[m for m in messages[:start] if m.get("role") in ("system","developer")]+messages[start:]
            request["messages"]=messages
        if evidence:
            latest=next(m for m in reversed(messages) if m.get("role")=="user")
            body=latest.get("content")
            if isinstance(body,str):
                latest["content"]=body+"\n\n"+evidence
            elif isinstance(body,list):
                latest["content"]=body+[{"type":"text","text":evidence}]
        return {"request":request,"source":"peliane-memory"}

    def finish(session_id="",turn_id="",**kw):
        with lock:
            turns.pop((session_id,turn_id),None)

    ctx.register_hook("pre_llm_call",before)
    ctx.register_hook("post_llm_call",finish)
    ctx.register_hook("pre_tool_call",guard)
    ctx.register_middleware("llm_request",prepare)

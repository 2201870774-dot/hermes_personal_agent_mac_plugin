"""QQ presentation only. The OneBot adapter still owns transport and file validation."""
import asyncio
import json
import logging
import os
from pathlib import Path
import random
import re
import time

MARK = "【换条】"
NOTICE = re.compile(
    r"^(?:⏳\s*Working\s*[—–-].*?(?:iteration|receiving stream response)|"
    r"⚠️?\s*Context is over the compression threshold|"
    r"(?:❌|✅|⏳)\s*(?:Background task (?:failed|finished|still running)|"
    r"后台任务(?:失败|已完成|仍在运行)|背景任務(?:失敗|已完成|仍在執行))(?=\s|$))", re.I)

APPROVAL_PROMPT_RE = re.compile(r"Hermes wants to run a command that needs your OK", re.I)
APPROVED_RE = re.compile(r"^(?:✅\s*)?Command approved\b.*", re.I | re.S)
DENIED_RE = re.compile(r"^(?:❌\s*)?Command (?:denied|cancelled|canceled)\b.*", re.I | re.S)
TIMEOUT_RE = re.compile(r"^(?:(?:⌛|⏱️?)\s*)?Approval timed out\b.*", re.I | re.S)
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")
SENSITIVE_RE = re.compile(
    r"密码|口令|验证码|密钥|私钥|令牌|身份证|银行卡|手机号|api[_ -]?key|token|secret|sk-|https?://",
    re.I,
)

REPHRASE_PROMPT = (
    "你是 Péliane，正在 QQ 私聊里自然地向对方确认一项需要点头才能执行的本机操作。"
    "请根据输入的操作摘要、原因和语境，用温和自然的简体中文改写成一段简短的话（最多140字）。"
    "硬性要求：1) 禁止使用任何 emoji 或图标符号；2) 必须明确保留 /approve 和 /deny 两个指令以及五分钟超时的说明；"
    "3) 必须保留输入中的目标文件名或核心操作内容，不得遗漏或弱化风险。"
    "只输出改写后的纯文本，不要加引号或多余说明。"
)


def _extract_approval_fields(stripped):
    reason = ""
    if m := re.search(r"Why it was flagged:\s*(.+?)(?:\n\s*\n|\n\s*[┌|`]|$)", stripped, re.S | re.I):
        reason = " ".join(m.group(1).split())
        reason = reason.replace(
            "Write to protected agent-instruction file(s):",
            "涉及受保护的核心指令文件写入：",
        )
        reason = re.sub(
            r"These files steer future agent behavior; approval is always required \(not bypassed by auto-approve\)\.?",
            "",
            reason,
            flags=re.I,
        ).strip()
    cmd = ""
    target_token = ""
    if m := re.search(r"<write to ([^>]+)>", stripped, re.I):
        target_token = m.group(1).strip()
        cmd = f"写入 {target_token}"
    elif m := re.search(r"```[^\n]*\n(.*?)```", stripped, re.S):
        cmd = m.group(1).strip()[:120]
    elif m := re.search(r"│\s*(.+)", stripped):
        cmd = m.group(1).strip()[:120]
    return cmd, reason, target_token


def _fallback_approval_text(cmd, reason):
    detail = "，".join(p for p in (cmd, reason) if p)
    if detail:
        return (
            f"这里涉及一个需要你点头确认的本机操作（{detail}）。"
            "同意执行一次请回复 /approve，想取消请回复 /deny，五分钟内没回复我会自动取消。"
        )
    return (
        "这里涉及一个需要你点头确认的本机操作。"
        "同意执行一次请回复 /approve，想取消请回复 /deny，五分钟内没回复我会自动取消。"
    )


def _validate_rephrased(candidate, target_token):
    if not isinstance(candidate, str):
        return ""
    cleaned = " ".join(candidate.strip().split())
    if not cleaned or len(cleaned) > 180:
        return ""
    if EMOJI_RE.search(cleaned):
        return ""
    if "/approve" not in cleaned or "/deny" not in cleaned:
        return ""
    if target_token and target_token not in cleaned:
        return ""
    return cleaned


async def _flash_rephrase_approval(cmd, reason, context_hint=""):
    """Best-effort fast Flash contextual rephrase (3.5s hard timeout, zero-failure fallback)."""
    try:
        from dotenv import dotenv_values
        import httpx
    except ImportError:
        return ""
    env_path = Path.home() / ".hermes/.env"
    if not env_path.is_file():
        return ""
    key = dotenv_values(env_path, interpolate=False).get("DEEPSEEK_API_KEY")
    if not key:
        return ""
    safe_ctx = ""
    if context_hint and not SENSITIVE_RE.search(context_hint):
        safe_ctx = " ".join(str(context_hint).split())[:120]
    packet = {"action": cmd or "本机受控操作", "reason": reason or "安全规则要求本人确认"}
    if safe_ctx:
        packet["context"] = safe_ctx
    try:
        async with httpx.AsyncClient(timeout=3.5, trust_env=False, follow_redirects=False) as client:
            res = await client.post(
                "https://api.deepseek.com/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={
                    "model": "deepseek-flash",
                    "thinking": {"type": "disabled"},
                    "max_tokens": 180,
                    "messages": [
                        {"role": "system", "content": REPHRASE_PROMPT},
                        {"role": "user", "content": json.dumps(packet, ensure_ascii=False)},
                    ],
                },
            )
            res.raise_for_status()
            data = res.json()
        return str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
    except Exception:
        return ""


async def localize_system_notice_async(text, context_hint="", rephraser=None):
    """Strategy B (enhanced): zero-emoji natural Chinese receipts + contextual Flash approval rephrasing."""
    stripped = (text or "").strip()
    if not stripped:
        return text
    if APPROVED_RE.match(stripped):
        return "收到，我继续处理了。"
    if DENIED_RE.match(stripped):
        return "好，这个操作我先取消了。"
    if TIMEOUT_RE.match(stripped):
        return "刚才那个确认超时了，我没有执行它。"
    if APPROVAL_PROMPT_RE.search(stripped):
        cmd, reason, target_token = _extract_approval_fields(stripped)
        fn = rephraser if rephraser is not None else _flash_rephrase_approval
        try:
            candidate = await fn(cmd, reason, context_hint)
            valid = _validate_rephrased(candidate, target_token)
            if valid:
                return valid
        except Exception:
            pass
        return _fallback_approval_text(cmd, reason)
    return text


def bubbles(text):
    """Never infer breaks from punctuation, URLs, paragraphs, or code."""
    groups = [[]]
    fence = None
    for line in text.splitlines(keepends=True):
        match = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if match:
            run = match[1]
            if not fence:
                fence = run
            elif run.startswith(fence) and not line[match.end():].strip():
                fence = None
        if fence or match or MARK not in line:
            groups[-1].append(line)
            continue
        # Models also attach the separator to adjacent words. Leave inline code literal.
        spans = [line] if re.search(r"【换条】 {0,3}(?:`{3,}|~{3,})",line) else re.split(r"(`[^`]*`)", line)
        for i, span in enumerate(spans):
            if i % 2:
                groups[-1].append(span)
                continue
            for j, part in enumerate(span.split(MARK)):
                if j:
                    if len(groups) < 6:
                        groups.append([])
                    else:
                        groups[-1].append("\n")
                groups[-1].append(part)
                if j and (opening := re.match(r"^ {0,3}(`{3,}|~{3,})", part)):
                    fence = opening[1]
    return [v for group in groups if (v := "".join(group).strip())]


_STRUCTURED_LINE_RE = re.compile(
    r"^\s*(?:```|~~~|#{1,6}\s|>\s|[-*•]\s|\d+[.)、]\s|\|.*\|)"
)
_URL_OR_PATH_RE = re.compile(r"https?://|~/|/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")


def is_structured_text(text):
    """True when reply contains code, markdown lists/tables/headings, URLs, paths, approvals, or long text."""
    s = str(text or "").strip()
    if not s or len(s) > 160:
        return True
    if "```" in s or "~~~" in s or "`" in s:
        return True
    if _URL_OR_PATH_RE.search(s):
        return True
    if "/approve" in s or "/deny" in s or NOTICE.match(s):
        return True
    for line in s.splitlines():
        if _STRUCTURED_LINE_RE.match(line):
            return True
    return False


def smart_bubbles(text):
    """Split explicit 【换条】 first; otherwise safely auto-split casual multi-line / spaced chat (max 4)."""
    raw = str(text or "").strip()
    if not raw:
        return []
    if MARK in raw:
        return bubbles(raw)
    if is_structured_text(raw):
        return [raw]
    parts = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        for seg in re.split(r"(?: {2,}|\u3000+)", line):
            seg = seg.strip()
            if seg:
                parts.append(seg)
    if len(parts) <= 1:
        return [raw]
    if len(parts) > 4:
        parts = parts[:3] + ["\n".join(parts[3:])]
    return parts


def pacing_multiplier(home=None):
    """Modulate typing rhythm gently using 12-dim agent_profile (sleepy slower, active brisker)."""
    try:
        base = Path(home) if home is not None else (Path.home() / ".hermes")
        p = base / "plugin-data/peliane-growth/agent_profile.json"
        if not p.is_file() or p.is_symlink():
            return 1.0
        data = json.loads(p.read_text(encoding="utf-8"))
        metrics = {m["key"]: float(m["value"]) for m in data.get("metrics", []) if isinstance(m, dict) and "key" in m}
        sleepy = metrics.get("sleepy", 15.0)
        active = metrics.get("active", 55.0)
        mult = 1.0 + max(0.0, sleepy - 15.0) * 0.0024 - max(0.0, active - 55.0) * 0.0028
        return round(max(0.85, min(1.22, mult)), 3)
    except Exception:
        return 1.0


def typing_delay(part, *, is_first=False, structured=False, elapsed_s=None, multiplier=1.0, rng=None):
    """Compute human-like reading/typing delay in seconds before sending a bubble."""
    r = rng if rng is not None else random
    n = len(str(part or "").strip())
    if structured:
        return 0.0 if is_first else 0.25
    jitter = r.uniform(0.85, 1.15)
    if is_first:
        base = min(2.5, 0.55 + n / 7.5)
        if elapsed_s is not None and elapsed_s > 0:
            if elapsed_s >= 2.5:
                base = min(base, 0.45)
            else:
                base = max(0.35, base - elapsed_s * 0.5)
        return round(max(0.3, min(2.8, base * multiplier * jitter)), 3)
    base = max(0.6, min(3.2, 0.45 + n / 7.0))
    return round(max(0.5, min(3.6, base * multiplier * jitter)), 3)


_COALESCE_BYPASS_RE = re.compile(r"^(?:/|紧急|救急)|紧急|救急")


def _merge_inbound_events(events):
    """Merge consecutive short inbound MessageEvents into a single coherent event."""
    if len(events) == 1:
        return events[0]
    first = events[0]
    texts = [str(getattr(e, "text", "") or "").strip() for e in events]
    merged_text = "\n".join(t for t in texts if t)
    media_urls = []
    media_types = []
    msg_type = getattr(first, "message_type", None)
    for e in events:
        urls = list(getattr(e, "media_urls", None) or [])
        types = list(getattr(e, "media_types", None) or [])
        if urls:
            media_urls.extend(urls)
            media_types.extend(types if len(types) == len(urls) else ["image/jpeg"] * len(urls))
            if getattr(first, "media_urls", None) is not None and not first.media_urls:
                msg_type = getattr(e, "message_type", msg_type)
    first.text = merged_text
    if hasattr(first, "media_urls"):
        first.media_urls = media_urls
    if hasattr(first, "media_types"):
        first.media_types = media_types
    if msg_type is not None and hasattr(first, "message_type"):
        first.message_type = msg_type
    return first


class InboundCoalescer:
    """Sliding-window debounce coalescer for consecutive private messages (2.2s / 1.8s / 6.0s cap)."""

    def __init__(self, handler, *, initial_s=2.2, extend_s=1.8, max_wait_s=6.0, sleep_fn=None, on_flush=None):
        self._handler = handler
        self._initial_s = float(initial_s)
        self._extend_s = float(extend_s)
        self._max_wait_s = float(max_wait_s)
        self._sleep = sleep_fn or asyncio.sleep
        self._on_flush = on_flush
        self._buckets = {}

    async def push(self, chat_id, event):
        now = time.monotonic()
        wall_now = time.time()
        text = str(getattr(event, "text", "") or "").strip()
        if _COALESCE_BYPASS_RE.search(text):
            await self.flush_now(chat_id)
            if self._on_flush:
                self._on_flush(chat_id, wall_now)
            await self._handler(event)
            return

        bucket = self._buckets.get(chat_id)
        if bucket is None:
            bucket = {"events": [event], "first_mono": now, "first_wall": wall_now, "task": None}
            self._buckets[chat_id] = bucket
            delay = self._initial_s
        else:
            bucket["events"].append(event)
            if bucket["task"] and not bucket["task"].done():
                bucket["task"].cancel()
            elapsed = now - bucket["first_mono"]
            remaining = max(0.0, self._max_wait_s - elapsed)
            delay = min(self._extend_s, remaining)

        if delay <= 0.0:
            await self.flush_now(chat_id)
            return

        async def _timer(wait_s):
            try:
                await self._sleep(wait_s)
            except asyncio.CancelledError:
                return
            await self.flush_now(chat_id)

        bucket["task"] = asyncio.create_task(_timer(delay))

    async def flush_now(self, chat_id):
        bucket = self._buckets.pop(chat_id, None)
        if not bucket:
            return
        task = bucket.get("task")
        cur = asyncio.current_task()
        if task and task is not cur and not task.done():
            task.cancel()
        merged = _merge_inbound_events(bucket["events"])
        if self._on_flush:
            self._on_flush(chat_id, bucket["first_wall"])
        await self._handler(merged)


async def dispatch_inbound(adapter, event):
    """Coalesce rapid consecutive private messages before handing off to Hermes handle_message()."""
    src = getattr(event, "source", None)
    chat_id = str(getattr(src, "chat_id", "") or "")
    enabled = (
        os.environ.get("PELIANE_INBOUND_COALESCE", "1") != "0"
        and getattr(adapter, "_peliane_coalesce", True)
    )
    if not enabled or not chat_id.startswith("private:"):
        await adapter.handle_message(event)
        return
    if not hasattr(adapter, "_peliane_batch_start"):
        adapter._peliane_batch_start = {}
    coalescer = getattr(adapter, "_peliane_coalescer", None)
    if coalescer is None:
        def _record_start(cid, wall_ts):
            adapter._peliane_batch_start[cid] = wall_ts
        coalescer = InboundCoalescer(
            adapter.handle_message,
            initial_s=float(os.environ.get("PELIANE_COALESCE_INITIAL_S", "2.2")),
            extend_s=float(os.environ.get("PELIANE_COALESCE_EXTEND_S", "1.8")),
            max_wait_s=float(os.environ.get("PELIANE_COALESCE_MAX_S", "6.0")),
            sleep_fn=getattr(adapter, "_peliane_sleep", None),
            on_flush=_record_start,
        )
        adapter._peliane_coalescer = coalescer
    await coalescer.push(chat_id, event)


async def deliver(adapter, chat_id, content, reply_to, metadata, result_type):
    send = adapter._peliane_send_one
    if not chat_id.startswith("private:") or not isinstance(content, str):
        return await send(chat_id, content, reply_to, metadata)
    media = (metadata or {}).get("media_files")
    if not media and NOTICE.match(content.lstrip()):
        logging.getLogger(__name__).info("QQ diagnostic withheld from chat")
        return result_type(success=True, message_id=None)
    ctx_hint = str((metadata or {}).get("context_hint") or "")
    content = await localize_system_notice_async(content, context_hint=ctx_hint)
    parts = smart_bubbles(content)
    if not parts and not media:
        return result_type(success=True, message_id=None)
    structured = is_structured_text(content) or bool((metadata or {}).get("_interim_send"))
    human_on = os.environ.get("PELIANE_HUMAN_TYPING", "1") != "0" and getattr(adapter, "_peliane_human_typing", True)
    sleep_fn = getattr(adapter, "_peliane_sleep", None) or asyncio.sleep
    mult = pacing_multiplier() if human_on else 1.0
    elapsed_s = None
    req_ts = (metadata or {}).get("_peliane_received_at")
    if not isinstance(req_ts, (int, float)) or req_ts <= 0:
        req_ts = getattr(adapter, "_peliane_batch_start", {}).pop(chat_id, None)
    if isinstance(req_ts, (int, float)) and req_ts > 0:
        elapsed_s = max(0.0, time.time() - float(req_ts))
    # Respect the original adapter's retry contract. Never replay a successful prefix.
    lock = adapter._peliane_locks.setdefault(chat_id, asyncio.Lock())
    async with lock:
        for i, part in enumerate(parts or [""]):
            if human_on and part:
                delay = typing_delay(
                    part,
                    is_first=(i == 0),
                    structured=structured,
                    elapsed_s=elapsed_s if i == 0 else None,
                    multiplier=mult,
                )
                if delay > 0:
                    await sleep_fn(delay)
            meta = dict(metadata or {})
            if i < len(parts)-1:
                meta.pop("media_files", None)
            result = await send(chat_id, part, reply_to if not i else None, meta)
            if not result.success:
                if i:
                    return result_type(success=False, error=result.error, retryable=False)
                return result
        return result

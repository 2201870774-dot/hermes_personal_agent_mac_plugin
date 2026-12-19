"""Owner checks. Each plugin has a separate one-use receipt store."""
from collections import OrderedDict
from hashlib import sha256
import re
import threading
import time

LOCAL = ("local", "desktop", "gui", "cli", "tui")


def digest(value):
    return sha256(value.encode()).hexdigest()


def message_body(text, sender):
    """Parse only an exact OneBot envelope. Authorization always uses the untouched wire text."""
    if not isinstance(text, str) or not text.startswith("<user_message"):
        return text
    match = re.fullmatch(r'<user_message qq="(\d+)" nickname="[^"<>]*">\n([\s\S]*)\n</user_message>', text)
    if not match or match[1] != str(sender) or re.search(r"</?user_message", match[2], re.I):
        return ""
    return match[2].strip()


class OwnerGate:
    def __init__(self, ctx, capacity=1):
        self.ctx = ctx
        self.capacity = capacity
        self.pending = OrderedDict()
        self.lock = threading.Lock()
        ctx.register_hook("post_gateway_admission", self.admit)

    @property
    def owner(self):
        return self.ctx.get_config("qq_owner_hash", "")

    def admit(self, platform="", source=None, text="", message_id="", **kw):
        if platform != "onebot" or not isinstance(source, dict) or not isinstance(text, str) or not text:
            return
        uid = str(source.get("user_id") or "")
        key = digest(uid + "|" + text.strip())
        with self.lock:
            self.pending.pop(key, None)
            if (uid and message_id and source.get("chat_type") == "dm"
                    and source.get("chat_id") == "private:" + uid and digest(uid) == self.owner):
                self.pending[key] = time.monotonic(), digest(str(message_id))
                if len(self.pending) > self.capacity:
                    self.pending.popitem(last=False)

    def interactive(self, session, turn, parent, text):
        return (session and turn and not parent and isinstance(text, str)
                and not self.ctx.turn_origin() and not self.ctx.fork_origin()
                and not self.ctx.in_delegated_child())

    def authorize(self, platform, sender, text, *, allow_empty=True, allow_gui=True):
        if platform == "onebot":
            uid = str(sender or "")
            with self.lock:
                receipt = self.pending.pop(digest(uid + "|" + text.strip()), None)
            if receipt and digest(uid) == self.owner and 0 <= time.monotonic()-receipt[0] < 90:
                return receipt[1]
            return None
        if platform == "feishu":
            uid = str(sender or "")
            feishu_owner = str(self.ctx.get_config("feishu_owner_hash", "") or "")
            if uid and feishu_owner and digest(uid) == feishu_owner:
                return "feishu"
            return None
        if platform in LOCAL and (allow_gui or platform != "gui"):
            source = self.ctx.session_source()
            if source in LOCAL or (allow_empty and source == ""):
                return "local"
        return None

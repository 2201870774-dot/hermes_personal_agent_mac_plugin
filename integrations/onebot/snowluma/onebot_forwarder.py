#!/usr/bin/env python3
"""Loopback OneBot 11 relay for SnowLuma -> Hermes.

Exposes HTTP + WebSocket on one local port (container 3001, published only as
127.0.0.1:3001) while speaking to SnowLuma's separate HTTP (3000) and WS
(3001) endpoints with their per-protocol credentials.

Credentials are read from read-only mounted files into process memory only.
The container never mounts the full Hermes .env; it only sees a two-key 0600
file extracted locally and an independent copy of the bound bot digest.
Logs and the status file never contain tokens, account identifiers, message
bodies or history. The relay enforces:
  * downstream Bearer authentication with Hermes' own ONEBOT_ACCESS_TOKEN;
  * upstream per-protocol Bearer credentials (HTTP and WS tokens may differ);
  * strict bound bot identity via sha256(bot_uid) == account.sha256;
  * only the single bound main account's friend private chat is accepted,
    with sender.user_id, group_id and 180-second time-skew checks;
  * group / other-user / self-loop / stale-history / duplicate events dropped;
  * events are only forwarded to the Hermes adapter client (X-Peliane-Inbox:
    Jiemin); cron/transport clients receive only their own action responses;
  * outbound writes only to that main private chat and only while SnowLuma
    reports online=true and good=true with a verified bot identity.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import signal
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

CRED_DIR = Path("/run/credentials")
STATUS_PATH = Path(os.environ.get("RELAY_STATUS_PATH", "/run/relay/status.json"))
SNOWLUMA_HOST = os.environ.get("SNOWLUMA_HOST", "snowluma")
LISTEN_HOST = os.environ.get("RELAY_LISTEN_HOST", "0.0.0.0")
LISTEN_PORT = int(os.environ.get("RELAY_LISTEN_PORT", "3001"))

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_FRAME = 8 * 1024 * 1024
MAX_BODY = 32 * 1024 * 1024
READ_ACTIONS = {
    "get_status", "get_login_info", "get_version_info",
}
SCOPED_READ_ACTIONS = {
    "get_msg", "get_image", "get_record", "get_file", "get_private_file_url",
}
WRITE_ACTIONS = {
    "send_private_msg", "send_msg", "send_private_forward_msg",
    "upload_private_file", "set_input_status",
}
ALLOWED_ACTIONS = READ_ACTIONS | SCOPED_READ_ACTIONS | WRITE_ACTIONS
AUDIO_OUT_FORMATS = {"", "wav", "mp3", "amr", "wma", "m4a", "spx", "ogg", "flac"}
MEDIA_SEG_TYPES = {"image", "mface", "record", "video", "file"}

START_WALL = time.time()
STATE_LOCK = asyncio.Lock()


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    sys.stderr.write("[%s] relay: %s\n" % (stamp, msg))
    sys.stderr.flush()


def parse_env(path):
    vals = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return vals
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        vals[key.strip()] = value
    return vals


def load_creds():
    try:
        cfg = json.loads((CRED_DIR / "onebot.json").read_text(encoding="utf-8"))
        http = cfg["networks"]["httpServers"][0]
        ws = cfg["networks"]["wsServers"][0]
        env = parse_env(CRED_DIR / "relay.env")
        digest = (CRED_DIR / "account.sha256").read_text(encoding="utf-8").strip().lower()
    except Exception:
        raise RuntimeError("credential files unreadable") from None
    http_token = str(http.get("accessToken") or "").strip()
    ws_token = str(ws.get("accessToken") or "").strip()
    hermes_token = str(env.get("ONEBOT_ACCESS_TOKEN") or "").strip()
    allowed_raw = str(env.get("ONEBOT_ALLOWED_USERS") or "")
    allowed = [p for p in re.split(r"[,\s]+", allowed_raw.strip()) if p]
    if not (http_token and ws_token and hermes_token):
        raise RuntimeError("missing token")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise RuntimeError("bad binding digest")
    if len(allowed) != 1 or not re.fullmatch(r"\d{5,15}", allowed[0]):
        raise RuntimeError("bad main account binding")
    http_port = int(http.get("port", 3000))
    ws_port = int(ws.get("port", 3001))
    http_path = str(http.get("path") or "/")
    ws_path = str(ws.get("path") or "/")
    if not http_path.startswith("/"):
        http_path = "/" + http_path
    if not ws_path.startswith("/"):
        ws_path = "/" + ws_path
    return {
        "http_token": http_token, "http_port": http_port, "http_path": http_path,
        "ws_token": ws_token, "ws_port": ws_port, "ws_path": ws_path,
        "hermes_token": hermes_token, "allowed_main": allowed[0], "digest": digest,
    }


CREDS = None


class State:
    def __init__(self):
        self.online = False
        self.good = False
        self.bot_identity_ok = False
        self.upstream_connected = False
        self.hermes_connected = False
        self.updated = int(time.time())
        self.clients = set()
        self.seen_mids = {}
        self.allowed_media = {}
        self.bot_uid = None
        self.identity_checked_at = 0.0
        self.stopping = False
        self.pending = {}
        self.upstream_writer = None
        self.upstream_send_lock = asyncio.Lock()
        self.preflight_lock = asyncio.Lock()
        self.started_at = START_WALL


STATE = State()


def write_status():
    data = {
        "schema_version": 1,
        "identity": "Jiemin" if STATE.hermes_connected else "",
        "online": bool(STATE.online),
        "good": bool(STATE.good),
        "bot_identity_ok": bool(STATE.bot_identity_ok),
        "main_bound": True,
        "upstream_connected": bool(STATE.upstream_connected),
        "hermes_connected": bool(STATE.hermes_connected),
        "updated": int(STATE.updated),
        "written_at": int(time.time()),
    }
    try:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS_PATH.with_name(".status.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, STATUS_PATH)
    except Exception:
        log("status file write failed")


def http_upstream_sync(action, params=None, method="POST", timeout=8.0):
    url = "http://%s:%d%s%s" % (
        SNOWLUMA_HOST, CREDS["http_port"], CREDS["http_path"].rstrip("/") + "/", action)
    body = json.dumps(params if isinstance(params, dict) else {}).encode("utf-8")
    headers = {
        "Authorization": "Bearer " + CREDS["http_token"],
        "Content-Type": "application/json",
    }
    data = body if method == "POST" else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read(4096)
        except Exception:
            return e.code, b""
    except Exception:
        return -1, b""


async def http_upstream(action, params=None, method="POST", timeout=8.0):
    return await asyncio.to_thread(http_upstream_sync, action, params, method, timeout)


def parse_obj(raw):
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def ok_envelope(code, obj):
    return (code == 200 and obj.get("retcode") == 0
            and (obj.get("status") == "ok" or obj.get("status") is None))


async def preflight(force_identity=False):
    async with STATE.preflight_lock:
        code, raw = await http_upstream("get_status", {}, timeout=4.0)
        obj = parse_obj(raw)
        ok = ok_envelope(code, obj)
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        online = bool(ok and data.get("online"))
        good = bool(ok and data.get("good"))
        now = time.time()
        if ok and online and good and (
                force_identity or not STATE.bot_identity_ok
                or now - STATE.identity_checked_at > 30.0):
            code2, raw2 = await http_upstream("get_login_info", {}, timeout=4.0)
            obj2 = parse_obj(raw2)
            data2 = obj2.get("data") if isinstance(obj2.get("data"), dict) else {}
            uid = str(data2.get("user_id") or "")
            match = bool(
                ok_envelope(code2, obj2) and re.fullmatch(r"\d{5,15}", uid)
                and hashlib.sha256(uid.encode()).hexdigest() == CREDS["digest"]
                and uid != CREDS["allowed_main"])
            STATE.bot_identity_ok = match
            STATE.bot_uid = uid if match else None
            STATE.identity_checked_at = now
        elif not (ok and online and good):
            STATE.bot_identity_ok = False
            STATE.bot_uid = None
            STATE.identity_checked_at = 0.0
        STATE.online = online
        STATE.good = good
        STATE.updated = int(now)
        write_status()
        return online and good and STATE.bot_identity_ok


def _unsafe_local_source(val):
    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s:
        return False
    low = s.lower()
    if low.startswith(("base64://", "data:")):
        return False
    if low.startswith("file://") or s.startswith(("/", "\\", "..")):
        return True
    return False


def _message_has_unsafe_source(msg):
    if isinstance(msg, str):
        for m in re.finditer(r"\[CQ:(?:image|mface|record|video|file),([^\]]+)\]", msg):
            for part in m.group(1).split(","):
                if "=" in part:
                    k, _, v = part.partition("=")
                    if k.strip() in ("file", "url") and _unsafe_local_source(v):
                        return True
        return False
    if isinstance(msg, dict):
        msg = [msg]
    if isinstance(msg, list):
        for seg in msg:
            if not isinstance(seg, dict):
                continue
            if seg.get("type") == "node":
                data = seg.get("data") if isinstance(seg.get("data"), dict) else {}
                if _message_has_unsafe_source(data.get("content")):
                    return True
            if seg.get("type") in MEDIA_SEG_TYPES:
                data = seg.get("data") if isinstance(seg.get("data"), dict) else {}
                for k in ("file", "url"):
                    if _unsafe_local_source(data.get(k)):
                        return True
    return False


def record_owner_media(obj, now=None):
    if not isinstance(obj, dict):
        return
    ts = float(now if now is not None else time.time())
    segs = obj.get("message")
    if isinstance(segs, dict):
        segs = [segs]
    if isinstance(segs, list):
        for seg in segs:
            if not isinstance(seg, dict) or seg.get("type") not in MEDIA_SEG_TYPES:
                continue
            data = seg.get("data") if isinstance(seg.get("data"), dict) else {}
            for k in ("file", "file_id", "id"):
                tok = str(data.get(k) or "").strip()
                if (tok and len(tok) <= 512
                        and not tok.lower().startswith(("base64://", "data:", "http://", "https://", "file://"))):
                    STATE.allowed_media[tok] = ts
    raw = obj.get("raw_message")
    if isinstance(raw, str) and "[CQ:" in raw:
        for m in re.finditer(r"\[CQ:(?:image|mface|record|video|file),([^\]]+)\]", raw):
            for part in m.group(1).split(","):
                if "=" in part:
                    k, _, v = part.partition("=")
                    if k.strip() in ("file", "file_id", "id"):
                        tok = v.strip()
                        if (tok and len(tok) <= 512
                                and not tok.lower().startswith(("base64://", "data:", "http://", "https://", "file://"))):
                            STATE.allowed_media[tok] = ts


def is_owner_private_message(data):
    if not isinstance(data, dict):
        return False
    if data.get("message_type") != "private" or data.get("sub_type") != "friend":
        return False
    if data.get("group_id") not in (None, 0, ""):
        return False
    main = CREDS["allowed_main"]
    bot = str(STATE.bot_uid or "")
    uid = str(data.get("user_id") or "")
    sender = data.get("sender") if isinstance(data.get("sender"), dict) else {}
    suid = str(sender.get("user_id") or "")
    tuid = str(data.get("target_id") or "")
    if uid == main and suid == main and tuid in ("", main, bot):
        return True
    if bot and uid == bot and suid == bot and tuid == main:
        return True
    return False


def validate_action(action, params):
    if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
        return False, "action_not_allowed", {}
    if action in READ_ACTIONS:
        if params not in (None, {}):
            return False, "params_blocked", {}
        return True, "", {}
    if not isinstance(params, dict):
        return False, "bad_params", {}
    if "group_id" in params:
        return False, "group_blocked", {}
    main = CREDS["allowed_main"]
    if action in SCOPED_READ_ACTIONS:
        keys = set(params.keys())
        if action == "get_msg":
            mid_val = params.get("message_id")
            if keys != {"message_id"} or isinstance(mid_val, bool):
                return False, "bad_params", {}
            mid_s = str(mid_val if mid_val is not None else "").strip()
            if not re.fullmatch(r"-?\d{1,20}", mid_s):
                return False, "bad_params", {}
            return True, "", {"message_id": int(mid_s)}
        if action in ("get_image", "get_file"):
            if not keys or not (keys <= {"file", "file_id"}):
                return False, "bad_params", {}
            tok = str(params.get("file") or params.get("file_id") or "").strip()
            if not tok or tok not in STATE.allowed_media:
                return False, "media_not_authorized", {}
            return True, "", dict(params)
        if action == "get_record":
            if not keys or not (keys <= {"file", "file_id", "out_format"}):
                return False, "bad_params", {}
            tok = str(params.get("file") or params.get("file_id") or "").strip()
            fmt = str(params.get("out_format") or "").strip().lower()
            if not tok or tok not in STATE.allowed_media:
                return False, "media_not_authorized", {}
            if fmt not in AUDIO_OUT_FORMATS:
                return False, "bad_format", {}
            return True, "", dict(params)
        if action == "get_private_file_url":
            if not keys or not (keys <= {"user_id", "file_id", "file_hash"}):
                return False, "bad_params", {}
            fid = str(params.get("file_id") or "").strip()
            if not fid or fid not in STATE.allowed_media:
                return False, "media_not_authorized", {}
            if params.get("user_id") not in (None, "") and str(params.get("user_id")).strip() != main:
                return False, "target_blocked", {}
            norm = {"user_id": int(main), "file_id": fid}
            if params.get("file_hash"):
                norm["file_hash"] = str(params["file_hash"])
            return True, "", norm
    if action in ("send_private_msg", "send_private_forward_msg"):
        if str(params.get("user_id", "")).strip() != main:
            return False, "target_blocked", {}
        if _message_has_unsafe_source(params.get("message") or params.get("messages")):
            return False, "local_source_blocked", {}
    elif action == "send_msg":
        mtype = str(params.get("message_type") or "private").lower()
        if mtype != "private":
            return False, "group_blocked", {}
        if str(params.get("user_id", "")).strip() != main:
            return False, "target_blocked", {}
        if _message_has_unsafe_source(params.get("message")):
            return False, "local_source_blocked", {}
    elif action == "upload_private_file":
        if str(params.get("user_id", "")).strip() != main:
            return False, "target_blocked", {}
        src = str(params.get("file") or "").strip()
        if not src.lower().startswith(("base64://", "data:")):
            return False, "local_source_blocked", {}
    elif action == "set_input_status":
        if not (set(params.keys()) <= {"user_id", "event_type"}):
            return False, "bad_params", {}
        if str(params.get("user_id", "")).strip() != main:
            return False, "target_blocked", {}
    return True, "", dict(params)


async def fetch_verified_owner_msg(norm_params):
    if not STATE.bot_uid:
        await preflight(force_identity=True)
    code, raw = await http_upstream("get_msg", norm_params, method="POST", timeout=15.0)
    if code <= 0:
        return 503, fail_frame(None, 503, "upstream unavailable")
    obj = parse_obj(raw)
    data = obj.get("data")
    if isinstance(data, dict):
        if not is_owner_private_message(data):
            log("get_msg cross-contact or group message blocked")
            return 403, fail_frame(None, 403, "blocked")
        record_owner_media(data)
        return 200, obj
    if obj.get("retcode") != 0:
        return 200, fail_frame(None, int(obj.get("retcode") or 404), "message not found")
    log("get_msg unexpected payload blocked")
    return 403, fail_frame(None, 403, "blocked")


def fail_frame(echo, retcode=403, wording="blocked"):
    return {"status": "failed", "retcode": retcode, "wording": wording,
            "data": None, "echo": echo}


def ws_frame(opcode, payload=b"", mask=False):
    header = bytearray([0x80 | (opcode & 0x0F)])
    ln = len(payload)
    flag = 0x80 if mask else 0
    if ln < 126:
        header.append(flag | ln)
    elif ln < 65536:
        header.append(flag | 126)
        header.extend(struct.pack("!H", ln))
    else:
        header.append(flag | 127)
        header.extend(struct.pack("!Q", ln))
    if mask:
        key = os.urandom(4)
        header.extend(key)
        payload = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
    return bytes(header) + payload


async def read_ws_frame(reader, max_size=MAX_FRAME):
    head = await reader.readexactly(2)
    b1, b2 = head[0], head[1]
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    ln = b2 & 0x7F
    if ln == 126:
        ln = struct.unpack("!H", await reader.readexactly(2))[0]
    elif ln == 127:
        ln = struct.unpack("!Q", await reader.readexactly(8))[0]
    if ln > max_size:
        raise ValueError("frame_too_large")
    key = await reader.readexactly(4) if masked else None
    payload = await reader.readexactly(ln) if ln else b""
    if key:
        payload = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
    return fin, opcode, payload


class Client:
    def __init__(self, reader, writer, hermes):
        self.reader = reader
        self.writer = writer
        self.hermes = hermes
        self.lock = asyncio.Lock()
        self.closed = False

    async def send_text(self, text):
        if self.closed:
            return
        data = ws_frame(1, text.encode("utf-8"), mask=False)
        async with self.lock:
            if self.closed:
                return
            self.writer.write(data)
            await self.writer.drain()

    async def send_json(self, obj):
        await self.send_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))

    async def close(self):
        self.closed = True
        try:
            self.writer.close()
        except Exception:
            pass


def recalc_clients():
    prev = STATE.hermes_connected
    STATE.hermes_connected = any(c.hermes and not c.closed for c in STATE.clients)
    if STATE.hermes_connected != prev:
        STATE.updated = int(time.time())
        write_status()
    else:
        write_status()


async def broadcast_text(text):
    for client in list(STATE.clients):
        if client.closed or not client.hermes:
            continue
        try:
            await client.send_text(text)
        except Exception:
            client.closed = True
            STATE.clients.discard(client)
            try:
                client.writer.close()
            except Exception:
                pass
    recalc_clients()


def prune_seen(now):
    cutoff = now - 3600.0
    for k, ts in list(STATE.seen_mids.items()):
        if ts < cutoff:
            STATE.seen_mids.pop(k, None)
    if len(STATE.seen_mids) > 4096:
        for k in sorted(STATE.seen_mids, key=STATE.seen_mids.get)[:1024]:
            STATE.seen_mids.pop(k, None)
    media_cutoff = now - 86400.0
    for k, ts in list(STATE.allowed_media.items()):
        if ts < media_cutoff:
            STATE.allowed_media.pop(k, None)
    if len(STATE.allowed_media) > 4096:
        for k in sorted(STATE.allowed_media, key=STATE.allowed_media.get)[:1024]:
            STATE.allowed_media.pop(k, None)


async def handle_upstream_text(text):
    try:
        obj = json.loads(text)
    except Exception:
        return
    if not isinstance(obj, dict):
        return
    if "echo" in obj:
        echo = obj.get("echo")
        waiter = STATE.pending.pop(echo, None)
        if waiter is not None:
            client, original = waiter
            resp = dict(obj)
            resp["echo"] = original
            try:
                await client.send_json(resp)
            except Exception:
                pass
        return
    post_type = obj.get("post_type")
    now = time.time()
    if post_type == "meta_event":
        sid = obj.get("self_id")
        if sid is not None and hashlib.sha256(str(sid).encode()).hexdigest() != CREDS["digest"]:
            STATE.bot_identity_ok = False
            STATE.updated = int(now)
            write_status()
            log("upstream meta self_id mismatch dropped")
            return
        status = obj.get("status") if isinstance(obj.get("status"), dict) else {}
        if "online" in status or "good" in status:
            STATE.online = bool(status.get("online", STATE.online))
            STATE.good = bool(status.get("good", STATE.good))
            STATE.updated = int(now)
            write_status()
        if obj.get("meta_event_type") in ("heartbeat", "lifecycle"):
            await broadcast_text(text)
        return
    if post_type == "message_sent":
        return
    if post_type != "message":
        return
    if obj.get("message_type") != "private":
        return
    if obj.get("sub_type") != "friend":
        return
    if obj.get("group_id") not in (None, 0, ""):
        return
    uid = str(obj.get("user_id") or "")
    if uid != CREDS["allowed_main"]:
        return
    sender = obj.get("sender") if isinstance(obj.get("sender"), dict) else {}
    sender_uid = str(sender.get("user_id") or "")
    if not sender_uid or sender_uid != uid:
        return
    sid = obj.get("self_id")
    if sid is None or hashlib.sha256(str(sid).encode()).hexdigest() != CREDS["digest"]:
        STATE.bot_identity_ok = False
        STATE.updated = int(now)
        write_status()
        log("upstream message self_id mismatch dropped")
        return
    if uid == str(sid) or (STATE.bot_uid and uid == STATE.bot_uid):
        return
    ev_time = obj.get("time")
    try:
        ev_time_f = float(ev_time)
    except (TypeError, ValueError):
        return
    if ev_time_f < STATE.started_at - 5.0:
        return
    if abs(now - ev_time_f) > 180.0:
        return
    mid = obj.get("message_id")
    if mid is None:
        fallback = "%s|%s|%s" % (ev_time, uid, obj.get("raw_message", ""))
        keyh = hashlib.sha256(fallback.encode("utf-8", "replace")).hexdigest()
    else:
        keyh = hashlib.sha256(str(mid).encode("utf-8", "replace")).hexdigest()
    if keyh in STATE.seen_mids:
        return
    STATE.seen_mids[keyh] = now
    record_owner_media(obj, now)
    prune_seen(now)
    await broadcast_text(text)


async def upstream_send_json(obj):
    if STATE.upstream_writer is None or not STATE.upstream_connected:
        raise ConnectionError("upstream_down")
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    frame = ws_frame(1, data, mask=True)
    async with STATE.upstream_send_lock:
        if STATE.upstream_writer is None:
            raise ConnectionError("upstream_down")
        STATE.upstream_writer.write(frame)
        await STATE.upstream_writer.drain()


async def upstream_send_control(opcode, payload):
    if STATE.upstream_writer is None:
        return
    async with STATE.upstream_send_lock:
        if STATE.upstream_writer is None:
            return
        STATE.upstream_writer.write(ws_frame(opcode, payload, mask=True))
        await STATE.upstream_writer.drain()


def fail_all_pending():
    pending = list(STATE.pending.items())
    STATE.pending.clear()
    for _, (client, original) in pending:
        try:
            asyncio.create_task(client.send_json(fail_frame(original, 503, "upstream unavailable")))
        except Exception:
            pass


async def upstream_loop():
    backoff = 1.0
    while not STATE.stopping:
        reader = writer = None
        try:
            reader, writer = await asyncio.open_connection(
                SNOWLUMA_HOST, CREDS["ws_port"], limit=16 * 1024 * 1024)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            path = CREDS["ws_path"]
            req = (
                "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
                "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
                "Sec-WebSocket-Version: 13\r\nAuthorization: Bearer %s\r\n\r\n"
                % (path, SNOWLUMA_HOST, CREDS["ws_port"], key, CREDS["ws_token"])
            )
            writer.write(req.encode("ascii"))
            await writer.drain()
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5.0)
            first = head.split(b"\r\n", 1)[0].decode("latin1", "replace")
            if " 101 " not in first:
                raise ConnectionError("upstream_ws_rejected")
            STATE.upstream_writer = writer
            STATE.upstream_connected = True
            STATE.updated = int(time.time())
            write_status()
            log("upstream WS connected")
            backoff = 1.0
            await preflight(force_identity=True)
            while not STATE.stopping:
                fin, opcode, payload = await read_ws_frame(reader)
                if opcode == 8:
                    break
                if opcode == 9:
                    await upstream_send_control(10, payload)
                    continue
                if opcode == 10:
                    continue
                if opcode in (1, 2):
                    await handle_upstream_text(payload.decode("utf-8", "replace"))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log("upstream WS loop error: %s" % type(exc).__name__)
        finally:
            if STATE.upstream_writer is writer and writer is not None:
                STATE.upstream_writer = None
            if writer is not None:
                try:
                    writer.close()
                except Exception:
                    pass
            if STATE.upstream_connected:
                STATE.upstream_connected = False
                STATE.online = False
                STATE.good = False
                STATE.bot_identity_ok = False
                STATE.bot_uid = None
                STATE.updated = int(time.time())
                write_status()
                log("upstream WS disconnected")
            fail_all_pending()
        if STATE.stopping:
            break
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 5.0)


async def handle_client_action(client, action, params, echo):
    allowed, reason, norm_params = validate_action(action, params)
    if not allowed:
        log("downstream action blocked: %s (%s)" % (str(action)[:40], reason))
        try:
            await client.send_json(fail_frame(echo, 403, "blocked"))
        except Exception:
            pass
        return
    if action == "get_msg":
        _status, resp = await fetch_verified_owner_msg(norm_params)
        out = dict(resp)
        out["echo"] = echo
        try:
            await client.send_json(out)
        except Exception:
            pass
        return
    if action in WRITE_ACTIONS:
        if not await preflight():
            log("downstream write suppressed: offline or identity invalid")
            try:
                await client.send_json(fail_frame(echo, 503, "offline or identity invalid"))
            except Exception:
                pass
            return
    upstream_echo = "relay-" + uuid.uuid4().hex
    if not STATE.upstream_connected:
        try:
            await client.send_json(fail_frame(echo, 503, "upstream unavailable"))
        except Exception:
            pass
        return
    STATE.pending[upstream_echo] = (client, echo)
    try:
        await upstream_send_json({"action": action, "params": norm_params, "echo": upstream_echo})
    except Exception:
        STATE.pending.pop(upstream_echo, None)
        try:
            await client.send_json(fail_frame(echo, 503, "upstream unavailable"))
        except Exception:
            pass


async def handle_ws_client(reader, writer, headers):
    key = headers.get("sec-websocket-key", "")
    if not key:
        await send_http_json(writer, 400, {"error": "bad_request"})
        return
    accept = base64.b64encode(
        hashlib.sha1((key + WS_GUID).encode("ascii")).digest()).decode("ascii")
    resp = (
        "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % accept
    )
    writer.write(resp.encode("ascii"))
    await writer.drain()
    hermes = headers.get("x-peliane-inbox", "") == "Jiemin"
    client = Client(reader, writer, hermes)
    STATE.clients.add(client)
    recalc_clients()
    log("downstream WS connected (%s)" % ("hermes" if hermes else "client"))
    try:
        while not STATE.stopping:
            fin, opcode, payload = await read_ws_frame(reader)
            if opcode == 8:
                break
            if opcode == 9:
                async with client.lock:
                    if not client.closed:
                        writer.write(ws_frame(10, payload, mask=False))
                        await writer.drain()
                continue
            if opcode == 10:
                continue
            if opcode not in (1, 2):
                continue
            if not fin:
                # Basic continuation accumulation for fragmented text.
                chunks = [payload]
                while not fin:
                    fin, op2, payload2 = await read_ws_frame(reader)
                    if op2 == 8:
                        return
                    if op2 == 9:
                        async with client.lock:
                            if not client.closed:
                                writer.write(ws_frame(10, payload2, mask=False))
                                await writer.drain()
                        continue
                    chunks.append(payload2)
                payload = b"".join(chunks)
            try:
                obj = json.loads(payload.decode("utf-8", "replace"))
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            action = obj.get("action")
            params = obj.get("params")
            echo = obj.get("echo")
            asyncio.create_task(handle_client_action(client, action, params, echo))
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
    finally:
        client.closed = True
        STATE.clients.discard(client)
        try:
            writer.close()
        except Exception:
            pass
        recalc_clients()
        log("downstream WS disconnected")


async def send_http_json(writer, status, obj):
    body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    reasons = {200: "OK", 400: "Bad Request", 401: "Unauthorized",
               403: "Forbidden", 404: "Not Found", 503: "Service Unavailable"}
    head = (
        "HTTP/1.1 %d %s\r\nContent-Type: application/json\r\n"
        "Content-Length: %d\r\nConnection: close\r\n\r\n"
        % (status, reasons.get(status, "OK"), len(body))
    ).encode("ascii")
    writer.write(head + body)
    try:
        await writer.drain()
    except Exception:
        pass


async def handle_http_client(reader, writer, method, target, headers):
    path = target.split("?", 1)[0]
    if "access_token" in target:
        await send_http_json(writer, 403, fail_frame(None, 403, "query auth blocked"))
        return
    action = path.lstrip("/")
    if "/" in action or not action:
        await send_http_json(writer, 404, fail_frame(None, 404, "not found"))
        return
    length = 0
    try:
        length = int(headers.get("content-length", "0") or "0")
    except ValueError:
        await send_http_json(writer, 400, fail_frame(None, 400, "bad request"))
        return
    if length < 0 or length > MAX_BODY:
        await send_http_json(writer, 400, fail_frame(None, 400, "bad request"))
        return
    if headers.get("expect", "").lower() == "100-continue":
        writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        await writer.drain()
    body = await reader.readexactly(length) if length else b""
    params = {}
    if body:
        try:
            params = json.loads(body.decode("utf-8", "replace"))
        except Exception:
            await send_http_json(writer, 400, fail_frame(None, 400, "bad json"))
            return
        if not isinstance(params, dict):
            await send_http_json(writer, 400, fail_frame(None, 400, "bad json"))
            return
    allowed, reason, norm_params = validate_action(action, params)
    if not allowed:
        log("http action blocked: %s (%s)" % (str(action)[:40], reason))
        await send_http_json(writer, 403, fail_frame(None, 403, "blocked"))
        return
    if action == "get_msg":
        http_status, resp = await fetch_verified_owner_msg(norm_params)
        await send_http_json(writer, http_status, resp)
        return
    if action in WRITE_ACTIONS and not await preflight():
        log("http write suppressed: offline or identity invalid")
        await send_http_json(writer, 503, fail_frame(None, 503, "offline or identity invalid"))
        return
    code, raw = await http_upstream(action, norm_params, method="POST" if action in ALLOWED_ACTIONS else method, timeout=30.0)
    if code <= 0:
        await send_http_json(writer, 503, fail_frame(None, 503, "upstream unavailable"))
        return
    head = (
        "HTTP/1.1 %d OK\r\nContent-Type: application/json\r\n"
        "Content-Length: %d\r\nConnection: close\r\n\r\n" % (code, len(raw))
    ).encode("ascii")
    writer.write(head + raw)
    try:
        await writer.drain()
    except Exception:
        pass


async def handle_connection(reader, writer):
    try:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10.0)
        except Exception:
            writer.close()
            return
        lines = raw_head.decode("latin1", "replace").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 3:
            await send_http_json(writer, 400, {"error": "bad_request"})
            return
        method, target, _version = parts[0], parts[1], parts[2]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        auth = headers.get("authorization", "")
        expected = "Bearer " + CREDS["hermes_token"]
        if not hmac.compare_digest(auth.encode("utf-8"), expected.encode("utf-8")):
            await send_http_json(writer, 401, {"error": "unauthorized"})
            return
        if headers.get("upgrade", "").lower() == "websocket":
            await handle_ws_client(reader, writer, headers)
        else:
            await handle_http_client(reader, writer, method, target, headers)
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def status_loop():
    while not STATE.stopping:
        await asyncio.sleep(15.0)
        try:
            await preflight()
        except Exception:
            pass


async def main():
    global CREDS
    try:
        CREDS = load_creds()
    except Exception:
        log("startup configuration invalid")
        return 2
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()

    def request_stop(*_):
        STATE.stopping = True
        stop.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, request_stop)
        except Exception:
            pass
    write_status()
    server = await asyncio.start_server(handle_connection, LISTEN_HOST, LISTEN_PORT)
    log("listening on %s:%d" % (LISTEN_HOST, LISTEN_PORT))
    upstream_task = asyncio.create_task(upstream_loop())
    status_task = asyncio.create_task(status_loop())
    try:
        await stop.wait()
    except asyncio.CancelledError:
        pass
    STATE.stopping = True
    status_task.cancel()
    upstream_task.cancel()
    try:
        server.close()
        await server.wait_closed()
    except Exception:
        pass
    for client in list(STATE.clients):
        await client.close()
    if STATE.upstream_writer is not None:
        try:
            STATE.upstream_writer.close()
        except Exception:
            pass
    STATE.upstream_connected = False
    STATE.online = False
    STATE.good = False
    STATE.bot_identity_ok = False
    STATE.updated = int(time.time())
    write_status()
    log("stopped")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(0)

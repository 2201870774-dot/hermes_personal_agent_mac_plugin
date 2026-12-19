"""One authenticated loopback OneBot relay request, no fallback endpoint, no automatic retry."""
from hashlib import sha256
import json
import re
import sqlite3
import secrets
import time
from pathlib import Path
from websockets.sync.client import connect
import yaml
from dotenv import dotenv_values

BINDING_FILE = Path.home() / ".local/share/peliane-snowluma/runtime/binding/account.sha256"


def digest(text):
    return sha256(text.encode()).hexdigest()


def owner(home):
    try:
        config=yaml.safe_load((home/"config.yaml").read_text())
        entries=config["plugins"]["entries"]
        keys=[entries[name]["settings"]["qq_owner_hash"]
              for name in ("partner-style","peliane-contact","peliane-growth","peliane-memory")]
    except (KeyError,TypeError,AttributeError):
        raise ValueError("binding") from None
    if (len(set(keys))!=1 or not isinstance(keys[0],str)
            or not re.fullmatch("[0-9a-f]{64}",keys[0])):
        raise ValueError("binding")
    return keys[0]


def credentials(home,bound):
    if bound!=owner(home):
        raise ValueError("binding")
    cfg=yaml.safe_load((home/"config.yaml").read_bytes())
    platform=cfg["platforms"]["onebot"]
    x=platform["extra"]
    env=dotenv_values(home/".env",interpolate=False)
    token=env.get("ONEBOT_ACCESS_TOKEN")
    uid=env.get("ONEBOT_ALLOWED_USERS","")
    bot=str(x.get("bot_qq") or "")
    if not (platform["enabled"] and "onebot-platform" in cfg["plugins"]["enabled"]
            and x["mode"]=="forward" and x["url"]=="ws://127.0.0.1:3001"
            and x.get("http_url")=="http://127.0.0.1:3001"
            and token and token==x["access_token"] and re.fullmatch("[0-9]{5,12}",uid)
            and re.fullmatch("[0-9]{5,12}",bot) and uid!=bot
            and x.get("dm_policy")=="allowlist" and x.get("group_policy")=="disabled"
            and [str(v) for v in (x.get("allow_from") or [])]==[uid]
            and [str(v) for v in (x.get("admin_users") or [])]==[uid]
            and digest(uid)==bound):
        raise ValueError("admission")
    rows=json.loads((home/"channel_directory.json").read_bytes())["platforms"]["onebot"]
    if not any(r.get("type")=="dm" and r.get("id")=="private:"+uid for r in rows):
        raise ValueError("directory")
    db=sqlite3.connect((home/"state.db").as_uri()+"?mode=ro",uri=True,timeout=2)
    try:
        if not db.execute("""SELECT 1 FROM sessions WHERE source='onebot' AND chat_type='dm'
                         AND chat_id=('private:' || user_id) AND user_id=?""",(uid,)).fetchone():
            raise ValueError("dm")
    finally:
        db.close()
    return uid,token,bot


def response(ws,echo):
    limit=time.monotonic()+5
    while time.monotonic()<limit:
        data=json.loads(ws.recv(timeout=max(.01,limit-time.monotonic())))
        if data.get("echo")==echo:
            return data
    raise TimeoutError()


def deliver(home,bound,message,client=None):
    posted=False
    try:
        uid,token,bot=credentials(home,bound)
        try:
            bot_hash=BINDING_FILE.read_text().strip().lower()
        except OSError:
            return "auth",""
        if not re.fullmatch("[0-9a-f]{64}",bot_hash) or digest(bot)!=bot_hash:
            return "auth",""
        with (client or connect)("ws://127.0.0.1:3001",proxy=None,open_timeout=3,close_timeout=1,
                additional_headers={"Authorization":"Bearer "+token}) as ws:
            echo=secrets.token_hex(12)
            ws.send(json.dumps(dict(action="get_login_info",params={},echo=echo)))
            info=response(ws,echo)
            data=info.get("data") if isinstance(info.get("data"),dict) else {}
            if info.get("status")=="failed" or info.get("retcode")!=0 or str(data.get("user_id"))!=bot:
                return "auth",""
            echo=secrets.token_hex(12)
            ws.send(json.dumps(dict(action="get_status",params={},echo=echo)))
            st=response(ws,echo)
            sdata=st.get("data") if isinstance(st.get("data"),dict) else {}
            if st.get("status")=="failed" or st.get("retcode")!=0:
                return "offline",""
            if not (sdata.get("online") is True and sdata.get("good") is True):
                return "offline",""
            echo=secrets.token_hex(12)
            params=dict(user_id=int(uid),message=[dict(type="text",data=dict(text=message))])
            posted=True
            ws.send(json.dumps(dict(action="send_private_msg",params=params,echo=echo)))
            reply=response(ws,echo)
            if reply.get("status")=="failed":
                if reply.get("retcode")==503 or "offline" in str(reply.get("wording") or "").lower():
                    return "offline",""
                return "denied",""
            if reply.get("retcode")==0 and reply.get("status")=="ok" and (reply.get("data") or {}).get("message_id"):
                return "sent",digest(str(reply["data"]["message_id"]))[:20]
            return "unknown",""
    except Exception:
        return ("unknown" if posted else "unavailable"),""
